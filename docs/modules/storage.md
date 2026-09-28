# Хранилище проектов и фактов

## Назначение

Модуль `control_point.storage` хранит данные проектов, плановых этапов, машиночасов, дополнительного контекста и неизменяемых фактов детекции. Он предоставляет предметный Python API и скрывает SQL-выражения, соединения и транзакции SQLite от кода сайта и pipeline.

Изображения хранятся непосредственно в SQLite как BLOB: для контекстных изображений — в таблице `context_images`, для фактов — в таблице `facts`.

## Быстрый старт

```python
from datetime import UTC, date, datetime, time

from control_point.storage import (
    ControlPointStorage,
    FactDetectionInput,
    WorkingHours,
)

storage = ControlPointStorage()

project = storage.create_project(
    name="Строительная площадка",
    working_hours=WorkingHours(start=time(8), end=time(18)),
    context_text="Въезд через северные ворота.",
)

stage = storage.create_stage(
    project_id=project.id,
    name="Разработка грунта",
    planned_start_date=date(2024, 3, 1),
    planned_end_date=date(2024, 3, 20),
)
storage.set_stage_equipment_hours(stage.id, "excavator", 120.5)

fact = storage.create_fact(
    project_id=project.id,
    captured_at=datetime(2024, 3, 10, 12, 30, tzinfo=UTC),
    image=jpeg_bytes,
    media_type="image/jpeg",
    detections=[
        FactDetectionInput(
            equipment_name="excavator",
            bbox=(12.0, 24.0, 260.0, 400.0),
        )
    ],
)
```

Конструктор `ControlPointStorage()` по умолчанию создаёт или открывает файл `data/db/control_point.sqlite3`. Можно передать другой путь, например для тестов или другого развёртывания:

```python
storage = ControlPointStorage("/var/lib/control-point/control_point.sqlite3")
```

Родительский каталог файла создаётся автоматически. Инициализация схемы идемпотентна: повторное создание экземпляра не удаляет существующие данные.

## Устройство SQLite

Для каждого соединения включаются следующие настройки:

- `PRAGMA foreign_keys = ON` — обеспечиваются внешние ключи и каскадные удаления;
- `PRAGMA journal_mode = WAL` — читатели не блокируют запись, пока выполняется короткая транзакция;
- каждая публичная операция использует отдельную транзакцию: она фиксируется при успехе и откатывается при исключении.

Хранилище рассчитано на один backend-процесс с небольшим числом одновременных загрузок.

## ER-диаграмма

```mermaid
erDiagram
    PROJECTS {
        INTEGER id PK
        TEXT name
        TEXT working_day_start "NULL or HH:MM:SS"
        TEXT working_day_end "NULL or HH:MM:SS"
        TEXT context_text
    }

    PROJECT_STAGES {
        INTEGER id PK
        INTEGER project_id FK
        TEXT name
        TEXT planned_start_date "YYYY-MM-DD, inclusive"
        TEXT planned_end_date "YYYY-MM-DD, inclusive"
    }

    STAGE_EQUIPMENT_HOURS {
        INTEGER stage_id PK, FK
        TEXT equipment_name PK
        REAL machine_hours "> 0"
    }

    CONTEXT_IMAGES {
        INTEGER id PK
        INTEGER project_id FK
        TEXT media_type
        BLOB content
    }

    FACTS {
        INTEGER id PK
        INTEGER project_id FK
        TEXT captured_at "ISO-8601 datetime with offset"
        TEXT media_type
        BLOB image
    }

    FACT_DETECTIONS {
        INTEGER id PK
        INTEGER fact_id FK
        TEXT equipment_name
        REAL x_min
        REAL y_min
        REAL x_max
        REAL y_max
    }

    PROJECTS ||--o{ PROJECT_STAGES : "has"
    PROJECTS ||--o{ CONTEXT_IMAGES : "has"
    PROJECTS ||--o{ FACTS : "has"
    PROJECT_STAGES ||--o{ STAGE_EQUIPMENT_HOURS : "plans"
    FACTS ||--o{ FACT_DETECTIONS : "contains"
```

