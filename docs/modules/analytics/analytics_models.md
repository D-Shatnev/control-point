# Контракты аналитики

Исходные и вычисленные модели определены в [`models.py`](../../../src/control_point/analytics/models.py).

## Вход

[`AnalyticsInput`](../../../src/control_point/analytics/models.py) содержит `project_timezone` с IANA-идентификатором, например `Europe/Moscow`. Все даты этапов и фактов должны быть timezone-aware; pipeline переводит их в эту зону через `ZoneInfo`. Это сохраняет корректность календаря на переходах DST. `ResourceRequirement.planned_hours` принимает только конечные неотрицательные числа: `NaN` и бесконечности отклоняются.

## Временной контракт timeline

[`AnalyticsTimeline`](../../../src/control_point/analytics/models.py) хранит две разные точки времени:

- `last_observed_at` — точное время последнего снимка камеры;
- `analytics_as_of` — конец последнего часового bucket, уже начисленного в подтверждённый факт.

Например, снимок в `10:01` подтверждает bucket `10:00–11:00`: `last_observed_at = 10:01`, а `analytics_as_of = 11:00`. Прогресс, календарная ёмкость, риск и `current_stage_ids` относятся к `analytics_as_of`; время камеры остаётся доступно для аудита и подписи обновления.

[`AnalyticsInput`](../../../src/control_point/analytics/models.py) — неизменяемый snapshot, загружаемый API из БД:

```python
AnalyticsInput(
    project_id=7,
    working_schedule=WorkingSchedule(time(8), time(20)),
    baseline_stages=(...),
    equipment_facts=(...),
)
```

[`BaselineStage`](../../../src/control_point/analytics/models.py) задаёт временной интервал этапа `[starts_at, deadline_at)` и план по классам техники через [`ResourceRequirement`](../../../src/control_point/analytics/models.py).

[`EquipmentFact`](../../../src/control_point/analytics/models.py) содержит timestamp и количества, обнаруженные камерой. Timestamp должен быть timezone-aware; все факты одного расчёта должны иметь общий UTC-offset.

## Timeline

[`AnalyticsTimeline`](../../../src/control_point/analytics/models.py) хранит baseline, календарь и [`TimelineHour`](../../../src/control_point/analytics/models.py).

```python
TimelineHour(
    starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
    confirmed_machine_hours={EquipmentClass.EXCAVATOR: 2},
    has_observation=True,
)
```

`has_observation=True` означает, что в час пришёл хотя бы один факт камеры. Пустой mapping при этом означает подтверждённое отсутствие обнаруженной техники. `has_observation=False` — данных камеры в окне нет.

Все модели и patches immutable: mappings копируются в `MappingProxyType`, а последовательности — в tuple.
