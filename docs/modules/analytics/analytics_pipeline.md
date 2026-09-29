# Pipeline аналитики

Реализация находится в [`pipeline.py`](../../../src/control_point/analytics/pipeline.py).

## Базовый timeline

[`AnalyticsPipeline.build_timeline()`](../../../src/control_point/analytics/pipeline.py) выполняет:

1. проверку IANA timezone проекта и timezone-aware дат;
2. нормализацию фактов и этапов в `AnalyticsInput.project_timezone`;
2. группировку фактов по часовым окнам;
3. max pooling количества для каждого класса;
4. создание пустых окон между первым и последним фактом.

Пример фактов:

```text
10:05 → 2 экскаватора
10:55 → 1 экскаватор, 3 самосвала
12:15 → 1 самосвал
```

Результат:

```text
10:00 → excavator: 2, dump_truck: 3
11:00 → нет наблюдения
12:00 → dump_truck: 1
```

Числа не суммируются по кадрам: в одном часе берётся максимум одновременного присутствия.

## Полный расчёт

[`AnalyticsPipeline.calculate()`](../../../src/control_point/analytics/pipeline.py) вызывает все доступные расчёты и возвращает [`AnalyticsResult`](../../../src/control_point/analytics/models.py): календарь, активные этапы, распределение, прогресс, риски и качество данных.

## Граничные случаи

Если фактов нет, timeline остаётся валидным, но не содержит часов. `DataQualityPatch.is_data_unavailable` становится `True`, а status/presentation возвращают `untracked/data_unavailable` и один project alert:

```python
AnalyticsTimeline(starts_at=None, last_observed_at=None, analytics_as_of=None, hours=())
```

Факты и этапы должны иметь timezone. Pipeline принимает разные aware-offset, переводит их в IANA-зону проекта и поэтому поддерживает DST без требования общего UTC-offset. Bucket всегда выравнивается по локальному часу проекта: факт в `10:01` в `Asia/Kathmandu` относится к `10:00–11:00`, а не к `09:45–10:45`. Часовой факт с `10:01` создаёт `analytics_as_of = 11:00`: один и тот же bucket не остаётся будущей календарной ёмкостью.
