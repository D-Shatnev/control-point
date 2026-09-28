"""Input contracts for the stateless project analytics calculator.

The API layer is responsible for loading these values from persistent storage.
The calculator will use only this in-memory snapshot, which keeps calculations
deterministic and independent of the database implementation.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from types import MappingProxyType

from control_point.equipment import EquipmentClass


@dataclass(frozen=True, slots=True)
class WorkingSchedule:
    """Daily working interval used to calculate available project time.

    The interval must not cross midnight. Support for multiple shifts or
    exceptions can be added later without changing the calculator input root.
    """

    workday_start: time
    workday_end: time

    def __post_init__(self) -> None:
        """Validate that the workday is a positive same-day interval."""
        if self.workday_start >= self.workday_end:
            raise ValueError("workday_start must be earlier than workday_end")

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
        if self.planned_hours < 0:
            raise ValueError("planned_hours must not be negative")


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
        if self.starts_at >= self.deadline_at:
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
    working_schedule: WorkingSchedule
    baseline_stages: tuple[BaselineStage, ...]
    equipment_facts: tuple[EquipmentFact, ...]

    def __post_init__(self) -> None:
        """Ensure input collections are stable and stage identifiers are unique."""
        object.__setattr__(self, "baseline_stages", tuple(self.baseline_stages))
        object.__setattr__(self, "equipment_facts", tuple(self.equipment_facts))

        stage_ids = [stage.id for stage in self.baseline_stages]
        if len(stage_ids) != len(set(stage_ids)):
            raise ValueError("baseline_stages must not repeat a stage id")


@dataclass(frozen=True, slots=True)
class TimelineHour:
    """Physical equipment maxima observed within a single one-hour window."""

    starts_at: datetime
    physical_equipment_counts: Mapping[EquipmentClass, int]

    def __post_init__(self) -> None:
        """Copy physical counts into an immutable snapshot."""
        object.__setattr__(self, "physical_equipment_counts", MappingProxyType(dict(self.physical_equipment_counts)))


@dataclass(frozen=True, slots=True)
class AnalyticsTimeline:
    """Immutable project context, observations, and their exact time boundaries.

    starts_at and ends_at are the timestamps of the first and last equipment
    observations. Hourly aggregation boundaries are stored in hours.
    """

    project_id: int | str
    working_schedule: WorkingSchedule
    baseline_stages: tuple[BaselineStage, ...]
    starts_at: datetime | None
    ends_at: datetime | None
    hours: tuple[TimelineHour, ...]

    def __post_init__(self) -> None:
        """Freeze the stage and hour sequences passed by callers."""
        object.__setattr__(self, "baseline_stages", tuple(self.baseline_stages))
        object.__setattr__(self, "hours", tuple(self.hours))


@dataclass(frozen=True, slots=True)
class KtiPatch:
    """Normative machine hours calculated from physical hourly observations."""

    kti: float
    normative_machine_hours_by_hour: Mapping[datetime, Mapping[EquipmentClass, float]]

    def __post_init__(self) -> None:
        """Copy nested machine-hour mappings into an immutable patch."""
        normalized_hours = {
            window_start: MappingProxyType(dict(machine_hours))
            for window_start, machine_hours in self.normative_machine_hours_by_hour.items()
        }
        object.__setattr__(self, "normative_machine_hours_by_hour", MappingProxyType(normalized_hours))


@dataclass(frozen=True, slots=True)
class WorkingCalendarPatch:
    """Working-hour flags and available deadline capacity from the last fact."""

    as_of: datetime | None
    is_working_by_hour: Mapping[datetime, bool]
    available_hours_to_deadline_by_stage: Mapping[int | str, float]

    def __post_init__(self) -> None:
        """Copy calendar mappings into an immutable patch."""
        object.__setattr__(self, "is_working_by_hour", MappingProxyType(dict(self.is_working_by_hour)))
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
    """Normative resource observed when no active stage requires its class."""

    window_start: datetime
    equipment_class: EquipmentClass
    machine_hours: float


@dataclass(frozen=True, slots=True)
class AllocationConflict:
    """Normative resource that multiple active stages require in the same hour."""

    window_start: datetime
    equipment_class: EquipmentClass
    machine_hours: float
    candidate_stage_ids: tuple[int | str, ...]


@dataclass(frozen=True, slots=True)
class AllocationPatch:
    """Allocated normative hours plus resources requiring later resolution."""

    allocated_machine_hours_by_stage: Mapping[int | str, Mapping[EquipmentClass, float]]
    unplanned_resources: tuple[UnplannedResource, ...]
    conflicts: tuple[AllocationConflict, ...]

    def __post_init__(self) -> None:
        """Copy allocation mappings and issue sequences into immutable structures."""
        allocated_hours = {
            stage_id: MappingProxyType(dict(machine_hours))
            for stage_id, machine_hours in self.allocated_machine_hours_by_stage.items()
        }
        object.__setattr__(self, "allocated_machine_hours_by_stage", MappingProxyType(allocated_hours))
        object.__setattr__(self, "unplanned_resources", tuple(self.unplanned_resources))
        object.__setattr__(self, "conflicts", tuple(self.conflicts))


@dataclass(frozen=True, slots=True)
class AnalyticsResult:
    """Composed result of all analytics enrichments currently enabled."""

    timeline: AnalyticsTimeline
    kti: KtiPatch
    calendar: WorkingCalendarPatch
    active_stages: ActiveStagesPatch
    allocation: AllocationPatch