## Таблицы и ограничения

### `projects`

Хранит проект, его ежедневное расписание и один блок дополнительного текста.

- `name` не может быть пустым или состоять только из пробелов;
- `working_day_start` и `working_day_end` либо оба `NULL`, либо оба заполнены;
- оба `NULL` означают круглосуточный режим;
- равные границы расписания запрещены;
- время начала позже времени окончания описывает смену, переходящую через полночь.

В публичном API расписание представлено immutable-моделью `WorkingHours`. Начало и конец имеют тип `datetime.time`.

### `project_stages`

Хранит этапы проекта. Плановые даты — календарные значения ISO-8601 `YYYY-MM-DD`; обе границы включительны. Например, факт, снятый `2024-03-20T23:59:00+00:00`, относится к этапу с датой завершения `2024-03-20`.

`planned_start_date` не может быть позже `planned_end_date`.

### `stage_equipment_hours`

Хранит плановые машиночасы техники на этапе.

- пара `(stage_id, equipment_name)` уникальна: у одного вида техники на одном этапе может быть только одно количество машиночасов;
- `machine_hours` должно быть строго больше нуля;
- `equipment_name` — непустое имя YOLO-класса, например `excavator`;
- API создаёт или заменяет это значение операцией `set_stage_equipment_hours()`.

Валидацию принадлежности имени актуальному перечню классов YOLO выполняет вызывающий код на границе приложения. Справочник классов в БД намеренно не создаётся.

### `context_images`

Хранит дополнительный визуальный контекст проекта. `content` содержит исходные байты изображения, `media_type` — MIME-тип, например `image/jpeg` или `image/png`.

### `facts`

Хранит исходное изображение обработанного кадра и точное время съёмки.

- `captured_at` — timezone-aware `datetime`, сериализованный в ISO-8601 с UTC-смещением;
- `image` содержит BLOB исходного изображения;
- `media_type` требуется для корректной HTTP-выдачи BLOB.

### `fact_detections`

Хранит результаты детекции, принадлежащие факту.

- `equipment_name` — имя класса YOLO;
- bbox задаётся пиксельными координатами `(x_min, y_min, x_max, y_max)`;
- гарантируется `x_min < x_max` и `y_min < y_max`;
- `class_id` и `confidence` не сохраняются согласно текущей модели предметной области.

## Каскадные удаления

Удаление родительской записи очищает все зависимые записи в той же транзакции:

| Удаляемая сущность | Удаляемые зависимости |
| --- | --- |
| Проект | Этапы, машиночасы, контекстные изображения, факты и детекции |
| Этап | Машиночасы этапа |
| Факт | BLOB изображения и все его детекции |

Контекстные изображения удаляются отдельно и не влияют на проект или его другие данные.

## Модели данных

Модели в `control_point.storage.models` являются замороженными dataclass-объектами:

| Модель | Назначение |
| --- | --- |
| `WorkingHours` | Ежедневный рабочий интервал либо режим 24/7 |
| `Project` | Проект, расписание и текстовый контекст |
| `ProjectStage` | Этап с включительными плановыми датами |
| `StageEquipmentHours` | Машиночасы одного вида техники на этапе |
| `StageWithEquipmentHours` | Этап вместе со всеми его машиночасами |
| `StoredImage` | Байты изображения и MIME-тип |
| `ContextImage` | Контекстное изображение проекта |
| `Fact` | Метаданные неизменяемого факта |
| `FactDetectionInput` | Входная детекция при создании факта |
| `FactDetection` | Сохранённая неизменяемая детекция |
| `FactWithDetections` | Факт вместе с BLOB-изображением и детекциями |

## API `ControlPointStorage`

Все методы чтения или изменения несуществующего объекта выбрасывают `KeyError`. Некорректные значения выбрасывают `ValueError` до записи данных.

### Инициализация

