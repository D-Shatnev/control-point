# Presentation: финальный dashboard DTO

Модуль реализован в [`presentation.py`](../../../src/control_point/analytics/presentation.py). Он является чистым адаптером между внутренним [`AnalyticsResult`](../../../src/control_point/analytics/models.py) и JSON-контрактом фронтенда.

[`AnalyticsPresenter.present()`](../../../src/control_point/analytics/presentation.py) не пересчитывает прогресс, риск, статус или allocation. Он только объединяет уже готовые patches, заменяет enum на строки, datetime на ISO-строки и округляет display-числа до двух знаков.

## Использование

```python
from control_point.analytics import AnalyticsPipeline, AnalyticsPresenter

result = AnalyticsPipeline().calculate(analytics_input)
dashboard = AnalyticsPresenter().present(result)
payload = dashboard.to_dict()
```

`payload` состоит только из JSON-совместимых dict, list, string, number, bool и `null`; внутренние `MappingProxyType`, tuple, enum и datetime наружу не попадают.

## Контракт

```json
{
  "project_status": {
    "total_progress_percent": 42.86,
    "global_health": "red",
    "current_stage_ids": [1, 2],
    "last_observed_at": "2026-09-28T10:15:00+03:00",
    "analytics_as_of": "2026-09-28T11:00:00+03:00"
  },
  "stages": [
    {
      "id": 1,
      "name": "Свайное поле",
      "status": "red",
      "status_reason": "speed_exceeded",
      "progress_percent": 42.86,
      "metrics": {
        "planned_hours": 70,
        "fact_hours": 30,
        "remaining_hours": 40,
        "available_working_hours": 5,
        "planned_speed": 5,
        "required_speed": 8
      },
      "equipment_breakdown": [
        {
          "equipment_class": "drilling_pile_rig",
          "name": "Буровая/сваебойная установка",
          "planned_hours": 50,
          "fact_hours": 20,
          "remaining_hours": 30,
          "progress_percent": 40
        },
        {
          "equipment_class": "dump_truck",
          "name": "Самосвал",
          "planned_hours": 20,
          "fact_hours": 10,
          "remaining_hours": 10,
          "progress_percent": 50
        }
      ],
      "insight": "Критический срыв темпа (+60% к плану). Основное отставание формирует буровая/сваебойная установка: 30 из 40 маш-ч остатка.",
      "alerts": []
    }
  ],
  "project_alerts": [
    {
      "type": "blind_spot",
      "starts_at": "2026-09-28T14:00:00+03:00",
      "ends_at": "2026-09-28T17:00:00+03:00",
      "message": "Нет визуальных данных с 14:00 до 17:00. Расчёт на интервале ненадёжен."
    }
  ],
  "unplanned_resources_log": [
    {
      "time": "2026-09-28T10:00:00+03:00",
      "equipment_class": "concrete_pump_truck",
      "name": "Автобетононасос",
      "machine_hours": 1,
      "reason": "no_active_demand",
      "message": "Нецелевая техника на объекте. Риск простоя."
    }
  ]
}
```

## Project status

- `total_progress_percent` — взвешенный прогресс всех этапов с ресурсным планом;
- `global_health` — худший отслеживаемый статус проекта;
- `last_observed_at` — точное время последней фотографии камеры;
- `analytics_as_of` — граница, до которой учтены подтверждённые часовые buckets;
- `current_stage_ids` — все этапы, активные на `analytics_as_of`. Массив нужен для параллельных работ.

## Stage metrics и equipment breakdown

`metrics` содержит агрегированные показатели этапа. `equipment_breakdown` содержит доказательную детализацию по каждому классу техники:

```text
planned_hours   — baseline-план класса
fact_hours      — распределённый подтверждённый факт
remaining_hours — max(план − факт, 0)
progress_percent — факт / план × 100, не больше 100
```

Это позволяет фронтенду визуально подтвердить bottleneck из `insight`: например, показать, что буровой/сваебойной установке действительно не хватает 30 машино-часов.

`equipment_class` — стабильный машинный ключ, а `name` — русское отображаемое имя из [`equipment.py`](../../../src/control_point/equipment.py). Порядок элементов соответствует порядку resource requirements в baseline-этапе.

## Alerts

Слепые зоны выводятся в `project_alerts`, а не дублируются в каждом этапе: текущая модель качества данных знает интервал отсутствия наблюдения, но не связывает его с конкретной камерой или этапом. При полном отсутствии фактов добавляется один alert `data_unavailable` с сообщением «Нет визуальных данных за весь период мониторинга. Аналитика недоступна.», а проект и ресурсные этапы получают `untracked/data_unavailable`. У `stages[].alerts` сохраняется пустой массив для будущих stage-specific предупреждений.

## Нецелевая техника

`unplanned_resources_log` строится из `UnplannedResource`. Он содержит технику, которая не была начислена ни одному активному этапу: либо класс не требовался, либо все плановые потребности уже были закрыты. Поле `reason = off_shift_activity` отдельно обозначает технику вне смены: она никогда не начисляется в этапный факт.

## Неприменимые значения

Если метрика не применима, например `progress_percent` у `untracked` этапа или `required_speed` у просроченного этапа, адаптер возвращает `null`. Округление до двух знаков применяется только здесь; расчётные patches сохраняют полную точность.
