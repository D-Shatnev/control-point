from datetime import datetime, time
from fastapi import UploadFile
from pydantic import BaseModel, ConfigDict, model_validator

from control_point.ppr.generator.geometry import ObjectProfile 
from control_point.ppr.models import PPRType, Job

from pydantic import BaseModel, ConfigDict, model_validator, field_validator, field_serializer
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class WorkingHoursSchema(BaseModel):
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
                raise ValueError("Время должно быть в формате HH:MM")
            hh, mm = value[:2], value[3:]
            if not (hh.isdigit() and mm.isdigit()):
                raise ValueError("Время должно быть в формате HH:MM")
            h, m = int(hh), int(mm)
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError("Некорректное время")
            return time(h, m)
        return value

    @field_serializer("start", "end")
    def _ser(self, value: time | None) -> str | None:
        return value.strftime("%H:%M") if value else None

    @model_validator(mode="after")
    def _check(self):
        if (self.start is None) != (self.end is None):
            raise ValueError("start и end должны быть оба заданы или оба None")
        if self.start is not None and self.start >= self.end:
            raise ValueError("start должен быть строго меньше end")
        return self

    @field_serializer("start", "end")
    def _ser(self, value: time | None) -> str | None:
        return value.strftime("%H:%M") if value else None

    @model_validator(mode="after")
    def _check(self):
        if (self.start is None) != (self.end is None):
            raise ValueError("start и end должны быть оба заданы или оба None")
        if self.start is not None and self.start == self.end:
            raise ValueError("start и end не должны совпадать")
        return self

class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    address: str
    working_hours: WorkingHoursSchema
    timezone: str
    created_at: datetime
    profile: ObjectProfile


class ProjectCreate(BaseModel):
    name: str
    address: str
    working_hours: WorkingHoursSchema
    timezone: str = "Europe/Moscow"

    @field_validator("timezone")
    @classmethod
    def _check_tz(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise ValueError("Некорректная IANA timezone")
        return value


class ProjectUpdate(BaseModel):
    name: str | None = None
    address: str | None = None
    working_hours: WorkingHoursSchema | None = None


class ProjectDocumentUpdate(BaseModel):
    jobs: list[Job]

    @model_validator(mode="after")
    def _check(self):
        if self.jobs is None:
            raise ValueError("jobs обязателен")
        return self
    

class ProjectDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    document_type: PPRType
    jobs: list[Job]
