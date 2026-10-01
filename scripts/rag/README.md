# Подготовка базы знаний: нормативы ФСНБ-2022

Скрипты преобразуют XML-выгрузку ФСНБ-2022 (Минстрой) в JSON-каталоги работ
и собирают на их основе детерминированный Qdrant-индекс для
`control_point.rag.Searcher`.

## Порядок выполнения

```bash
# 1. Перейти в директорию скриптов для наполнения базы знаний

cd scripts/rag/

# 2. Скачать и распаковать XML ФСНБ-2022.
#    Источник: https://fgiscs.minstroyrf.ru/frsn/fsnb
#    Ожидаемая структура:
#      scripts/rag/
#        ГЭСН.xml
#        ФСБЦ_Мат&Оборуд.xml
#        ФСБЦ_Маш.xml

# 3. Собрать JSON-каталоги работ из XML.
uv run python parse_ppr_base.py

# 4. Собрать Qdrant-индекс. При первом запуске — без флага.
uv run python make_index.py

# Пересборка поверх существующего индекса — с явным destructive-флагом.
uv run python scripts/rag/make_index.py --replace
```

`parse_ppr_base.py` читает XML из текущей директории и записывает JSON в `scripts/rag/base`. \ 
`make_index.py` принимает путь к папке с `jobs_*.json` (по умолчанию — `./base`).

`--replace` удаляет существующие коллекции Qdrant и создаёт новые поколения
с нуля — это гарантирует, что устаревшие эмбеддинги не останутся в индексе.
Без флага `make_index.py` создаёт новое поколение рядом со старым,
`Searcher` подхватывает активное.

## Артефакты и зависимости

- **XML ФСНБ-2022** (`ГЭСН.xml`, `ФСБЦ_Мат&Оборуд.xml`, `ФСБЦ_Маш.xml`) —
  источник нормативов.
- **`parse_ppr_base.py`** → `./base/jobs_<SOURCE>.json` — работы в
  JSON-формате `Job` (см. `PPRManager.job_to_dict`).
- **`make_index.py`** → две коллекции Qdrant: `job_headers` (заголовки работ)
  и `job_leaves` (ресурсы и операции).
- **`--replace`** — destructive: удаляет коллекции и пересобирает с нуля.

## Проверка результата

После `make_index.py` в логах:

```text
INFO Loaded N jobs from jobs_ГЭСН.json
INFO RAG index completed: X headers, Y leaves
```

Если `jobs_*.json` не найдены — `parse_ppr_base.py` не был запущен или
указывает не на ту папку.

## Расширение списка источников

Чтобы добавить новые нормативные базы (`ГЭСНм`, `ГЭСНмр`, `ГЭСНп`, `ГЭСНр`):

1. Раскомментировать нужные строки в `GESN_FILES` в `parse_ppr_base.py`.
2. Пересобрать каталоги и индекс:

   ```bash
   uv run python parse_ppr_base.py
   uv run python make_index.py --replace
   ```

Каждый источник даст свой `jobs_<SOURCE>.json` в `/base`, а
`make_index.py` объединит их в один индекс.