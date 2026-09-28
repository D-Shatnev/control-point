# Активность этапов в timeline

Модуль реализован в [`stage_activity.py`](../../../src/control_point/analytics/stage_activity.py).

[`ActiveStageResolution.calculate()`](../../../src/control_point/analytics/stage_activity.py) возвращает [`ActiveStagesPatch`](../../../src/control_point/analytics/models.py): `час → tuple ID активных этапов`.

Используется дискретное правило полуоткрытых интервалов:

```text
этап: [starts_at, deadline_at)
час:  [H, H+1)
```

Этап активен в часе, если интервалы имеют ненулевое пересечение.

```text
Этап A: 10:00–10:15
Этап B: 10:15–12:00

10:00–11:00 → A и B активны
11:00–12:00 → активен только B
```

Внутри одного часа ресурс распределяется по правилам allocation; границы этапов не дробят час на минуты.

## Точный deadline на границе часа

```text
Этап: 10:00–11:00

10:00–11:00 → активен
11:00–12:00 → не активен
```

Поскольку deadline не входит в интервал этапа, в окне, которое начинается ровно в deadline, этап исключается.
