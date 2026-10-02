"""Analytics service: building AnalyticsInput from the database and running the pipeline."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from control_point.analytics import (
    AnalyticsInput,
    AnalyticsPipeline,
    AnalyticsResult,
    BaselineStage,
    EquipmentFact,
    ResourceRequirement,
    WorkingSchedule,
)
from control_point.application.stages import StageService
from control_point.equipment import EquipmentClass
from control_point.storage import ControlPointStorage
from control_point.storage.models import FactDetection, Project


@lru_cache(maxsize=1)
def _storage() -> ControlPointStorage:
    """Single instance of ControlPointStorage per process."""
    return ControlPointStorage()


# Schedule for projects with a round-the-clock shift.
# Midnight to midnight represents the full calendar day, without a missing second.
_ROUND_THE_CLOCK = WorkingSchedule(
    workday_start=time(0, 0),
    workday_end=time(0, 0),
)


def _to_utc(day, tz: ZoneInfo, at: time) -> datetime:
    """Project timezone date and time to aware datetime in UTC."""
    return datetime.combine(day, at, tzinfo=tz).astimezone(UTC)


class AnalyticsService:
    """Builds AnalyticsInput and executes AnalyticsPipeline."""

    # ---------- Public ----------

    @staticmethod
    def build_input(project_id: int) -> AnalyticsInput:
        """Build a database snapshot into the AnalyticsInput contract.

        Raises:
            KeyError: if the project does not exist.
        """
        project = _storage().get_project(project_id)
        tz = ZoneInfo(project.timezone)
        schedule = AnalyticsService._build_schedule(project)
        baseline_stages = AnalyticsService._build_baseline_stages(project_id, tz)
        equipment_facts = AnalyticsService._build_equipment_facts(project_id)

        return AnalyticsInput(
            project_id=project_id,
            project_timezone=project.timezone,
            working_schedule=schedule,
            baseline_stages=tuple(baseline_stages),
            equipment_facts=tuple(equipment_facts),
        )

    @staticmethod
    def analyze(project_id: int) -> AnalyticsResult:
        """Build AnalyticsInput and perform the full calculation."""
        analytics_input = AnalyticsService.build_input(project_id)
        return AnalyticsPipeline().calculate(analytics_input)

    # ---------- Private ----------

    @staticmethod
    def _build_schedule(project: Project) -> WorkingSchedule:
        """Convert project WorkingHours to WorkingSchedule.

        Round-the-clock shifts (both None) become midnight to next midnight.
        """
        wh = project.working_hours
        if wh.start is None or wh.end is None:
            return _ROUND_THE_CLOCK
        return WorkingSchedule(workday_start=wh.start, workday_end=wh.end)

    @staticmethod
    def _build_baseline_stages(project_id: int, tz: ZoneInfo) -> list[BaselineStage]:
        """Build baseline_stages from project_stages and stage_equipment_hours."""
        stages = StageService.list_stages(project_id)
        result: list[BaselineStage] = []
        for stage in stages:
            equipment = StageService.list_equipment(stage.id)
            requirements: list[ResourceRequirement] = []
            for eq in equipment:
                try:
                    equipment_class = EquipmentClass(eq.equipment_name)
                except ValueError:
                    # DB contains a non-class value — skip it
                    continue
                requirements.append(
                    ResourceRequirement(
                        equipment_class=equipment_class,
                        planned_hours=eq.machine_hours,
                    )
                )
            result.append(
                BaselineStage(
                    id=stage.id,
                    name=stage.name,
                    starts_at=_to_utc(stage.planned_start_date, tz, time(0, 0)),
                    deadline_at=_to_utc(stage.planned_end_date + timedelta(days=1), tz, time(0)),
                    resource_requirements=tuple(requirements),
                )
            )
        return result

    @staticmethod
    def _build_equipment_facts(project_id: int) -> list[EquipmentFact]:
        """Build equipment_facts: counts by EquipmentClass for each fact."""
        storage = _storage()
        facts = storage.list_facts(project_id)
        result: list[EquipmentFact] = []
        for fact in facts:
            detections: list[FactDetection] = storage.list_fact_detections(fact.id)
            counts: Counter[EquipmentClass] = Counter()
            for det in detections:
                try:
                    counts[EquipmentClass(det.equipment_name)] += 1
                except ValueError:
                    continue
            result.append(
                EquipmentFact(
                    observed_at=fact.captured_at,
                    equipment_counts=dict(counts),
                )
            )
        return result
