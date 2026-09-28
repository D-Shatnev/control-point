"""Working-calendar calculations for project analytics."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from control_point.analytics.models import AnalyticsTimeline, WorkingCalendarPatch


class WorkingCalendarCalculation:
    """Derive working timeline hours and deadline capacity from project schedule."""

    def calculate(self, timeline: AnalyticsTimeline) -> WorkingCalendarPatch:
        """Return calendar facts measured from the exact last observed timestamp."""
        as_of = timeline.ends_at
        return WorkingCalendarPatch(
            as_of=as_of,
            is_working_by_hour={
                hour.starts_at: self._intersects_working_time(
                    hour.starts_at,
                    hour.starts_at + timedelta(hours=1),
                    timeline,
                )
                for hour in timeline.hours
            },
            available_hours_to_deadline_by_stage={
                stage.id: self._available_hours(as_of, stage.starts_at, stage.deadline_at, timeline)
                for stage in timeline.baseline_stages
            },
        )

    @classmethod
    def _available_hours(
        cls,
        as_of: datetime | None,
        stage_starts_at: datetime,
        deadline_at: datetime,
        timeline: AnalyticsTimeline,
    ) -> float:
        """Calculate working-time intersection from last fact or stage start to deadline."""
        if as_of is None:
            return 0.0

        interval_start = max(as_of, stage_starts_at)
        if interval_start >= deadline_at:
            return 0.0

        available_hours = 0.0
        current_date = interval_start.date()
        while current_date <= deadline_at.date():
            if timeline.working_schedule.is_working_day(current_date):
                shift_start, shift_end = cls._shift_bounds(
                    current_date,
                    timeline.working_schedule.workday_start,
                    timeline,
                )
                overlap_start = max(interval_start, shift_start)
                overlap_end = min(deadline_at, shift_end)
                if overlap_start < overlap_end:
                    available_hours += (overlap_end - overlap_start).total_seconds() / 3600
            current_date += timedelta(days=1)
        return available_hours

    @classmethod
    def _intersects_working_time(
        cls,
        interval_start: datetime,
        interval_end: datetime,
        timeline: AnalyticsTimeline,
    ) -> bool:
        """Return whether an hourly window overlaps a scheduled work interval."""
        if not timeline.working_schedule.is_working_day(interval_start.date()):
            return False
        shift_start, shift_end = cls._shift_bounds(
            interval_start.date(),
            timeline.working_schedule.workday_start,
            timeline,
        )
        return max(interval_start, shift_start) < min(interval_end, shift_end)

    @staticmethod
    def _shift_bounds(day: datetime.date, shift_start: time, timeline: AnalyticsTimeline) -> tuple[datetime, datetime]:
        """Build timezone-aware start and end datetimes for a scheduled working day."""
        timezone = timeline.starts_at.tzinfo if timeline.starts_at is not None else None
        start = datetime.combine(day, shift_start, tzinfo=timezone)
        end = datetime.combine(day, timeline.working_schedule.workday_end, tzinfo=timezone)
        return start, end
