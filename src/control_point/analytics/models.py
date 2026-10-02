"""Input contracts for the stateless project analytics calculator.

The API layer is responsible for loading these values from persistent storage.
The calculator will use only this in-memory snapshot, which keeps calculations
deterministic and independent of the database implementation.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from enum import StrEnum
from math import isfinite
from types import MappingProxyType
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from control_point.equipment import EquipmentClass


def _is_timezone_aware(value: datetime) -> bool:
    """Return whether a datetime has a concrete UTC offset."""
    return value.tzinfo is not None and value.utcoffset() is not None


class UnplannedResourceReason(StrEnum):
    """Why confirmed machine hours could not be allocated to a stage."""

    OFF_SHIFT_ACTIVITY = "off_shift_activity"
    NO_ACTIVE_DEMAND = "no_active_demand"


@dataclass(frozen=True, slots=True)
class WorkingSchedule:
    """Daily working interval used to calculate available project time.

    The interval must not cross midnight; midnight-to-midnight represents a
    full day. Support for multiple shifts or exceptions can be added later.
    """

    workday_start: time
    workday_end: time

    def __post_init__(self) -> None:
        """Validate a same-day shift or the full-day midnight sentinel."""
        if self.workday_start >= self.workday_end and not (
            self.workday_start == self.workday_end == time(0)
        ):
            raise ValueError("workday_start must be earlier than workday_end, or both midnight for a full day")

    def is_working_day(self, _day: date) -> bool:
        """Return whether the schedule applies on a date; currently every day works."""
        return True


@dataclass(frozen=True, slots=True)
class ResourceRequirement:
    """Planned normative machine hours for one equipment class in a stage."""

    equipment_class: EquipmentClass
    planned_hours: float

    def __post_init__(self) -> None:
        """Validate a resource requirement from the project baseline."""
        if not isinstance(self.equipment_class, EquipmentClass):
            raise TypeError("equipment_class must be an EquipmentClass")
        if isinstance(self.planned_hours, bool) or not isinstance(self.planned_hours, (int, float)):
            raise TypeError("planned_hours must be a finite number")
        if not isfinite(self.planned_hours) or self.planned_hours < 0:
            raise ValueError("planned_hours must be a finite non-negative number")


@dataclass(frozen=True, slots=True)
class BaselineStage:
    """A scheduled construction stage and its planned resource requirements."""

    id: int | str
    name: str
    starts_at: datetime
    deadline_at: datetime
    resource_requirements: tuple[ResourceRequirement, ...]

    def __post_init__(self) -> None:
        """Validate timeline boundaries and prohibit duplicate resource classes."""
        if not self.name.strip():
            raise ValueError("stage name must not be blank")
        if not _is_timezone_aware(self.starts_at) or not _is_timezone_aware(self.deadline_at):
            raise ValueError("stage timestamps must be timezone-aware")
        if self.starts_at.astimezone(UTC) >= self.deadline_at.astimezone(UTC):
            raise ValueError("starts_at must be earlier than deadline_at")

        classes = [requirement.equipment_class for requirement in self.resource_requirements]
        if len(classes) != len(set(classes)):
            raise ValueError("resource_requirements must not repeat an equipment class")


@dataclass(frozen=True, slots=True)
class EquipmentFact:
    """Equipment counts detected by computer vision at one moment in time."""

    observed_at: datetime
    equipment_counts: Mapping[EquipmentClass, int]

    def __post_init__(self) -> None:
        """Validate counts and copy them into an immutable mapping snapshot."""
        if not _is_timezone_aware(self.observed_at):
            raise ValueError("observed_at must be timezone-aware")
        normalized_counts = dict(self.equipment_counts)
        for equipment_class, count in normalized_counts.items():
            if not isinstance(equipment_class, EquipmentClass):
                raise TypeError("equipment_counts keys must be EquipmentClass values")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError("equipment counts must be non-negative integers")
        object.__setattr__(self, "equipment_counts", MappingProxyType(normalized_counts))


@dataclass(frozen=True, slots=True)
class AnalyticsInput:
    """Complete database snapshot required by the analytics calculator.

    Facts are intentionally stage-agnostic: resource allocation is decided by
    the calculator from the baseline timeline and current risk metric.
    """

    project_id: int | str
    project_timezone: str
    working_schedule: WorkingSchedule
    baseline_stages: tuple[BaselineStage, ...]
    equipment_facts: tuple[EquipmentFact, ...]

    def __post_init__(self) -> None:
        """Ensure input collections are stable and stage identifiers are unique."""
        if not isinstance(self.project_timezone, str) or not self.project_timezone.strip():
            raise ValueError("project_timezone must be a non-empty IANA timezone name")
        try:
            ZoneInfo(self.project_timezone)
        except ZoneInfoNotFoundError as error:
            raise ValueError("project_timezone must be a valid IANA timezone name") from error
        object.__setattr__(self, "baseline_stages", tuple(self.baseline_stages))
        object.__setattr__(self, "equipment_facts", tuple(self.equipment_facts))

        stage_ids = [stage.id for stage in self.baseline_stages]
        if len(stage_ids) != len(set(stage_ids)):
            raise ValueError("baseline_stages must not repeat a stage id")


@dataclass(frozen=True, slots=True)
class TimelineHour:
    """Confirmed machine hours and observation availability in one hour window."""

    starts_at: datetime
    ends_at: datetime
    confirmed_machine_hours: Mapping[EquipmentClass, float]
    has_observation: bool

    def __post_init__(self) -> None:
        """Copy confirmed machine hours into an immutable snapshot."""
        object.__setattr__(self, "confirmed_machine_hours", MappingProxyType(dict(self.confirmed_machine_hours)))


@dataclass(frozen=True, slots=True)
class AnalyticsTimeline:
    """Immutable project context and bucketed observations in the project timezone."""

    project_id: int | str
    project_timezone: str
    working_schedule: WorkingSchedule
    baseline_stages: tuple[BaselineStage, ...]
    starts_at: datetime | None
    last_observed_at: datetime | None
    analytics_as_of: datetime | None
    hours: tuple[TimelineHour, ...]

    def __post_init__(self) -> None:
        """Freeze the stage and hour sequences passed by callers."""
        object.__setattr__(self, "baseline_stages", tuple(self.baseline_stages))
        object.__setattr__(self, "hours", tuple(self.hours))

    @property
    def ends_at(self) -> datetime | None:
        """Compatibility alias for the exact timestamp of the last observation."""
        return self.last_observed_at


@dataclass(frozen=True, slots=True)
class WorkingCalendarPatch:
    """Working bucket capacity and deadline availability from analytics_as_of."""

    as_of: datetime | None
    is_working_by_hour: Mapping[datetime, bool]
    available_hours_to_deadline_by_stage: Mapping[int | str, float]
    working_hours_by_hour: Mapping[datetime, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Copy calendar mappings into an immutable patch."""
        object.__setattr__(self, "is_working_by_hour", MappingProxyType(dict(self.is_working_by_hour)))
        object.__setattr__(self, "working_hours_by_hour", MappingProxyType(dict(self.working_hours_by_hour)))
        object.__setattr__(
            self,
            "available_hours_to_deadline_by_stage",
            MappingProxyType(dict(self.available_hours_to_deadline_by_stage)),
        )


