# Подготовка базы знаний: нормативы ФСНБ-2022

Скрипты преобразуют XML-выгрузку ФСНБ-2022 (Минстрой) в JSON-каталоги работ
и собирают на их основе детерминированный Qdrant-индекс для
`control_point.rag.Searcher`.

Исходные XML и промежуточные артефакты в репозитории не хранятся — путь к
рабочей папке задаётся через `DATASET_WORKSPACE`.

## Порядок выполнения

```bash
export DATASET_WORKSPACE=/path/to/fsnb-workspace

# 1. Скачать и распаковать XML ФСНБ-2022 в $DATASET_WORKSPACE.
#    Источник: https://fgiscs.minstroyrf.ru/frsn/fsnb
#    Ожидаемая структура:
#      $DATASET_WORKSPACE/
#        ГЭСН.xml
#        ФСБЦ_Мат&Оборуд.xml
#        ФСБЦ_Маш.xml

# 2. Собрать JSON-каталоги работ из XML.
uv run python scripts/rag/parse_ppr_base.py

# 3. Собрать Qdrant-индекс. При первом запуске — без флага.
uv run python scripts/rag/make_index.py

# Пересборка поверх существующего индекса — с явным destructive-флагом.
uv run python scripts/rag/make_index.py --replace
```

`parse_ppr_base.py` читает XML из `$DATASET_WORKSPACE`. `make_index.py`
принимает путь к папке с `jobs_*.json` (по умолчанию — `./storage/base`).

`--replace` удаляет существующие коллекции Qdrant и создаёт новые поколения
с нуля — это гарантирует, что устаревшие эмбеддинги не останутся в индексе.
Без флага `make_index.py` создаёт новое поколение рядом со старым,
`Searcher` подхватывает активное.

## Артефакты и зависимости

- **XML ФСНБ-2022** (`ГЭСН.xml`, `ФСБЦ_Мат&Оборуд.xml`, `ФСБЦ_Маш.xml`) —
  источник нормативов.
- **`parse_ppr_base.py`** → `storage/base/jobs_<SOURCE>.json` — работы в
  JSON-формате `Job` (см. `PPRManager.job_to_dict`).
- **`make_index.py`** → две коллекции Qdrant: `job_headers` (заголовки работ)
  и `job_leaves` (ресурсы и операции).
- **`--replace`** — destructive: удаляет коллекции и пересобирает с нуля.

## Ручная подготовка XML

1. Открыть [ФСНБ-2022](https://fgiscs.minstroyrf.ru/frsn/fsnb) на портале
   ФГИС ЦС.
2. Скачать архив с документами **последней редакции** (ФСНБ-2022 дополнение №19 (приказ Минстроя России от 12.08.2026 № 527)).
3. Распаковать в `$DATASET_WORKSPACE` так, чтобы XML лежали в корне рабочей
   папки:

   - `ГЭСН.xml` — государственные элементные сметные нормы: работы, ресурсы,
     единицы измерения.
   - `ФСБЦ_Мат&Оборуд.xml` — федеральный сборник сметных цен на материалы
     и оборудование.
   - `ФСБЦ_Маш.xml` — федеральный сборник сметных цен на машины и механизмы.

## Проверка результата

После `make_index.py` в логах:

```text
INFO Loaded N jobs from jobs_ГЭСН.json
INFO RAG index completed: X headers, Y leaves
```

Если `jobs_*.json` не найдены — `parse_ppr_base.py` не был запущен или
указывает не на ту папку. Проверьте `$DATASET_WORKSPACE` и наличие
`ГЭСН.xml` в нём.

## Расширение списка источников

Чтобы добавить новые нормативные базы (`ГЭСНм`, `ГЭСНмр`, `ГЭСНп`, `ГЭСНр`):

1. Скачать соответствующие XML из архива ФСНБ-2022 и положить в
   `$DATASET_WORKSPACE`.
2. Раскомментировать нужные строки в `GESN_FILES` в `parse_ppr_base.py`.
3. Пересобрать каталоги и индекс:

   ```bash
   uv run python scripts/rag/parse_ppr_base.py
   uv run python scripts/rag/make_index.py --replace
   ```

Каждый источник даст свой `jobs_<SOURCE>.json` в `storage/base`, а
`make_index.py` объединит их в один индекс.