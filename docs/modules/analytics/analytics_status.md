# Статусы этапов и здоровье проекта

Модуль реализован в [`status.py`](../../../src/control_point/analytics/status.py). Он преобразует прогресс, риск и активные этапы в готовые для dashboard статусы.

[`StatusCalculation.calculate()`](../../../src/control_point/analytics/status.py) возвращает [`StatusPatch`](../../../src/control_point/analytics/models.py).

## Статус этапа и причина

Для каждого этапа возвращается [`StageStatusInfo`](../../../src/control_point/analytics/models.py) с двумя независимыми полями:

```python
StageStatusInfo(
    status=StageStatus.RED,
    reason=StageStatusReason.OVERDUE,
)
```

`status` подходит для цветовой индикации, а `reason` позволяет фронтенду и AI-инсайтам объяснить результат без повторного анализа чисел.

| Условие в порядке приоритета | status | reason |
| --- | --- | --- |
| Нет ресурсного плана | `untracked` | `untracked` |
| Остаток работ равен нулю | `completed` | `completed` |
| Deadline уже прошёл, работа осталась | `red` | `overdue` |
| Рабочих часов до deadline больше нет | `red` | `deadline_unreachable` |
| `Nreq / Nplan > 1.2` | `red` | `speed_exceeded` |
| `1.0 < Nreq / Nplan <= 1.2` | `warning` | `speed_warning` |
| `Nreq / Nplan <= 1.0` | `green` | `on_track` |

## Пример расчёта темпа

```text
План этапа: 100 машино-часов
Рабочее время всего: 20 часов
Nplan = 100 / 20 = 5

Остаток: 31 машино-час
До deadline: 5 рабочих часов
Nreq = 31 / 5 = 6.2

Nreq / Nplan = 1.24 > 1.2
→ status=red, reason=speed_exceeded
```

`Nplan` в status поступает как `planned_speed` из risk-модуля и не пересчитывается повторно.

## Два разных красных состояния

```text
Deadline прошёл, остаток есть
→ overdue
```

и

```text
Deadline ещё впереди, но рабочих часов до него уже нет
→ deadline_unreachable
```

Оба состояния красные, но требуют разных сообщений и действий: первое фиксирует фактическую просрочку, второе предупреждает о неизбежной просрочке.

## Статус проекта

`global_health` выбирается по худшему отслеживаемому этапу:

```text
red > warning > green
```

- `completed` считается как `green`;
- `untracked` не влияет на здоровье проекта;
- если все этапы `untracked`, проект тоже получает `untracked`.

Пример:

```text
Этап A → completed
Этап B → green
Этап C → warning
Этап D → untracked

global_health → warning
```

## Общий прогресс и текущие этапы

`project_progress_percent` — взвешенный процент:

```text
Σ min(факт этапа, план этапа) / Σ план этапа × 100
```

В расчёт входят только этапы с ресурсным планом. Например, два этапа по 2 машино-часа с фактом по 1 часу дают `2 / 4 × 100 = 50%`.

`current_stage_ids` содержит все этапы, активные на расчётной границе `analytics_as_of`. Это tuple, поскольку работы могут идти параллельно:

```python
current_stage_ids = (1, 2)
```

Точка определения — `analytics_as_of`, то есть конец последнего уже учтённого bucket, а не точное время фотографии. Точное время камеры остаётся в `last_observed_at`.

Blind spots не изменяют status или global_health. Они остаются независимыми предупреждениями из [`analytics_data_quality.md`](analytics_data_quality.md), чтобы не путать проблемы данных с отставанием стройки. Исключение — полностью пустой timeline: он переводит ресурсные этапы и проект в `untracked/data_unavailable`, так как для расчёта нет ни одного наблюдения.
