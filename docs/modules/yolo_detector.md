# YOLO-детектор

## Импорт

```python
from control_point.detector import YOLODetector
```

## Создание экземпляра детектора

Создайте `YOLODetector` один раз при запуске приложения и переиспользуйте его для всех кадров. Загрузка модели и прогрев выполняются в конструкторе.

```python
detector = YOLODetector(
    model_path="data/models/yolo/construction_equipment_detector_best_portable.pt",
    device="cuda:0",
    conf_threshold=0.25,
)
```

Используйте `device="cpu"`, если CUDA недоступна:

```python
detector = YOLODetector(device="cpu")
```

Не создавайте детектор для каждого кадра:

```python
# Некорректно: модель загружается и прогревается для каждого кадра.
def process_frame(frame: np.ndarray) -> None:
    detector = YOLODetector()
    detections = detector.detect(frame)
```

```python
# Корректно: используйте уже созданный детектор.
detector = YOLODetector()


def process_frame(frame: np.ndarray) -> None:
    detections = detector.detect(frame)
```

## Детекция объектов

Передавайте трёхканальный NumPy-массив `uint8` с формой `(height, width, 3)`. По умолчанию `detect()` ожидает BGR-изображение - формат кадров из OpenCV.

```python
import cv2

image = cv2.imread("data/debug/Screenshot_18.png")
if image is None:
    raise FileNotFoundError("Input image could not be read")

detections = detector.detect(image)
```

Для RGB-изображений, например полученных через Pillow или `imageio`, явно укажите порядок каналов. Детектор преобразует изображение в BGR перед инференсом:

```python
detections = detector.detect(rgb_image, color_space="RGB")
```

Четырёхканальные (BGRA/RGBA), одноканальные и массивы с типом, отличным от `uint8`, не поддерживаются.

`detect()` возвращает список объектов `Detection`. Поле `bbox` содержит пиксельные координаты в порядке `(xmin, ymin, xmax, ymax)`.

```python
for detection in detections:
    print(
        detection.class_id,
        detection.class_name,
        detection.confidence,
        detection.bbox,
    )
```

## Отрисовка детекций через OpenCV

```python
for detection in detections:
    xmin, ymin, xmax, ymax = (round(value) for value in detection.bbox)
    label = f"{detection.class_name} {detection.confidence:.2f}"

    cv2.rectangle(image, (xmin, ymin), (xmax, ymax), (0, 255, 0), 2)
    cv2.putText(
        image,
        label,
        (xmin, max(ymin - 8, 18)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (0, 255, 0),
        2,
    )

cv2.imwrite("data/debug/Screenshot_18_detections.png", image)
```

## Настройка запуска

По умолчанию детектор использует Python-совместимый checkpoint `data/models/yolo/construction_equipment_detector_best_portable.pt`. Он требует установленный пакет `control_point`, поскольку содержит модель `WeightedDetectionModel` из `control_point.detector.class_balancing`; legacy-alias `class_balancing` не требуется. Исходный `data/models/yolo/best.pt` сохранён без изменений как исторический артефакт.

Portable checkpoint имеет размер 44 223 032 байта и SHA-256 `9ce6629e4ab69f78c157c350eccade3ff431d3ccfc34373da47720d703381a23`. Файл хранится в Git LFS, как и остальные `.pt`-артефакты в `data/models/yolo/`.

Детектор читает `imgsz`, `iou` и `max_det` из `args.yaml`, расположенного рядом с checkpoint-ом. Для portable checkpoint будет использован `data/models/yolo/args.yaml`: в нём зафиксированы настройки обучения `imgsz: 1280`, `iou: 0.7`, `max_det: 300`. Если файла нет, используются безопасные значения `640`, `0.7` и `300` соответственно.

Явные аргументы конструктора имеют приоритет над содержимым `args.yaml`. Задайте `training_args_path`, если метаданные модели хранятся в другом месте. Допустимый диапазон `conf_threshold` и `iou_threshold` — от `0.0` до `1.0`.

```python
strict_detector = YOLODetector(
    model_path="data/models/yolo/construction_equipment_detector_best_portable.pt",
    device="cuda:0",
    conf_threshold=0.7,
    imgsz=1280,
    iou_threshold=0.7,
    max_detections=300,
)
```
