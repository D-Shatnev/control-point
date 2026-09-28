"""Stage-level deadline risk calculations for project analytics."""

from __future__ import annotations

from math import isclose

from control_point.analytics.models import (
    AnalyticsTimeline,
    ProgressPatch,
    RiskPatch,
    StageProgress,
    StageRisk,
    WorkingCalendarPatch,
)


class RiskCalculation:
    """Calculate required completion speeds and overdue state for baseline stages."""

    def calculate(
        self,
        timeline: AnalyticsTimeline,
        progress: ProgressPatch,
        calendar: WorkingCalendarPatch,
    ) -> RiskPatch:
        """Return risk metrics using progress and calendar capacity measured at last fact."""
        stages_by_id = {stage.id: stage for stage in timeline.baseline_stages}
        return RiskPatch(
            by_stage={
                stage_id: self._stage_risk(
                    stage_progress,
                    calendar.available_hours_to_deadline_by_stage.get(stage_id, 0.0),
                    calendar.as_of is not None and calendar.as_of >= stages_by_id[stage_id].deadline_at,
                )
                for stage_id, stage_progress in progress.by_stage.items()
            }
        )

    @staticmethod
    def _stage_risk(stage_progress: StageProgress, available_hours: float, deadline_has_passed: bool) -> StageRisk:
        """Calculate one stage's speed requirement without false overdue from float residue."""
        if stage_progress.progress_percent is None:
            return StageRisk(None, available_hours, None, False)

        remaining_hours = (
            0.0 if isclose(stage_progress.remaining_hours, 0.0, abs_tol=1e-9) else stage_progress.remaining_hours
        )
        available_hours = 0.0 if isclose(available_hours, 0.0, abs_tol=1e-9) else available_hours
        if remaining_hours == 0.0:
            return StageRisk(0.0, available_hours, 0.0, False)
        if available_hours > 1e-9:
            return StageRisk(remaining_hours, available_hours, remaining_hours / available_hours, False)

        return StageRisk(remaining_hours, available_hours, None, deadline_has_passed)
