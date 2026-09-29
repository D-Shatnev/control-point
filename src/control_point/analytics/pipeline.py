"""Extensible preparation pipeline for project analytics."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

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

        Every aware timestamp is normalized to the project's IANA timezone.
        Empty windows between the first and last observation are retained.
        """
        timezone_name = analytics_input.project_timezone
        timezone = ZoneInfo(timezone_name)
        facts = tuple(
            replace(fact, observed_at=fact.observed_at.astimezone(timezone))
            for fact in analytics_input.equipment_facts
        )
        baseline_stages = tuple(
            replace(
                stage,
                starts_at=stage.starts_at.astimezone(ZoneInfo.no_cache(timezone_name)),
                deadline_at=stage.deadline_at.astimezone(ZoneInfo.no_cache(timezone_name)),
            )
            for stage in analytics_input.baseline_stages
        )
        if not facts:
            return AnalyticsTimeline(
                project_id=analytics_input.project_id,
                project_timezone=analytics_input.project_timezone,
                working_schedule=analytics_input.working_schedule,
                baseline_stages=baseline_stages,
                starts_at=None,
                last_observed_at=None,
                analytics_as_of=None,
                hours=(),
            )

        hourly_counts = self._max_counts_by_hour(facts)
        first_observed_at = min(fact.observed_at for fact in facts)
        last_observed_at = max(fact.observed_at for fact in facts)
        first_window_start = min(hourly_counts)
        last_window_start = max(hourly_counts)

        return AnalyticsTimeline(
            project_id=analytics_input.project_id,
            project_timezone=analytics_input.project_timezone,
            working_schedule=analytics_input.working_schedule,
            baseline_stages=baseline_stages,
            starts_at=first_observed_at,
            last_observed_at=last_observed_at,
            analytics_as_of=(last_window_start + timedelta(hours=1)).astimezone(ZoneInfo.no_cache(timezone_name)),
            hours=tuple(
                TimelineHour(
                    window_start.astimezone(ZoneInfo.no_cache(timezone_name)),
                    (window_start + timedelta(hours=1)).astimezone(ZoneInfo.no_cache(timezone_name)),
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
        calendar = WorkingCalendarCalculation().calculate(timeline)
        allocation = ResourceAllocation().calculate(timeline, active_stages, calendar)
        progress = ProgressCalculation().calculate(timeline, allocation)
        risk = RiskCalculation().calculate(timeline, progress, calendar)
        data_quality = DataQualityCalculation().calculate(timeline, calendar)
        status = StatusCalculation().calculate(timeline, progress, risk, data_quality)
        return AnalyticsResult(
            timeline=timeline,
            calendar=calendar,
            active_stages=active_stages,
            allocation=allocation,
            progress=progress,
            risk=risk,
            data_quality=data_quality,
            status=status,
            insights=InsightCalculation().calculate(timeline, progress, risk, status),
        )

    @staticmethod
    def _max_counts_by_hour(
        analytics_input_facts: tuple[EquipmentFact, ...],
    ) -> dict[datetime, dict[EquipmentClass, int]]:
        """Reduce project-local calendar hours to maximum observed class counts."""
        hourly_counts: defaultdict[datetime, dict[EquipmentClass, int]] = defaultdict(dict)
        for fact in analytics_input_facts:
            window_start = fact.observed_at.replace(minute=0, second=0, microsecond=0).astimezone(UTC)
            counts = hourly_counts[window_start]
            for equipment_class, count in fact.equipment_counts.items():
                counts[equipment_class] = max(counts.get(equipment_class, 0), count)
        return dict(hourly_counts)

    @staticmethod
    def _hourly_windows(
        timeline_start: datetime,
        timeline_end: datetime,
    ) -> Iterator[datetime]:
        """Yield internal UTC keys for consecutive project-local hour buckets."""
        current = timeline_start
        while current <= timeline_end:
            yield current
            current += timedelta(hours=1)
