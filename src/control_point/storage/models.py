"""Immutable domain models used by the SQLite storage API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time


@dataclass(frozen=True, slots=True)
class WorkingHours:
    """A daily working interval independent of the day of week.

    Both values set to ``None`` represent a round-the-clock schedule. A start
    time later than the end time represents an interval crossing midnight.
    """

    start: time | None = None
    end: time | None = None

    def __post_init__(self) -> None:
        """Validate that the interval has an unambiguous meaning."""
        if (self.start is None) != (self.end is None):
            raise ValueError("start and end must both be set or both be None")
        if self.start is not None and self.start == self.end:
            raise ValueError("start and end must not be equal")


@dataclass(frozen=True, slots=True)
class Project:
    """A construction project and its daily schedule."""

    id: int
    name: str
    address: str
    working_hours: WorkingHours
    timezone: str
    context_json: str
    created_at: datetime

@dataclass(frozen=True, slots=True)
class ProjectDocument:
    """A construction project document with all internal representations."""
    
    id: int
    project_id: int
    name: str
    document_type: str
    jobs: str

@dataclass(frozen=True, slots=True)
class ProjectStage:
    """A planned construction stage with inclusive calendar boundaries."""

    id: int
    project_id: int
    name: str
    planned_start_date: date
    planned_end_date: date


@dataclass(frozen=True, slots=True)
class StageEquipmentHours:
    """Planned positive machine hours of one equipment type on a stage."""

    stage_id: int
    equipment_name: str
    machine_hours: float


@dataclass(frozen=True, slots=True)
class StageWithEquipmentHours:
    """A stage with all configured equipment machine-hour values."""

    stage: ProjectStage
    equipment_hours: list[StageEquipmentHours]


@dataclass(frozen=True, slots=True)
class StoredImage:
    """Image bytes and the MIME type required to return them to a client."""

    media_type: str
    content: bytes


@dataclass(frozen=True, slots=True)
class ContextImage:
    """A context image attached to a project."""

    id: int
    project_id: int
    image: StoredImage


@dataclass(frozen=True, slots=True)
class Fact:
    """An immutable timestamped photo fact."""

    id: int
    project_id: int
    captured_at: datetime


@dataclass(frozen=True, slots=True)
class FactDetectionInput:
    """Detection data accepted while creating an immutable fact."""

    equipment_name: str
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class FactDetection:
    """An immutable equipment detection belonging to a fact."""

    id: int
    fact_id: int
    equipment_name: str
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class FactWithDetections:
    """A fact, its original image, and all immutable detections."""

    fact: Fact
    image: StoredImage
    detections: list[FactDetection]
