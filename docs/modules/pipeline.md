# Pipeline обработки фотографий

## Назначение

[`run_pipeline()`](../../src/control_point/pipeline.py) последовательно фильтрует фотографии по ежедневным рабочим часам и запускает YOLO-детектор для оставшихся кадров. Результатом являются факты с количеством объектов для каждого точного таймстампа.

## Модели данных

```python
from datetime import datetime, time

import numpy as np

from control_point.pipeline_types import TimedPhoto, WorkingHours

photo = TimedPhoto(
    timestamp=datetime(2026, 9, 28, 10, 15),
    image=np.zeros((480, 640, 3), dtype=np.uint8),
)
working_hours = WorkingHours(start=time(8), end=time(17))
```

`TimedPhoto` содержит полный `datetime` и трёхканальное изображение NumPy. `TimedFact` содержит полный `timestamp` и словарь `objects` формата `dict[str, int]`.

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
facts = run_pipeline([photo], working_hours, detector)

for fact in facts:
    print(fact.timestamp, fact.objects)
```

Для одного снимка в `2026-09-28 10:15` с двумя экскаваторами и одним бетононасосом результат будет:

```python
[
    TimedFact(
        timestamp=datetime(2026, 9, 28, 10, 15),
        objects={"excavator": 2, "concrete_pump": 1},
    ),
]
```

## Агрегация одинаковых таймстампов

Если на один и тот же точный `timestamp` приходит несколько фотографий, pipeline вызывает детектор для каждой фотографии и **суммирует** найденные объекты. Дедупликация объектов между фотографиями не выполняется.

Например, два кадра с `timestamp=datetime(2026, 9, 28, 10, 15)` и результатами `{"excavator": 1}` и `{"excavator": 2, "concrete_pump": 1}` создадут один факт:

```python
TimedFact(
    timestamp=datetime(2026, 9, 28, 10, 15),
    objects={"excavator": 3, "concrete_pump": 1},
)
```

Таймстампы сравниваются полностью, включая дату, секунды и микросекунды. Поэтому снимки разных дней с одинаковым временем суток не объединяются.
