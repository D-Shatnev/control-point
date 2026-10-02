"""Working-calendar calculations for project analytics."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from control_point.analytics.models import AnalyticsTimeline, WorkingCalendarPatch


class WorkingCalendarCalculation:
    """Derive working timeline hours and deadline capacity from project schedule."""

    def calculate(self, timeline: AnalyticsTimeline) -> WorkingCalendarPatch:
        """Return calendar facts measured after the last confirmed hour bucket."""
        as_of = timeline.analytics_as_of
        return WorkingCalendarPatch(
            as_of=as_of,
            is_working_by_hour={
                hour.starts_at: self.available_hours_between(timeline, hour.starts_at, hour.ends_at) > 0
                for hour in timeline.hours
            },
            working_hours_by_hour={
                hour.starts_at: self.available_hours_between(timeline, hour.starts_at, hour.ends_at)
                for hour in timeline.hours
            },
            available_hours_to_deadline_by_stage={
                stage.id: self.available_hours_between(
                    timeline,
                    max(as_of, stage.starts_at) if as_of is not None else stage.starts_at,
                    stage.deadline_at,
                )
                for stage in timeline.baseline_stages
            },
        )

    @classmethod
    def available_hours_between(
        cls,
        timeline: AnalyticsTimeline,
        interval_start: datetime,
        interval_end: datetime,
    ) -> float:
        """Calculate working-time intersection between two exact timestamps."""
        if interval_start >= interval_end:
            return 0.0

        available_hours = 0.0
        current_date = interval_start.date()
        while current_date <= interval_end.date():
            if timeline.working_schedule.is_working_day(current_date):
                shift_start, shift_end = cls._shift_bounds(
                    current_date,
                    timeline.working_schedule.workday_start,
                    timeline,
                )
                overlap_start = max(interval_start, shift_start)
                overlap_end = min(interval_end, shift_end)
                if overlap_start < overlap_end:
                    available_hours += (overlap_end - overlap_start).total_seconds() / 3600
            current_date += timedelta(days=1)
        return available_hours

    @staticmethod
    def _shift_bounds(day: datetime.date, shift_start: time, timeline: AnalyticsTimeline) -> tuple[datetime, datetime]:
        """Build timezone-aware start and end datetimes for a scheduled working day."""
        timezone = ZoneInfo(timeline.project_timezone)
        start = datetime.combine(day, shift_start, tzinfo=timezone)
        if shift_start == time(0) and timeline.working_schedule.workday_end == time(0):
            end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=timezone)
        else:
            end = datetime.combine(day, timeline.working_schedule.workday_end, tzinfo=timezone)
        return start, end
