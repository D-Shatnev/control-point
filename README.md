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
| 7 | `web_interface` (API + UI) | HTTP-запросы | REST API + статический JS UI | [pipeline.md](docs/modules/pipeline.md) |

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

## Запуск в Docker

`docker-compose.yml` поднимает два сервиса: API/UI и Qdrant. VLM в compose не
входит: он должен быть доступен отдельно по OpenAI-compatible
chat-completions endpoint. API-контейнер подключается к VLM на Docker host по
`host.docker.internal` или к удалённому провайдеру через
`VLLM_DOCKER_BASE_URL`.

```bash
# 1. Получить веса моделей через Git LFS
git lfs install
git lfs pull

# 2. Скопировать .env.example в .env
cp .env.example .env

# 3. Указать VLM endpoint и ключ в .env.
# Для VLM на Docker host оставьте VLLM_DOCKER_BASE_URL из .env.example.
# Для удалённого провайдера укажите полный путь /v1/chat/completions.

# 4. Собрать образ и поднять API/UI с Qdrant
docker compose up -d --build

# 5. Проверить статус и readiness API
docker compose ps
curl --fail http://localhost:${WEB_PORT:-80}/ready
docker compose logs -f api
```

После запуска:
- **UI**: `http://localhost:${WEB_PORT:-80}/`
- **API (Swagger)**: `http://localhost:${WEB_PORT:-80}/docs`
- **liveness**: `http://localhost:${WEB_PORT:-80}/health`
- **readiness**: `http://localhost:${WEB_PORT:-80}/ready`
- **Qdrant**: `http://localhost:6333/dashboard`

`/health` проверяет, что HTTP-процесс жив. `/ready` дополнительно проверяет
доступность SQLite persistence и используется Docker healthcheck.

> Compose резервирует NVIDIA GPU для API, так как детектор по умолчанию
> использует `cuda:0`. Для CPU-развёртывания требуется отдельная адаптация
> `docker-compose.yml` и настройки detector device.

## Локальная разработка (без Docker)

```bash
# Установка зависимостей
uv sync

# Запуск API и браузерного UI
uv run uvicorn control_point.main:app --host 127.0.0.1 --port 8080

# Проверка API
curl --fail http://127.0.0.1:8080/ready
```

## Конфигурация (.env)

```text
# Хранилище
CONTROL_POINT_DB_PATH=data/db/control_point.db
INPUT_DATA_DIR=data/input

# Runtime limits
CONTROL_POINT_MAX_UPLOAD_BYTES=20971520
CONTROL_POINT_MAX_IMAGE_PIXELS=40000000
CONTROL_POINT_MAX_FRAMES_PER_REQUEST=50
CONTROL_POINT_MAX_CONCURRENT_OPERATIONS=2

# Классификатор таблиц ППР
TABLES_DETECTION_MODEL_PATH=data/models/ppr/table_classifier.pt
TABLES_DETECTOR_DEVICE=cpu

# VLM для локального запуска: полный URL chat-completions endpoint
VLLM_BASE_URL=http://localhost:8000/v1/chat/completions
VLLM_API_KEY=...
VLLM_MODEL_CLIENT_NAME=Qwen/Qwen3-VL-8B-Instruct

# VLM для API в Docker: localhost контейнера не является Docker host
VLLM_DOCKER_BASE_URL=http://host.docker.internal:8000/v1/chat/completions

# RAG / Qdrant
QDRANT_HOST=localhost
QDRANT_PORT=6333
EMBED_MODEL=sergeyzh/rubert-tiny-sts-v2
RERANK_MODEL=sshalimov04/ru-reranker-edge-150m
```

Полный список переменных и значения по умолчанию — в [`.env.example`](.env.example).

## Подготовка базы знаний RAG

Генерация ППР из календарного плана использует Qdrant-коллекции `job_headers`
и `job_leaves`. Их отсутствие приводит к ошибке обработки календаря. Проверить
наличие коллекций можно так:

```bash
curl --fail http://localhost:6333/collections
```

Индексатор читает JSON-каталоги с именем `jobs_*.json` и создаёт обе
коллекции. Запускайте его из checkout репозитория, а не из API-контейнера:
скрипты исключены из Docker image.

`docker-compose.yml` публикует Qdrant на `127.0.0.1:6333` (только loopback,
недоступно снаружи хоста), поэтому индексатор можно запускать прямо на
сервере с работающим `docker compose up`:

```bash
# Если JSON уже подготовлены
QDRANT_HOST=127.0.0.1 QDRANT_PORT=6333 \
uv run python scripts/knowledge_base/make_index.py /path/to/jobs-directory

# Полностью пересобрать существующие коллекции (destructive)
QDRANT_HOST=127.0.0.1 QDRANT_PORT=6333 \
uv run python scripts/knowledge_base/make_index.py /path/to/jobs-directory --replace
```

Подробнее о подготовке XML ФСНБ-2022 и JSON-каталогов — в
[`scripts/knowledge_base/README.md`](scripts/knowledge_base/README.md). Даже с
заполненным RAG VLM остаётся необходимым для работ, для которых не найден
нормативный аналог.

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
uv run ruff check --fix src tests

# Форматирование
uv run ruff format .

# Тесты
uv run pytest
```

## Документация

- **Модули:** [docs/modules/](docs/modules/) — ppr, rag, vlm, analytics, yolo_detector, pipeline.
- **Обучение:** [docs/training/](docs/training/) — construction_equipment, tables_detector.