@dataclass(frozen=True, slots=True)
class ActiveStagesPatch:
    """Baseline stages that overlap each hourly observation window."""

    active_stage_ids_by_hour: Mapping[datetime, tuple[int | str, ...]]

    def __post_init__(self) -> None:
        """Copy stage identifiers into immutable, ordered hourly sequences."""
        stage_ids = {window_start: tuple(ids) for window_start, ids in self.active_stage_ids_by_hour.items()}
        object.__setattr__(self, "active_stage_ids_by_hour", MappingProxyType(stage_ids))


@dataclass(frozen=True, slots=True)
class UnplannedResource:
    """Confirmed resource observed when no active stage requires its class."""

    window_start: datetime
    equipment_class: EquipmentClass
    machine_hours: float
    reason: UnplannedResourceReason = UnplannedResourceReason.NO_ACTIVE_DEMAND


@dataclass(frozen=True, slots=True)
class AllocationPatch:
    """Confirmed machine hours allocated to stages and unplanned resources."""

    allocated_machine_hours_by_stage: Mapping[int | str, Mapping[EquipmentClass, float]]
    unplanned_resources: tuple[UnplannedResource, ...]

    def __post_init__(self) -> None:
        """Copy allocation mappings and issue sequences into immutable structures."""
        allocated_hours = {
            stage_id: MappingProxyType(dict(machine_hours))
            for stage_id, machine_hours in self.allocated_machine_hours_by_stage.items()
        }
        object.__setattr__(self, "allocated_machine_hours_by_stage", MappingProxyType(allocated_hours))
        object.__setattr__(self, "unplanned_resources", tuple(self.unplanned_resources))


