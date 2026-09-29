# Модуль аналитики проекта

Модуль собирает в памяти почасовой timeline фактов техники и последовательно рассчитывает календарную доступность, активные этапы, распределение ресурса, прогресс, риски и качество визуальных данных.

## Публичная точка входа

```python
from control_point.analytics import AnalyticsPipeline

result = AnalyticsPipeline().calculate(analytics_input)
```

[`AnalyticsPipeline.calculate()`](../../src/control_point/analytics/pipeline.py) возвращает [`AnalyticsResult`](../../src/control_point/analytics/models.py). Его поля — внутренние immutable patches, которые позже presentation-слой преобразует в JSON для фронтенда.

Для частичного расчёта можно сначала получить базовый timeline:

```python
timeline = AnalyticsPipeline().build_timeline(analytics_input)
```

Затем вызвать нужный расчёт отдельно, например [`ResourceAllocation.calculate()`](../../src/control_point/analytics/allocation.py).

## Порядок вычислений

```text
AnalyticsInput
  ↓
AnalyticsTimeline
  ├─ WorkingCalendarPatch ─┬─ AllocationPatch ─ ProgressPatch ─ RiskPatch
  │                        │                                  │
  ├─ ActiveStagesPatch ────┘                                  ├─ StatusPatch
  │                                                           │
  └─ DataQualityPatch ────────────────────────────────────────┘
  ↓
AllocationPatch
  ↓
ProgressPatch
  ↓
RiskPatch
  ↓
StatusPatch
  ↓
InsightPatch
  ↓
AnalyticsResult
```

| Модуль | Результат | Назначение |
| --- | --- | --- |
| [Pipeline](analytics/analytics_pipeline.md) | `AnalyticsTimeline`, `AnalyticsResult` | Строит часовой timeline и оркестрирует полный расчёт. |
| [Модели](analytics/analytics_models.md) | DTO | Описывают вход, timeline, patches и результат. |
| [Календарь](analytics/analytics_calendar.md) | `WorkingCalendarPatch` | Рабочие часы и доступное до дедлайна время. |
| [Активность этапов](analytics/analytics_stage_activity.md) | `ActiveStagesPatch` | Активные этапы для каждого часа. |
| [Распределение](analytics/analytics_allocation.md) | `AllocationPatch` | Начисляет подтверждённые машино-часы этапам. |
| [Прогресс](analytics/analytics_progress.md) | `ProgressPatch` | Сводит план и накопленный факт. |
| [Риски](analytics/analytics_risk.md) | `RiskPatch` | Считает необходимый темп и просрочку. |
| [Качество данных](analytics/analytics_data_quality.md) | `DataQualityPatch` | Обнаруживает объединённые слепые зоны камеры. |
| [Статусы](analytics/analytics_status.md) | `StatusPatch` | Причины статусов этапов, общий процент и здоровье проекта. |
| [Insights](analytics/analytics_insights.md) | `InsightPatch` | Короткие диагностические объяснения статусов и bottleneck-техники. |
| [Presentation](analytics/analytics_presentation.md) | `AnalyticsDashboard` | Финальный JSON-совместимый DTO для фронтенда. |

## Единицы измерения

Один обнаруженный экземпляр техники в полном часовом окне даёт один подтверждённый машино-час:

```text
1 экскаватор в 10:00–11:00 → 1 подтверждённый машино-час экскаватора
2 экскаватора в 10:00–11:00 → 2 подтверждённых машино-часа экскаватора
```

Коэффициент KTI не используется: план и подтверждённый факт измеряются в одной единице.

Последняя фотография и расчётная граница различаются: `last_observed_at` хранит точное время камеры, а `analytics_as_of` — конец последнего подтверждённого часового bucket. Поэтому этот bucket не может одновременно стать выполненной работой и будущей календарной ёмкостью.
