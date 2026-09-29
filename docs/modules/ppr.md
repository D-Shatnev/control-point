# PPR: извлечение и создание производственного плана

Модуль [`control_point.ppr`](../../src/control_point/ppr/__init__.py) создаёт
единый доменный документ PPR из двух источников:

- готового PDF ППР через VLM-agent;
- календарного CSV через RAG-нормативы с VLM fallback для ненайденных работ.

Результат содержит иерархию `PPR → Job → Task → Allocation`. Он служит
черновиком, который пользователь должен проверить и утвердить перед созданием
hard baseline этапов проекта.

## Доменные модели

[`models.py`](../../src/control_point/ppr/models.py) определяет:

- `PPR` — документ и его jobs;
- `Job` — вид работ с плановыми датами;
- `Task` — операция внутри вида работ;
- `Allocation` — ресурс с типом, quantity, standard и unit.

Списочные поля создаются через `default_factory`, поэтому состояние jobs, tasks
и allocations не разделяется между экземплярами моделей.

## Извлечение PDF

[`PPRExtractor`](../../src/control_point/ppr/extractor/extractor.py) выполняет
существующий bounded workflow:

1. классифицирует страницы PDF как таблицы или текст через
   [`detect_tables_in_pdf()`](../../src/control_point/ppr/extractor/tables_detector.py);
2. создаёт Pydantic AI agent из [`get_agent()`](../../src/control_point/ppr/extractor/agent.py);
3. передаёт единый mutable run context
   [`PPRDeps`](../../src/control_point/ppr/extractor/dependencies.py);
4. ограничивает agent 15 tool calls;
5. возвращает структурированный `PPR` либо `None`, если исчерпан лимит вызовов
   инструментов.

[`describe_pages()`](../../src/control_point/ppr/extractor/tools.py) отдаёт
preview страниц, а [`get_pages_content()`](../../src/control_point/ppr/extractor/tools.py)
возвращает текст или PNG для табличных страниц. Один tool call запрашивает не
более пяти страниц; повторные обращения к несуществующим страницам завершаются
`ModelRetry`.

Классификатор таблиц — внешний LFS artifact:

```text
data/models/ppr/table_classifier.pt
```

Его путь задаётся через `TABLES_DETECTION_MODEL_PATH`; пример находится в
[`.env.example`](../../.env.example).

## Создание из календарного CSV

[`PPRGenerator`](../../src/control_point/ppr/generator/generator.py) сохраняет
следующую бизнес-последовательность:

1. читает календарные строки `name,start,stop`;
2. находит иерархию работы в package resource
   [`jobs_catalog.csv`](../../src/control_point/ppr/resources/jobs_catalog.csv);
3. ищет нормативную работу через RAG;
4. при RAG-совпадении пересчитывает нормативы под профиль объекта, затем для
   альтернатив одной стадии оставляет candidate с медианными прогнозными
   машино-часами и распределяет интервал Job;
5. при отсутствии иерархии или RAG-совпадения вызывает существующий VLM prompt
   decomposition.

Каталог работ является versioned resource пакета, а не свободным файлом рядом с
исходным кодом. Одинаковые CSV-контракты можно проверять без Qdrant и VLM через
инъекцию searcher и hierarchy resolver.

Выбор альтернативы детерминирован: candidates сначала пересчитываются для
текущего профиля объекта, затем сортируются по сумме `machinery` ресурсов в
единице `маш.-час`. Для чётного количества вариантов выбирается нижняя
медиана. Если сравнимых машино-часов нет ни у одного варианта, сохраняется
нижний центральный candidate в исходном порядке каталога.

## Связь с этапами проекта

[`job_to_stage_draft()`](../../src/control_point/ppr/manager/stage_mapper.py)
преобразует `Job` в этап проекта. Для этого job должен иметь даты начала и
окончания, а техника учитывается только при типе `machinery` и единице
`маш.-час` или `чел.-час` согласно текущему контракту mapper.

## Проверка

```sh
uv run --extra dev pytest tests/test_ppr -q
uv run --extra dev ruff check src/control_point/ppr tests/test_ppr
uv run --extra dev pylint src/control_point/ppr tests/test_ppr --score=n
```

Тесты охватывают extractor boundary, RAG-first/VLM-fallback generator,
пересчёт нормативов, каталог работ и grouping tasks.
