"""Pydantic domain contracts for work execution plans and their resources."""

from datetime import datetime, timedelta
from enum import Enum, StrEnum
from typing import Annotated
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, computed_field, field_serializer, field_validator

# Units of measure


class UnitCategory(Enum):
    """Physical categories supported by the PPR unit catalog."""

    LENGTH = "length"
    AREA = "area"
    VOLUME = "volume"
    MASS = "mass"
    COUNT = "count"
    TIME = "time"
    OTHER = "other"


class Unit:
    """A labeled unit of measure with a physical category."""

    __slots__ = ("category", "label")

    def __init__(self, label: str, category: UnitCategory):
        self.label = label
        self.category = category

    def __str__(self) -> str:
        return self.label

    def __repr__(self) -> str:
        return f"Unit({self.label!r})"

    def __eq__(self, other) -> bool:
        if isinstance(other, Unit):
            return self.label == other.label
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self.label)


UnitField = Annotated[
    Unit,
    WithJsonSchema({"type": "string", "examples": ["м³", "м²", "шт."]}),
]


class Units:
    """Canonical units accepted by PPR model serialization and validation."""

    M = Unit("м", UnitCategory.LENGTH)
    MM = Unit("мм", UnitCategory.LENGTH)
    MP = Unit("м.п.", UnitCategory.LENGTH)

    M2 = Unit("м²", UnitCategory.AREA)

    M3 = Unit("м³", UnitCategory.VOLUME)
    L = Unit("л", UnitCategory.VOLUME)

    T = Unit("т", UnitCategory.MASS)
    KG = Unit("кг", UnitCategory.MASS)

    PCS = Unit("шт.", UnitCategory.COUNT)
    PCS2 = Unit("шт", UnitCategory.COUNT)
    SET = Unit("компл.", UnitCategory.COUNT)
    ELEMENT = Unit("элемент", UnitCategory.COUNT)

    MAN_HOUR = Unit("чел.-час", UnitCategory.TIME)
    MAN_SHIFT = Unit("чел.-смен", UnitCategory.TIME)
    MACH_HOUR = Unit("маш.-час", UnitCategory.TIME)
    MACH_SHIFT = Unit("маш.-смен", UnitCategory.TIME)

    HUMAN = Unit("чел.", UnitCategory.COUNT)
    MACHINE = Unit("маш.", UnitCategory.COUNT)

    PERCENT = Unit("%", UnitCategory.OTHER)
    UNKNOWN = Unit("?", UnitCategory.OTHER)

    @staticmethod
    def get_unit_by_label(label: str) -> Unit:
        """Return the matching canonical unit or the unknown-unit sentinel."""
        for attr in dir(Units):
            unit = getattr(Units, attr)
            if isinstance(unit, Unit) and (unit.label == label or unit.label.rstrip(".") == label):
                return unit
        return Units.UNKNOWN


# Enumerations


class PPRType(StrEnum):
    """Completeness classifications for a work execution plan."""

    FULL = "full"
    PARTIAL = "partial"
    UNKNOWN = "unknown"


class ResourceKind(StrEnum):
    """Kinds of resources allocated to a construction task."""

    LABOR = "labor"
    MACHINERY = "machinery"
    MATERIAL = "material"


class ObjectType(StrEnum):
    """Supported construction object categories in their user-facing language."""

    HOUSING = "Жильё"
    EDUCATION = "Образование"
    HEALTHCARE = "Здравоохранение"
    SPORT = "Спорт"
    CULTURE = "Культура"
    ADMIN = "Административные здания"
    PRESCHOOL = "ДОУ"
    OFFICE = "Офисно-деловой центр"
    ROADS = "Дороги"


# Shared mixins


class Temporal(BaseModel):
    """Mixin for domain entities that may have a start and stop timestamp."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    start_datetime: datetime | None = None
    stop_datetime: datetime | None = None

    @computed_field
    @property
    def duration(self) -> timedelta | None:
        """Return the duration when both timestamps are available."""
        if self.start_datetime is None or self.stop_datetime is None:
            return None
        return self.stop_datetime - self.start_datetime


class UnitMixin(BaseModel):
    """Serialize and validate custom Unit instances in Pydantic models."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    @field_serializer("unit", check_fields=False)
    def _serialize_unit(self, unit: Unit) -> str:
        return unit.label if unit else "?"

    @field_validator("unit", mode="before", check_fields=False)
    @classmethod
    def _validate_unit(cls, value):
        if isinstance(value, Unit):
            return value
        if isinstance(value, str):
            return Units.get_unit_by_label(value)
        return Units.UNKNOWN


# Domain models


class Allocation(UnitMixin, Temporal):
    """A resource allocation assigned to one construction task."""

    resource_name: str
    resource_kind: ResourceKind
    quantity: float | None = None
    standard: float | None = None
    unit: UnitField


class Task(UnitMixin, Temporal):
    """An operation within a construction work type."""

    name: str
    unit: UnitField
    volume: float | None = None
    measure_multiplier: float | None = None
    sequence_order: int | None = None
    allocations: list[Allocation] = Field(default_factory=list)


class Job(Temporal):
    """A construction work type composed of tasks."""

    name: str
    matched_catalog_code: str | None = None
    tasks: list[Task] = Field(default_factory=list)
    uid: str = Field(default_factory=lambda: uuid4().hex)


class PPR(Temporal):
    """A work execution plan composed of construction jobs."""

    name: str
    document_type: PPRType = PPRType.UNKNOWN
    jobs: list[Job] = Field(default_factory=list)
