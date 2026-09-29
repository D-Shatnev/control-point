"""Detection of missing visual observations in the analytics timeline."""

from __future__ import annotations

from datetime import timedelta

from control_point.analytics.models import AnalyticsTimeline, BlindSpot, DataQualityPatch, WorkingCalendarPatch


class DataQualityCalculation:
    """Detect contiguous gaps in visual observations during working time."""

    def calculate(self, timeline: AnalyticsTimeline, calendar: WorkingCalendarPatch) -> DataQualityPatch:
        """Return merged blind-spot intervals for unobserved working-hour windows."""
        if not timeline.hours:
            return DataQualityPatch(blind_spots=(), is_data_unavailable=True)
        blind_spots: list[BlindSpot] = []
        gap_start = None
        gap_end = None

        for hour in timeline.hours:
            is_blind_hour = not hour.has_observation and calendar.is_working_by_hour[hour.starts_at]
            if is_blind_hour:
                if gap_start is None:
                    gap_start = hour.starts_at
                gap_end = hour.starts_at + timedelta(hours=1)
            elif gap_start is not None:
                blind_spots.append(BlindSpot(gap_start, gap_end))
                gap_start = None
                gap_end = None

        if gap_start is not None:
            blind_spots.append(BlindSpot(gap_start, gap_end))
        return DataQualityPatch(blind_spots=tuple(blind_spots))
