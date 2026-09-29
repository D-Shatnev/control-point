"""Plan-versus-fact progress calculations for construction stages."""

from __future__ import annotations

from control_point.analytics.models import AllocationPatch, AnalyticsTimeline, ProgressPatch, StageProgress


class ProgressCalculation:
    """Summarize planned and allocated machine hours for every baseline stage."""

    def calculate(self, timeline: AnalyticsTimeline, allocation: AllocationPatch) -> ProgressPatch:
        """Return immutable plan, fact, remaining-work, and progress metrics by stage."""
        return ProgressPatch(
            by_stage={
                stage.id: self._stage_progress(stage, allocation.allocated_machine_hours_by_stage.get(stage.id, {}))
                for stage in timeline.baseline_stages
            }
        )

    @staticmethod
    def _stage_progress(stage: object, allocated_hours: dict) -> StageProgress:
        """Calculate totals and per-class metrics for a baseline stage."""
        by_equipment_class = {
            requirement.equipment_class: (
                requirement.planned_hours,
                allocated_hours.get(requirement.equipment_class, 0.0),
            )
            for requirement in stage.resource_requirements
        }
        planned_hours = sum(planned for planned, _ in by_equipment_class.values())
        fact_hours = sum(fact for _, fact in by_equipment_class.values())
        remaining_hours = sum(max(planned - fact, 0.0) for planned, fact in by_equipment_class.values())
        progress_percent = None if planned_hours == 0 else min(fact_hours / planned_hours * 100, 100.0)
        return StageProgress(
            planned_hours=planned_hours,
            fact_hours=fact_hours,
            remaining_hours=remaining_hours,
            progress_percent=progress_percent,
            by_equipment_class=by_equipment_class,
        )
