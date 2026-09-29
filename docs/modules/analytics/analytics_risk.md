# Риск этапа и необходимый темп

Модуль реализован в [`risk.py`](../../../src/control_point/analytics/risk.py).

[`RiskCalculation.calculate()`](../../../src/control_point/analytics/risk.py) строит [`RiskPatch`](../../../src/control_point/analytics/models.py) с [`StageRisk`](../../../src/control_point/analytics/models.py).

Для этапа с остатком работ:

```text
W_rem = remaining_work_hours
T_avail = available_working_hours
Nplan = planned_speed
Nreq = W_rem / T_avail
```

`planned_speed` рассчитывается один раз по полному календарному интервалу этапа и сохраняется в `StageRisk`; status, insights и presentation используют это готовое значение без повторного вычисления.

Начало будущей календарной ёмкости — `analytics_as_of`, а не точный `last_observed_at`: если факт в `10:01` уже начислил bucket `10:00–11:00`, риск начинается с `11:00`.

Пример:

```text
Остаток: 30 машино-часов
До deadline: 5 рабочих часов
Nreq: 6 машино-часов в час
```

| Ситуация | required_speed | is_overdue |
| --- | --- | --- |
| Работа есть, время есть | `W_rem / T_avail` | `False` |
| Работа завершена | `0` | `False` |
| Deadline прошёл, работа осталась | `None` | `True` |
| Нет ресурсного плана | `None` | `False` |

Модуль нормализует остатки около нуля с помощью `math.isclose`, поэтому следы float-погрешности не создают ложную просрочку.

## Нулевое доступное время до будущего deadline

Возможна ситуация, когда deadline ещё не наступил, но рабочих часов до него уже нет:

```text
Последний факт: 20:00
График: 08:00–20:00
Deadline: сегодня, 21:00
Остаток: 3 часа
```

В таком случае `required_speed=None`, потому что конечный темп вычислить нельзя, но `is_overdue=False`: deadline ещё не прошёл. Статусный модуль сможет трактовать это как критический риск, не называя этап уже просроченным.

## Защита от float residue

```text
remaining_hours = 0.000000000001
```

Такой остаток считается нулём. Результат: `required_speed=0`, `is_overdue=False`, даже если deadline уже прошёл.