@dataclass(frozen=True, slots=True)
class StageProgress:
    """Plan-versus-fact machine-hour metrics for one baseline stage."""

    planned_hours: float
    fact_hours: float
    remaining_hours: float
    progress_percent: float | None
    by_equipment_class: Mapping[EquipmentClass, tuple[float, float]]

    def __post_init__(self) -> None:
        """Copy class-level plan and fact pairs into an immutable mapping."""
        object.__setattr__(self, "by_equipment_class", MappingProxyType(dict(self.by_equipment_class)))


@dataclass(frozen=True, slots=True)
class ProgressPatch:
    """Progress metrics calculated for every baseline stage."""

    by_stage: Mapping[int | str, StageProgress]

    def __post_init__(self) -> None:
        """Copy stage progress into an immutable mapping."""
        object.__setattr__(self, "by_stage", MappingProxyType(dict(self.by_stage)))


@dataclass(frozen=True, slots=True)
class StageRisk:
    """Remaining work, calendar capacity, and required speed for one stage."""

    remaining_work_hours: float | None
    available_working_hours: float
    planned_speed: float | None
    required_speed: float | None
    is_overdue: bool


@dataclass(frozen=True, slots=True)
class RiskPatch:
    """Deadline risk metrics calculated for every baseline stage."""

    by_stage: Mapping[int | str, StageRisk]

    def __post_init__(self) -> None:
        """Copy stage risks into an immutable mapping."""
        object.__setattr__(self, "by_stage", MappingProxyType(dict(self.by_stage)))


@dataclass(frozen=True, slots=True)
class BlindSpot:
    """Contiguous working-time interval without visual observations."""

    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True, slots=True)
class DataQualityPatch:
    """Visual-data availability issues detected in the project timeline."""

    blind_spots: tuple[BlindSpot, ...]
    is_data_unavailable: bool = False

    def __post_init__(self) -> None:
        """Freeze the blind-spot sequence passed by callers."""
        object.__setattr__(self, "blind_spots", tuple(self.blind_spots))


class StageStatus(StrEnum):
    """Dashboard status for a construction stage based on resource analytics."""

    UNTRACKED = "untracked"
    COMPLETED = "completed"
    GREEN = "green"
    WARNING = "warning"
    RED = "red"


class StageStatusReason(StrEnum):
    """Machine-readable explanation of a stage dashboard status."""

    UNTRACKED = "untracked"
    DATA_UNAVAILABLE = "data_unavailable"
    COMPLETED = "completed"
    OVERDUE = "overdue"
    DEADLINE_UNREACHABLE = "deadline_unreachable"
    SPEED_EXCEEDED = "speed_exceeded"
    SPEED_WARNING = "speed_warning"
    ON_TRACK = "on_track"


@dataclass(frozen=True, slots=True)
class StageStatusInfo:
    """Dashboard status paired with the rule that produced it."""

    status: StageStatus
    reason: StageStatusReason


@dataclass(frozen=True, slots=True)
class StatusPatch:
    """Stage dashboard statuses and aggregated project health."""

    by_stage: Mapping[int | str, StageStatusInfo]
    global_health: StageStatus
    project_progress_percent: float | None
    current_stage_ids: tuple[int | str, ...]

    def __post_init__(self) -> None:
        """Copy stage statuses into an immutable mapping."""
        object.__setattr__(self, "by_stage", MappingProxyType(dict(self.by_stage)))
        object.__setattr__(self, "current_stage_ids", tuple(self.current_stage_ids))


@dataclass(frozen=True, slots=True)
class InsightPatch:
    """Deterministic foreman diagnostics generated for baseline stages."""

    by_stage: Mapping[int | str, str]

    def __post_init__(self) -> None:
        """Copy stage insights into an immutable mapping."""
        object.__setattr__(self, "by_stage", MappingProxyType(dict(self.by_stage)))


@dataclass(frozen=True, slots=True)
class AnalyticsResult:
    """Composed result of all analytics enrichments currently enabled."""

    timeline: AnalyticsTimeline
    calendar: WorkingCalendarPatch
    active_stages: ActiveStagesPatch
    allocation: AllocationPatch
    progress: ProgressPatch
    risk: RiskPatch
    data_quality: DataQualityPatch
    status: StatusPatch
    insights: InsightPatch
