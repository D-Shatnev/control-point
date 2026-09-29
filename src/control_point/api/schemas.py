"""API schemas for project and document management."""

from datetime import datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, field_serializer, field_validator, model_validator

from control_point.ppr.generator.geometry import ObjectProfile
from control_point.ppr.models import Job, PPRType


class WorkingHoursSchema(BaseModel):
    """Schema for project working hours."""

    model_config = ConfigDict(from_attributes=True)

    start: time | None = None
    end: time | None = None

    @field_validator("start", "end", mode="before")
    @classmethod
    def _strict_time(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            if len(value) != 5 or value[2] != ":":
                raise ValueError("Time must be in HH:MM format")
            hh, mm = value[:2], value[3:]
            if not (hh.isdigit() and mm.isdigit()):
                raise ValueError("Time must be in HH:MM format")
            h, m = int(hh), int(mm)
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError("Invalid time")
            return time(h, m)
        return value

    @field_serializer("start", "end")
    def _ser(self, value: time | None) -> str | None:
        return value.strftime("%H:%M") if value else None

    @model_validator(mode="after")
    def _check(self):
        if (self.start is None) != (self.end is None):
            raise ValueError("Both start and end must be set, or both must be None")
        if self.start is not None and self.start >= self.end:
            raise ValueError("start must be strictly less than end")
        return self


class ProjectOut(BaseModel):
    """Output schema for a project."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    address: str
    working_hours: WorkingHoursSchema
    timezone: str
    created_at: datetime
    profile: ObjectProfile
    has_document: bool


class ProjectCreate(BaseModel):
    """Schema for creating a new project."""

    name: str
    address: str
    working_hours: WorkingHoursSchema
    timezone: str = "Europe/Moscow"
    profile: ObjectProfile | None = None

    @field_validator("timezone")
    @classmethod
    def _check_tz(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("Invalid IANA timezone") from error
        return value


class ProjectUpdate(BaseModel):
    """Schema for updating an existing project."""

    name: str | None = None
    address: str | None = None
    working_hours: WorkingHoursSchema | None = None


class ProjectDocumentUpdate(BaseModel):
    """Schema for updating a project document."""

    jobs: list[Job]

    @model_validator(mode="after")
    def _check(self):
        if self.jobs is None:
            raise ValueError("jobs is required")
        return self


class ProjectDocumentOut(BaseModel):
    """Output schema for a project document."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    document_type: PPRType
    jobs: list[Job]


class SourceAssetOut(BaseModel):
    """A retained original document input and its download address."""

    id: int
    project_id: int
    document_id: int | None
    kind: str
    filename: str
    media_type: str
    created_at: datetime
    download_url: str


class ProjectOperationOut(BaseModel):
    """Durable status of one project document-processing operation."""

    id: int
    project_id: int
    document_id: int | None
    kind: str
    status: str
    message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class FactDetectionOut(BaseModel):
    """One detector observation retained for a persisted project fact."""

    id: int
    equipment_name: str
    bbox: tuple[float, float, float, float]


class FactOut(BaseModel):
    """Traceable frame fact with its detections and original-media URL."""

    id: int
    project_id: int
    captured_at: datetime
    detections: list[FactDetectionOut]
    image_url: str
