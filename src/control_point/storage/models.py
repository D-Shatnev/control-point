"""Immutable domain models used by the SQLite storage API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum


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


class SourceAssetKind(StrEnum):
    """Roles of source files retained for project-document traceability."""

    PPR = "ppr"
    CALENDAR = "calendar"
    CONTEXT_FRAME = "context_frame"


class OperationKind(StrEnum):
    """Long-running project workflow categories."""

    DOCUMENT_INITIALIZATION = "document_initialization"
    MEDIA_ANALYSIS = "media_analysis"


class OperationStatus(StrEnum):
    """Persisted execution states for project workflows."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class SourceAsset:
    """Metadata for one uploaded document source retained by a project."""

    id: int
    project_id: int
    document_id: int | None
    kind: SourceAssetKind
    filename: str
    media_type: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class StoredSourceAsset:
    """A source asset together with its original binary content."""

    asset: SourceAsset
    content: bytes


@dataclass(frozen=True, slots=True)
class ProjectOperation:
    """Durable status record for a project workflow execution."""

    id: int
    project_id: int
    document_id: int | None
    kind: OperationKind
    status: OperationStatus
    message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

@dataclass(frozen=True, slots=True)
class ProjectStage:
    """A planned construction stage with inclusive calendar boundaries."""

    id: int
    project_id: int
    name: str
    planned_start_date: date
    planned_end_date: date
    stage_key: str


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
