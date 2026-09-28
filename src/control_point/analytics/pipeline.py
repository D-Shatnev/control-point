"""Extensible preparation pipeline for project analytics."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime, timedelta

from control_point.analytics.allocation import ResourceAllocation
from control_point.analytics.calendar import WorkingCalendarCalculation
from control_point.analytics.data_quality import DataQualityCalculation
from control_point.analytics.insights import InsightCalculation
from control_point.analytics.models import (
    AnalyticsInput,
    AnalyticsResult,
    AnalyticsTimeline,
    EquipmentFact,
    TimelineHour,
)
from control_point.analytics.progress import ProgressCalculation
from control_point.analytics.risk import RiskCalculation
from control_point.analytics.stage_activity import ActiveStageResolution
from control_point.analytics.status import StatusCalculation
from control_point.equipment import EquipmentClass


class AnalyticsPipeline:
    """Build timelines and orchestrate all currently enabled enrichments."""

    def build_timeline(self, analytics_input: AnalyticsInput) -> AnalyticsTimeline:
        """Build immutable hourly physical observations from raw equipment facts.

        All observations must be timezone-aware and use a shared UTC offset.
        Empty windows between the first and last observation are retained.
        """
        facts = analytics_input.equipment_facts
        if not facts:
            return AnalyticsTimeline(
                project_id=analytics_input.project_id,
                working_schedule=analytics_input.working_schedule,
                baseline_stages=analytics_input.baseline_stages,
                starts_at=None,
                ends_at=None,
                hours=(),
            )

        self._validate_timezones(fact.observed_at for fact in facts)
        hourly_counts = self._max_counts_by_hour(facts)
        first_observed_at = min(fact.observed_at for fact in facts)
        last_observed_at = max(fact.observed_at for fact in facts)
        first_window_start = min(hourly_counts)
        last_window_start = max(hourly_counts)

        return AnalyticsTimeline(
            project_id=analytics_input.project_id,
            working_schedule=analytics_input.working_schedule,
            baseline_stages=analytics_input.baseline_stages,
            starts_at=first_observed_at,
            ends_at=last_observed_at,
            hours=tuple(
                TimelineHour(
                    window_start,
                    hourly_counts.get(window_start, {}),
                    window_start in hourly_counts,
                )
                for window_start in self._hourly_windows(first_window_start, last_window_start)
            ),
        )

    def calculate(self, analytics_input: AnalyticsInput) -> AnalyticsResult:
        """Build a timeline and apply every enrichment currently registered."""
        timeline = self.build_timeline(analytics_input)
        active_stages = ActiveStageResolution().calculate(timeline)
        allocation = ResourceAllocation().calculate(timeline, active_stages)
        calendar = WorkingCalendarCalculation().calculate(timeline)
        progress = ProgressCalculation().calculate(timeline, allocation)
        risk = RiskCalculation().calculate(timeline, progress, calendar)
        status = StatusCalculation().calculate(timeline, progress, risk, active_stages)
        return AnalyticsResult(
            timeline=timeline,
            calendar=calendar,
            active_stages=active_stages,
            allocation=allocation,
            progress=progress,
            risk=risk,
            data_quality=DataQualityCalculation().calculate(timeline, calendar),
            status=status,
            insights=InsightCalculation().calculate(timeline, progress, risk, status),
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
