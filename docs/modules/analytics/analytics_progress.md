# План и накопленный факт

Модуль реализован в [`progress.py`](../../../src/control_point/analytics/progress.py).

[`ProgressCalculation.calculate()`](../../../src/control_point/analytics/progress.py) формирует [`ProgressPatch`](../../../src/control_point/analytics/models.py) с [`StageProgress`](../../../src/control_point/analytics/models.py) для каждого этапа.

Пример:

```text
План: экскаватор 100 ч, самосвал 40 ч
Факт: экскаватор 60 ч, самосвал 10 ч

План этапа:   140 ч
Факт этапа:    70 ч
Остаток:       70 ч
Прогресс:      50%
```

Формулы:

```text
remaining_hours = Σ max(plan_class − fact_class, 0)
progress_percent = min(fact_total / plan_total × 100, 100)
```

Факт выше плана сохраняется, но процент не бывает больше 100. Если у этапа нет resource requirements, `progress_percent` равен `None`: ресурсный прогресс неприменим.

В прогресс входит только факт из [`AllocationPatch`](../../../src/control_point/analytics/models.py). Нецелевая техника не начисляется ни одному этапу и не увеличивает его готовность.

В обычном flow cap by demand не позволяет начислить этапу больше плана по конкретному классу; ограничение процента до 100 дополнительно защищает presentation-слой от некорректных внешних данных.
