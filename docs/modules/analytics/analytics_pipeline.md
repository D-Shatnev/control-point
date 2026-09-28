# Pipeline аналитики

Реализация находится в [`pipeline.py`](../../../src/control_point/analytics/pipeline.py).

## Базовый timeline

[`AnalyticsPipeline.build_timeline()`](../../../src/control_point/analytics/pipeline.py) выполняет:

1. проверку timezone фактов;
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

Если фактов нет, timeline остаётся валидным, но не содержит часов:

```python
AnalyticsTimeline(starts_at=None, ends_at=None, hours=())
```

Факты должны иметь timezone. Pipeline отклоняет naive datetime и смесь разных UTC-offset в одном запросе: иначе одно и то же часовое окно нельзя определить однозначно.
