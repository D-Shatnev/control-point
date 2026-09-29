# Pipeline обработки фотографий

## Назначение

[`run_pipeline()`](../../src/control_point/pipeline.py) последовательно фильтрует фотографии по ежедневным рабочим часам и запускает YOLO-детектор для оставшихся кадров. Результатом является отдельная обработанная фотография с полным списком детекций для каждого прошедшего фильтр кадра.

## Модели данных

```python
from datetime import datetime, time

import numpy as np

from control_point.pipeline_types import DetectedPhoto, TimedPhoto, WorkingHours
from control_point.yolo_detector import Detection

photo = TimedPhoto(
    timestamp=datetime(2026, 9, 28, 10, 15),
    image=np.zeros((480, 640, 3), dtype=np.uint8),
)
working_hours = WorkingHours(start=time(8), end=time(17))
```

`TimedPhoto` содержит полный `datetime` и трёхканальное изображение NumPy. `DetectedPhoto` содержит исходное `image`, полный `timestamp` и `detections: list[Detection]`; каждая детекция включает класс, confidence и bounding box.

## Расписание

`WorkingHours` применяется каждый день: день недели и дата не учитываются.

- `WorkingHours()` — круглосуточный режим, все фотографии проходят фильтр.
- `WorkingHours(start=time(8), end=time(17))` — дневной интервал `08:00 <= time < 17:00`.
- `WorkingHours(start=time(22), end=time(6))` — ночной интервал через полночь: с `22:00` до `06:00`.

Начало интервала включается, конец исключается. Указывать только одну границу или одинаковые `start` и `end` нельзя: это вызывает `ValueError`.

## Запуск

Создайте `YOLODetector` один раз и передайте его в pipeline. Pipeline не загружает и не прогревает модель самостоятельно.

```python
from control_point.pipeline import run_pipeline
from control_point.yolo_detector import YOLODetector

detector = YOLODetector(device="cpu")
detected_photos = run_pipeline([photo], working_hours, detector)

for detected_photo in detected_photos:
    print(detected_photo.timestamp, detected_photo.detections)
```

Для одного снимка в `2026-09-28 10:15` с двумя экскаваторами и одним бетононасосом результат будет содержать три отдельные детекции:

```python
[
    DetectedPhoto(
        image=photo.image,
        timestamp=datetime(2026, 9, 28, 10, 15),
        detections=[
            Detection(...),
            Detection(...),
            Detection(...),
        ],
    ),
]
```

## Порядок и одинаковые таймстампы

Pipeline вызывает детектор для каждой прошедшей фильтр фотографии и возвращает результат в том же порядке, в котором фотографии были переданы. Агрегация и дедупликация детекций не выполняются.

Например, два кадра с одинаковым `timestamp=datetime(2026, 9, 28, 10, 15)` создадут два объекта `DetectedPhoto`, каждый со своим исходным изображением и списком `detections`.

```python
[
    DetectedPhoto(image=first_photo.image, timestamp=timestamp, detections=[...]),
    DetectedPhoto(image=second_photo.image, timestamp=timestamp, detections=[...]),
]
```