| Метод | Назначение |
| --- | --- |
| `ControlPointStorage(database_path=DEFAULT_DATABASE_PATH)` | Открывает или создаёт базу и инициализирует схему |
| `initialize()` | Идемпотентно создаёт таблицы и индексы |

### Проекты

| Метод | Назначение |
| --- | --- |
| `create_project(name, working_hours=None, context_text="")` | Создаёт проект; отсутствие расписания означает 24/7 |
| `get_project(project_id)` | Возвращает один проект |
| `list_projects()` | Возвращает все проекты по возрастанию идентификатора |
| `update_project(project_id, *, name=None, working_hours=None, context_text=None)` | Изменяет только переданные поля проекта |
| `delete_project(project_id)` | Удаляет проект и все зависимые данные |

### Контекстные изображения

| Метод | Назначение |
| --- | --- |
| `add_context_image(project_id, content, media_type)` | Добавляет BLOB-изображение к проекту |
| `get_context_image(image_id)` | Возвращает изображение, MIME-тип и байты |
| `list_context_images(project_id)` | Возвращает все контекстные изображения проекта с байтами |
| `delete_context_image(image_id)` | Удаляет одно контекстное изображение |

### Этапы

| Метод | Назначение |
| --- | --- |
| `create_stage(project_id, name, planned_start_date, planned_end_date)` | Создаёт этап проекта |
| `get_stage(stage_id)` | Возвращает один этап |
| `list_stages(project_id)` | Возвращает этапы проекта, упорядоченные по датам |
| `update_stage(stage_id, *, name=None, planned_start_date=None, planned_end_date=None)` | Обновляет только переданные поля, проверяя итоговый диапазон дат |
| `delete_stage(stage_id)` | Удаляет этап и его машиночасы |

### Машиночасы

| Метод | Назначение |
| --- | --- |
| `set_stage_equipment_hours(stage_id, equipment_name, machine_hours)` | Создаёт или заменяет машиночасы для пары этап/техника |
| `get_stage_equipment_hours(stage_id, equipment_name)` | Возвращает машиночасы одного вида техники |
| `list_stage_equipment_hours(stage_id)` | Возвращает все машиночасы этапа по имени техники |
| `delete_stage_equipment_hours(stage_id, equipment_name)` | Удаляет машиночасы указанной техники с этапа |
| `get_stage_details(stage_id)` | Возвращает этап и все его машиночасы одним объектом |

### Неизменяемые факты и детекции

| Метод | Назначение |
| --- | --- |
| `create_fact(project_id, captured_at, image, media_type, detections)` | Атомарно сохраняет факт, BLOB-изображение и список детекций |
| `get_fact(fact_id)` | Возвращает факт, BLOB-изображение и детекции |
| `get_fact_image(fact_id)` | Возвращает только изображение факта и MIME-тип |
| `list_facts(project_id, *, captured_from=None, captured_to=None)` | Возвращает метаданные фактов в указанном включительном интервале времени |
| `delete_fact(fact_id)` | Удаляет факт, BLOB-изображение и детекции |
| `list_facts_for_stage(stage_id)` | Возвращает факты проекта, чья локальная календарная дата входит в даты этапа |
| `list_fact_detections(fact_id)` | Возвращает детекции одного факта без загрузки изображения |

У фактов и детекций нет методов обновления, создания или удаления по отдельности. Детекции разрешено создать только внутри `create_fact()`, а удалить — только вместе с фактом через `delete_fact()`.

## Интеграция с YOLO

Хранилище не зависит от реализации детектора. Код pipeline преобразует результат `Detection` в `FactDetectionInput`, оставляя только согласованные поля `class_name` и `bbox`:

```python
from control_point.storage import FactDetectionInput

stored_detections = [
    FactDetectionInput(
        equipment_name=detection.class_name,
        bbox=detection.bbox,
    )
    for detection in detector.detect(image)
]
```

Затем `stored_detections` передаётся в `create_fact()`. Такая граница сохраняет независимость YOLO-инференса от SQLite и не сохраняет неиспользуемые `class_id` и `confidence`.
