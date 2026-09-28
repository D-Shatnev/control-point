"""Deterministic foreman-style diagnostic insights for analytics stages."""

from __future__ import annotations

import json
from importlib.resources import files
from math import isclose
from typing import Any

from control_point.analytics.calendar import WorkingCalendarCalculation
from control_point.analytics.models import (
    AnalyticsTimeline,
    BaselineStage,
    InsightPatch,
    ProgressPatch,
    RiskPatch,
    StageProgress,
    StageRisk,
    StageStatusInfo,
    StatusPatch,
)
from control_point.equipment import EquipmentClass, equipment_class_display_name


class InsightCalculation:
    """Generate concise diagnostics from the existing analytics context."""

    def __init__(self, templates: dict[str, str] | None = None) -> None:
        """Initialize deterministic Russian templates or accept test/localization overrides."""
        self._templates = self._load_templates() if templates is None else templates

    def calculate(
        self,
        timeline: AnalyticsTimeline,
        progress: ProgressPatch,
        risk: RiskPatch,
        status: StatusPatch,
    ) -> InsightPatch:
        """Return one diagnostic text per baseline stage."""
        stages_by_id = {stage.id: stage for stage in timeline.baseline_stages}
        return InsightPatch(
            by_stage={
                stage_id: self._stage_insight(
                    timeline,
                    stages_by_id[stage_id],
                    progress.by_stage[stage_id],
                    risk.by_stage[stage_id],
                    status.by_stage[stage_id],
                )
                for stage_id in status.by_stage
            }
        )

    def _stage_insight(
        self,
        timeline: AnalyticsTimeline,
        stage: BaselineStage,
        progress: StageProgress,
        risk: StageRisk,
        status: StageStatusInfo,
    ) -> str:
        """Generate the agreed diagnosis for one status reason."""
        reason = status.reason
        if reason.value in {"untracked", "completed", "on_track", "deadline_unreachable"}:
            return self._templates[reason.value]
        bottleneck_classes, bottleneck_hours = self._bottlenecks(progress)
        bottlenecks = self._format_bottlenecks(bottleneck_classes)
        template_suffix = "single" if len(bottleneck_classes) == 1 else "multiple"
        if reason.value == "overdue":
            deadline = stage.deadline_at.strftime("%d.%m.%Y %H:%M")
            return self._templates[f"{reason.value}_{template_suffix}"].format(
                deadline=deadline,
                remaining_hours=self._number(risk.remaining_work_hours),
                bottlenecks=bottlenecks,
                bottleneck_hours=self._number(bottleneck_hours),
            )

        delta_percent = self._speed_delta_percent(timeline, stage, progress, risk)
        template_key = f"{reason.value}_{template_suffix}"
        return self._templates[template_key].format(
            delta_percent=self._number(delta_percent),
            bottlenecks=bottlenecks,
            bottleneck_hours=self._number(bottleneck_hours),
            remaining_hours=self._number(risk.remaining_work_hours),
        )

    @staticmethod
    def _load_templates() -> dict[str, str]:
        """Load the Russian template catalog bundled with the analytics package."""
        contents = files("control_point.analytics").joinpath("locales/ru.json").read_text(encoding="utf-8")
        templates: Any = json.loads(contents)
        if not isinstance(templates, dict) or not all(isinstance(value, str) for value in templates.values()):
            raise ValueError("analytics insight templates must be a string mapping")
        return templates

    @staticmethod
    def _bottlenecks(progress: StageProgress) -> tuple[tuple[EquipmentClass, ...], float]:
        """Return every class tied for the greatest unclosed machine-hour demand."""
        remaining_by_class = {
            equipment_class: max(planned_hours - fact_hours, 0.0)
            for equipment_class, (planned_hours, fact_hours) in progress.by_equipment_class.items()
        }
        maximum = max(remaining_by_class.values())
        bottlenecks = tuple(
            equipment_class
            for equipment_class, remaining_hours in remaining_by_class.items()
            if isclose(remaining_hours, maximum, rel_tol=1e-9, abs_tol=1e-12)
        )
        return bottlenecks, maximum

    @staticmethod
    def _format_bottlenecks(equipment_classes: tuple[EquipmentClass, ...]) -> str:
        """Join Russian equipment names into a short diagnostic phrase."""
        names = [equipment_class_display_name(equipment_class).lower() for equipment_class in equipment_classes]
        if len(names) == 1:
            return names[0]
        if len(names) == 2:
            return " и ".join(names)
        return f"{', '.join(names[:-1])} и {names[-1]}"

    @staticmethod
    def _speed_delta_percent(
        timeline: AnalyticsTimeline,
        stage: BaselineStage,
        progress: StageProgress,
        risk: StageRisk,
    ) -> float:
        """Return required-speed excess over the baseline speed in percent."""
        total_working_hours = WorkingCalendarCalculation.available_hours_between(
            timeline,
            stage.starts_at,
            stage.deadline_at,
        )
        planned_speed = progress.planned_hours / total_working_hours
        return (risk.required_speed / planned_speed - 1) * 100

    @staticmethod
    def _number(value: float | None) -> str:
        """Format a number for display without insignificant decimal zeros."""
        if value is None:
            return "0"
        return f"{value:.2f}".rstrip("0").rstrip(".")
