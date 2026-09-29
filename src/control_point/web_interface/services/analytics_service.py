"""Сервис аналитики: сборка AnalyticsInput из БД и запуск пайплайна."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, time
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
from control_point.equipment import EquipmentClass
from control_point.storage import ControlPointStorage
from control_point.storage.models import FactDetection, Project
from control_point.web_interface.services.stage_service import StageService


@lru_cache(maxsize=1)
def _storage() -> ControlPointStorage:
    """Единственный экземпляр ControlPointStorage на процесс."""
    return ControlPointStorage()


# Расписание для проектов с круглосуточной сменой.
# WorkingSchedule не принимает None, поэтому используем «весь день».
_ROUND_THE_CLOCK = WorkingSchedule(
    workday_start=time(0, 0),
    workday_end=time(23, 59, 59),
)


def _to_utc(day, tz: ZoneInfo, at: time) -> datetime:
    """Дата + время в зоне проекта → aware datetime в UTC."""
    return datetime.combine(day, at, tzinfo=tz).astimezone(UTC)


class AnalyticsService:
    """Собирает AnalyticsInput и вызывает AnalyticsPipeline."""

    # ---------- публичное ----------

    @staticmethod
    def build_input(project_id: int) -> AnalyticsInput:
        """Собрать снимок БД в контракт AnalyticsInput.

        Raises:
            KeyError: если проект не существует.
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
        """Собрать AnalyticsInput и выполнить полный расчёт."""
        analytics_input = AnalyticsService.build_input(project_id)
        return AnalyticsPipeline().calculate(analytics_input)

    # ---------- приватное ----------

    @staticmethod
    def _build_schedule(project: Project) -> WorkingSchedule:
        """Преобразовать WorkingHours проекта в WorkingSchedule.

        Круглосуточная смена (оба None) превращается в 00:00–23:59:59.
        """
        wh = project.working_hours
        if wh.start is None or wh.end is None:
            return _ROUND_THE_CLOCK
        return WorkingSchedule(workday_start=wh.start, workday_end=wh.end)

    @staticmethod
    def _build_baseline_stages(project_id: int, tz: ZoneInfo) -> list[BaselineStage]:
        """Собрать baseline_stages из project_stages + stage_equipment_hours."""
        stages = StageService.list_stages(project_id)
        result: list[BaselineStage] = []
        for stage in stages:
            equipment = StageService.list_equipment(stage.id)
            requirements: list[ResourceRequirement] = []
            for eq in equipment:
                try:
                    equipment_class = EquipmentClass(eq.equipment_name)
                except ValueError:
                    # В БД лежит не-класс — пропускаем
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
                    deadline_at=_to_utc(stage.planned_end_date, tz, time(23, 59, 59)),
                    resource_requirements=tuple(requirements),
                )
            )
        return result

    @staticmethod
    def _build_equipment_facts(project_id: int) -> list[EquipmentFact]:
        """Собрать equipment_facts: по каждому факту — счётчики по EquipmentClass."""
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