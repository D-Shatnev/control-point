"""JSON-ready dashboard DTOs assembled from internal analytics patches."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

from control_point.analytics.models import AnalyticsResult
from control_point.equipment import equipment_class_display_name


@dataclass(frozen=True, slots=True)
class ProjectStatusDTO:
    """Top-level project indicators for the dashboard."""

    total_progress_percent: float | None
    global_health: str
    current_stage_ids: tuple[int | str, ...]
    last_observed_at: str | None
    analytics_as_of: str | None


@dataclass(frozen=True, slots=True)
class StageMetricsDTO:
    """Aggregate machine-hour and deadline metrics for one stage."""

    planned_hours: float
    fact_hours: float
    remaining_hours: float
    available_working_hours: float
    planned_speed: float | None
    required_speed: float | None


@dataclass(frozen=True, slots=True)
class EquipmentBreakdownDTO:
    """Plan-versus-fact details for one equipment class in a stage."""

    equipment_class: str
    name: str
    planned_hours: float
    fact_hours: float
    remaining_hours: float
    progress_percent: float | None


@dataclass(frozen=True, slots=True)
class AlertDTO:
    """Dashboard alert with a stable type and optional interval boundaries."""

    type: str
    message: str
    starts_at: str | None = None
    ends_at: str | None = None


@dataclass(frozen=True, slots=True)
class UnplannedResourceDTO:
    """Observed resource not allocated to an active stage."""

    time: str
    equipment_class: str
    name: str
    machine_hours: float
    reason: str
    message: str


@dataclass(frozen=True, slots=True)
class StageDTO:
    """Complete dashboard representation of one construction stage."""

    id: int | str
    name: str
    status: str
    status_reason: str
    progress_percent: float | None
    metrics: StageMetricsDTO
    equipment_breakdown: tuple[EquipmentBreakdownDTO, ...]
    insight: str
    alerts: tuple[AlertDTO, ...]


@dataclass(frozen=True, slots=True)
class AnalyticsDashboard:
    """Final frontend contract for one project analytics GET response."""

    project_status: ProjectStatusDTO
    stages: tuple[StageDTO, ...]
    project_alerts: tuple[AlertDTO, ...]
    unplanned_resources_log: tuple[UnplannedResourceDTO, ...]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable mapping without internal enum or datetime objects."""
        return self._json_ready(asdict(self))

    @classmethod
    def _json_ready(cls, value: object) -> object:
        """Convert immutable Python containers into standard JSON container types."""
        if isinstance(value, dict):
            return {key: cls._json_ready(item) for key, item in value.items()}
        if isinstance(value, tuple):
            return [cls._json_ready(item) for item in value]
        return value


class AnalyticsPresenter:
    """Convert an internal analytics result into the stable dashboard DTO."""

    def present(self, result: AnalyticsResult) -> AnalyticsDashboard:
        """Build dashboard DTOs without recalculating business metrics."""
        return AnalyticsDashboard(
            project_status=ProjectStatusDTO(
                total_progress_percent=self._display_number(result.status.project_progress_percent),
                global_health=result.status.global_health.value,
                current_stage_ids=result.status.current_stage_ids,
                last_observed_at=self._isoformat(result.timeline.last_observed_at),
                analytics_as_of=self._isoformat(result.timeline.analytics_as_of),
            ),
            stages=tuple(self._stage_dto(result, stage) for stage in result.timeline.baseline_stages),
            project_alerts=self._project_alerts(result),
            unplanned_resources_log=tuple(
                UnplannedResourceDTO(
                    time=resource.window_start.isoformat(),
                    equipment_class=resource.equipment_class.value,
                    name=equipment_class_display_name(resource.equipment_class),
                    machine_hours=self._display_number(resource.machine_hours),
                    reason=resource.reason.value,
                    message=self._unplanned_resource_message(resource.reason.value),
                )
                for resource in result.allocation.unplanned_resources
            ),
        )

    def _stage_dto(self, result: AnalyticsResult, stage: object) -> StageDTO:
        """Combine every internal patch into one stage dashboard DTO."""
        progress = result.progress.by_stage[stage.id]
        risk = result.risk.by_stage[stage.id]
        status = result.status.by_stage[stage.id]
        return StageDTO(
            id=stage.id,
            name=stage.name,
            status=status.status.value,
            status_reason=status.reason.value,
            progress_percent=self._display_number(progress.progress_percent),
            metrics=StageMetricsDTO(
                planned_hours=self._display_number(progress.planned_hours),
                fact_hours=self._display_number(progress.fact_hours),
                remaining_hours=self._display_number(progress.remaining_hours),
                available_working_hours=self._display_number(risk.available_working_hours),
                planned_speed=self._display_number(risk.planned_speed),
                required_speed=self._display_number(risk.required_speed),
            ),
            equipment_breakdown=tuple(
                EquipmentBreakdownDTO(
                    equipment_class=equipment_class.value,
                    name=equipment_class_display_name(equipment_class),
                    planned_hours=self._display_number(planned_hours),
                    fact_hours=self._display_number(fact_hours),
                    remaining_hours=self._display_number(max(planned_hours - fact_hours, 0.0)),
                    progress_percent=self._display_number(
                        min(fact_hours / planned_hours * 100, 100.0) if planned_hours > 0 else None
                    ),
                )
                for equipment_class, (planned_hours, fact_hours) in progress.by_equipment_class.items()
            ),
            insight=result.insights.by_stage[stage.id],
            alerts=(),
        )

    @staticmethod
    def _blind_spot_alert(starts_at: datetime, ends_at: datetime) -> AlertDTO:
        """Render one project-level visual-data gap as a frontend alert."""
        return AlertDTO(
            type="blind_spot",
            starts_at=starts_at.isoformat(),
            ends_at=ends_at.isoformat(),
            message=(
                f"Нет визуальных данных с {starts_at.strftime('%H:%M')} до {ends_at.strftime('%H:%M')}. "  # noqa: RUF001
                "Расчёт на интервале ненадёжен."
            ),
        )

    def _project_alerts(self, result: AnalyticsResult) -> tuple[AlertDTO, ...]:
        """Render no-data and visual-gap conditions as project-level alerts."""
        alerts = tuple(self._blind_spot_alert(spot.starts_at, spot.ends_at) for spot in result.data_quality.blind_spots)
        if result.data_quality.is_data_unavailable:
            return (
                AlertDTO(
                    type="data_unavailable",
                    message="Нет визуальных данных за весь период мониторинга. Аналитика недоступна.",
                ),
                *alerts,
            )
        return alerts

    @staticmethod
    def _unplanned_resource_message(reason: str) -> str:
        """Use a precise human-facing explanation for an unallocated resource."""
        if reason == "off_shift_activity":
            return "Техника зафиксирована вне рабочей смены и не начислена в факт этапа."
        return "Нецелевая техника на объекте. Риск простоя."

    @staticmethod
    def _isoformat(value: datetime | None) -> str | None:
        """Return an optional timestamp in the JSON representation."""
        return value.isoformat() if value is not None else None

    @staticmethod
    def _display_number(value: float | None) -> float | None:
        """Round a computed number only at the external DTO boundary."""
        return None if value is None else round(value, 2)
