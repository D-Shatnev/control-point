"""Stage and project health status calculation."""

from __future__ import annotations

from control_point.analytics.calendar import WorkingCalendarCalculation
from control_point.analytics.models import (
    ActiveStagesPatch,
    AnalyticsTimeline,
    ProgressPatch,
    RiskPatch,
    StageStatus,
    StageStatusInfo,
    StageStatusReason,
    StatusPatch,
)


class StatusCalculation:
    """Classify stages from plan, fact, calendar capacity, and required speed."""

    def calculate(
        self,
        timeline: AnalyticsTimeline,
        progress: ProgressPatch,
        risk: RiskPatch,
        active_stages: ActiveStagesPatch,
    ) -> StatusPatch:
        """Return statuses for stages and worst health among tracked project stages."""
        statuses = {
            stage.id: self._stage_status(
                timeline,
                stage,
                progress.by_stage[stage.id],
                risk.by_stage[stage.id],
            )
            for stage in timeline.baseline_stages
        }
        return StatusPatch(
            by_stage=statuses,
            global_health=self._global_health(status.status for status in statuses.values()),
            project_progress_percent=self._project_progress(progress),
            current_stage_ids=self._current_stage_ids(timeline, active_stages),
        )

    @staticmethod
    def _stage_status(
        timeline: AnalyticsTimeline,
        stage: object,
        progress: object,
        risk: object,
    ) -> StageStatusInfo:
        """Classify one stage using the agreed precedence of edge conditions."""
        if progress.planned_hours == 0:
            return StageStatusInfo(StageStatus.UNTRACKED, StageStatusReason.UNTRACKED)
        if progress.remaining_hours <= 1e-9:
            return StageStatusInfo(StageStatus.COMPLETED, StageStatusReason.COMPLETED)

        total_working_hours = WorkingCalendarCalculation.available_hours_between(
            timeline,
            stage.starts_at,
            stage.deadline_at,
        )
        if risk.is_overdue:
            return StageStatusInfo(StageStatus.RED, StageStatusReason.OVERDUE)
        if risk.available_working_hours <= 1e-9 or total_working_hours <= 1e-9:
            return StageStatusInfo(StageStatus.RED, StageStatusReason.DEADLINE_UNREACHABLE)

        planned_speed = progress.planned_hours / total_working_hours
        speed_ratio = risk.required_speed / planned_speed
        if speed_ratio > 1.2:
            return StageStatusInfo(StageStatus.RED, StageStatusReason.SPEED_EXCEEDED)
        if speed_ratio > 1.0:
            return StageStatusInfo(StageStatus.WARNING, StageStatusReason.SPEED_WARNING)
        return StageStatusInfo(StageStatus.GREEN, StageStatusReason.ON_TRACK)

    @staticmethod
    def _project_progress(progress: ProgressPatch) -> float | None:
        """Calculate weighted progress across stages with a resource plan."""
        tracked_stages = [stage for stage in progress.by_stage.values() if stage.planned_hours > 0]
        if not tracked_stages:
            return None
        planned_hours = sum(stage.planned_hours for stage in tracked_stages)
        fact_hours = sum(min(stage.fact_hours, stage.planned_hours) for stage in tracked_stages)
        return fact_hours / planned_hours * 100

    @staticmethod
    def _current_stage_ids(timeline: AnalyticsTimeline, active_stages: ActiveStagesPatch) -> tuple[int | str, ...]:
        """Return all stages active in the hour containing the last fact."""
        if timeline.ends_at is None:
            return ()
        last_window_start = timeline.ends_at.replace(minute=0, second=0, microsecond=0)
        return active_stages.active_stage_ids_by_hour[last_window_start]

    @staticmethod
    def _global_health(statuses: object) -> StageStatus:
        """Return worst tracked health, treating completed as green and ignoring untracked."""
        tracked_statuses = [status for status in statuses if status is not StageStatus.UNTRACKED]
        if not tracked_statuses:
            return StageStatus.UNTRACKED
        if StageStatus.RED in tracked_statuses:
            return StageStatus.RED
        if StageStatus.WARNING in tracked_statuses:
            return StageStatus.WARNING
        return StageStatus.GREEN
