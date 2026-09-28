"""Fast, extensible preparation pipeline for project analytics."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime, timedelta

from control_point.analytics.models import (
    AnalyticsInput,
    EquipmentFact,
    HourlyEquipmentSnapshot,
    PreparedAnalytics,
)
from control_point.equipment import EquipmentClass


class AnalyticsPipeline:
    """Prepare raw equipment observations for later analytics calculations."""

    def calculate(self, analytics_input: AnalyticsInput) -> PreparedAnalytics:
        """Group facts into contiguous hourly windows using per-class maxima.

        All observations must be timezone-aware and use a shared UTC offset.
        Empty windows between the first and last observation are retained.
        """
        facts = analytics_input.equipment_facts
        if not facts:
            return PreparedAnalytics(analytics_input.project_id, None, None, ())

        self._validate_timezones(fact.observed_at for fact in facts)
        hourly_counts = self._max_counts_by_hour(facts)
        timeline_start = min(hourly_counts)
        timeline_end = max(hourly_counts)

        return PreparedAnalytics(
            project_id=analytics_input.project_id,
            timeline_start=timeline_start,
            timeline_end=timeline_end,
            hourly_equipment=tuple(
                HourlyEquipmentSnapshot(window_start, hourly_counts.get(window_start, {}))
                for window_start in self._hourly_windows(timeline_start, timeline_end)
            ),
        )

    @staticmethod
    def _max_counts_by_hour(
        analytics_input_facts: tuple[EquipmentFact, ...],
    ) -> dict[datetime, dict[EquipmentClass, int]]:
        """Reduce every hour to maximum observed count for each equipment class."""
        hourly_counts: defaultdict[datetime, dict[EquipmentClass, int]] = defaultdict(dict)
        for fact in analytics_input_facts:
            window_start = fact.observed_at.replace(minute=0, second=0, microsecond=0)
            counts = hourly_counts[window_start]
            for equipment_class, count in fact.equipment_counts.items():
                counts[equipment_class] = max(counts.get(equipment_class, 0), count)
        return dict(hourly_counts)

    @staticmethod
    def _validate_timezones(observed_at_values: Iterator[datetime]) -> None:
        """Reject naive datetimes and observations with different UTC offsets."""
        observed_at = list(observed_at_values)
        offsets = {timestamp.utcoffset() for timestamp in observed_at}
        if any(timestamp.tzinfo is None or timestamp.utcoffset() is None for timestamp in observed_at):
            raise ValueError("equipment facts must use timezone-aware observed_at values")
        if len(offsets) != 1:
            raise ValueError("equipment facts must use one UTC offset")

    @staticmethod
    def _hourly_windows(timeline_start: datetime, timeline_end: datetime) -> Iterator[datetime]:
        """Yield every hourly window, including both timeline boundaries."""
        current = timeline_start
        while current <= timeline_end:
            yield current
            current += timedelta(hours=1)
