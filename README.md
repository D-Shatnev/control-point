# Control Point

Платформа интеллектуального мониторинга строительных объектов. Объединяет
компьютерное зрение, визуально-языковые модели и предиктивную аналитику,
чтобы в реальном времени сопоставлять фактические работы на площадке с
календарным планом, выявлять простои техники и прогнозировать сроки
завершения этапов.

## Архитектура

Пайплайн обработки:

| # | Модуль | Вход | Выход | Документация |
|---|--------|------|-------|--------------|
| 1 | `ppr` | CSV/XLSX календарного плана или PDF ППР | внутреннее представление ППР (`Job`/`Task`/`Allocation`) | [ppr.md](docs/modules/ppr.md) |
| 2 | `rag` | JSON-каталоги работ | Qdrant-индекс (`job_headers`, `job_leaves`) для поиска по нормативам ФСНБ-2022 | [rag.md](docs/modules/rag.md) |
| 3 | `detector` | кадры со стройплощадки | детекции техники (`Detection`: класс, bbox, confidence) | [yolo_detector.md](docs/modules/yolo_detector.md) |
| 4 | `vlm` | PDF-страницы, изображения, промпты | JSON-ответы VLM (OpenAI-compatible API) | [vlm.md](docs/modules/vlm.md) |
| 5 | `analytics` | факты (детекции техники) + baseline-этапы | `AnalyticsResult` (прогресс, риски, статусы, инсайты) | [analytics.md](docs/modules/analytics.md) |
| 6 | `storage` | — | SQLite-хранилище проектов, этапов, фактов, детекций | [storage](src/control_point/storage/) |
| 7 | `web_interface` (API + UI) | HTTP-запросы | REST API + Jinja/JS UI | [pipeline.md](docs/modules/pipeline.md) |

## Структура проекта

```text
control-point/
├── data/
│   ├── db/                       # SQLite-база
│   ├── input/projects/           # Загруженные файлы проектов
│   ├── models/                   # Веса моделей
│   └── output/                   # Артефакты обучения и оценки
├── docs/
│   ├── modules/                  # Документация по модулям
│   └── training/                 # Отчёты по обучению моделей
├── scripts/
│   ├── dataset/                  # Подготовка YOLO-датасета
│   ├── knowledge_base/           # Сборка Qdrant-индекса
│   └── train/                    # Обучение детектора и классификатора
├── src/control_point/
│   ├── analytics/                # Прогнозы, прогресс, статусы
│   ├── api/                      # REST API (FastAPI)
│   ├── application/              # Сервисный слой
│   ├── detector/                 # YOLO-детектор техники
│   ├── fact_generator/           # Генерация фактов из кадров
│   ├── ppr/                      # Парсинг ППР, генерация этапов
│   ├── rag/                      # Векторный поиск (Qdrant)
│   ├── storage/                  # SQLite-хранилище
│   ├── vlm/                      # HTTP-клиент к VLM
│   └── web_interface/            # Jinja + JS UI
├── tests/                        # Pytest
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
└── uv.lock
```

## Требования

- **Python** >= 3.13
- **uv** — управление зависимостями
- **Docker** + **Docker Compose** — для запуска стека
- **GPU с NVIDIA** — для VLM и YOLO
- **Git LFS** — веса моделей
- **Qdrant** — векторная БД для RAG
- **VLM-бэкенд** — OpenAI-compatible API

## Быстрый старт (Docker)

```bash
# 1. Получить веса моделей через Git LFS
git lfs install
git lfs pull

# 2. Скопировать .env.example в .env
cp .env.example .env

# 3. Поднять стек
docker compose up -d

# 4. Проверить статус
docker compose ps
docker compose logs -f
"""

После запуска:
- **UI**: http://localhost:8000 ?
- **API (Swagger)**: http://localhost:8000/docs ?
- **Qdrant**: http://localhost:6333 ?

> Порты и URL — уточняются.

## Локальная разработка (без Docker)

"""bash
# Установка зависимостей
uv sync

# Запуск приложения
uv run python -m control_point.main
```

## Конфигурация (.env)

```text
# Хранилище
DB_PATH=data/db/control_point.sqlite3
INPUT_DATA_DIR=data/input

# Модели
YOLO_MODEL_PATH=data/models/yolo/best.pt
TABLE_CLASSIFIER_PATH=data/models/ppr/table_classifier.pt

# VLM
VLM_BASE_URL=http://localhost:8000/v1
VLM_API_KEY=...
VLM_MODEL=...

# RAG / Qdrant
QDRANT_URL=http://localhost:6333
QDRANT_API_KEY=...
```

> Полный список переменных — в `.env.example`.

## Модели

### YOLO-детектор строительной техники

- **Классы:** 16 классов техники (экскаватор, самосвал, бульдозер, автокран,
  каток, грейдер, автобетоносмеситель, вилочный погрузчик, погрузчик,
  экскаватор-погрузчик, мини-погрузчик, грузовик с прицепом, башенный кран,
  кран-манипулятор, буровая установка, автобетононасос).
- **Веса:** `data/models/yolo/best.pt`, `data/models/yolo/construction_equipment_detector_best_portable.pt`.
- **Документация по обучению:** [docs/training/construction_equipment/](docs/training/construction_equipment/).
- **Метрики:** TODO

### Классификатор страниц ППР (есть таблица / нет таблицы)

Бинарный классификатор на базе ResNet-18 с замороженным backbone и заменённой
головой. Обучен на 350/76 изображениях страниц реальных документов (ППР,
дипломные работы). Вход — 384×384 (нестандартное разрешение из-за тонких
границ таблиц). Лучшая `val_acc = 0.934`.

- **Веса:** `data/models/ppr/table_classifier.pt`.
- **Скрипт обучения:** `scripts/train/classifier/fitting.py`.
- **Документация:** [docs/training/tables_detector/summary.md](docs/training/tables_detector/summary.md).


## Разработка

```bash
# Линтинг
uv run ruff check .

# Форматирование
uv run ruff format .

# Тесты
uv run pytest
```

## Документация

- **Модули:** [docs/modules/](docs/modules/) — ppr, rag, vlm, analytics, yolo_detector, pipeline.
- **Обучение:** [docs/training/](docs/training/) — construction_equipment, tables_detector.