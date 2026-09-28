from datetime import datetime, timedelta
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, computed_field, field_serializer, field_validator, WithJsonSchema


# ============================================================
# Единицы измерения
# ============================================================

class UnitCategory(Enum):
    LENGTH = "length"
    AREA = "area"
    VOLUME = "volume"
    MASS = "mass"
    COUNT = "count"
    TIME = "time"
    OTHER = "other"


class Unit:
    __slots__ = ("label", "category")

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
        for attr in dir(Units):
            unit = getattr(Units, attr)
            if isinstance(unit, Unit) and (
                unit.label == label or unit.label.rstrip(".") == label
            ):
                return unit
        return Units.UNKNOWN


# ============================================================
# Enum'ы
# ============================================================

class PPRType(str, Enum):
    FULL = "full"
    PARTIAL = "partial"
    UNKNOWN = "unknown"


class ResourceKind(str, Enum):
    LABOR = "labor"
    MACHINERY = "machinery"
    MATERIAL = "material"


class ObjectType(str, Enum):
    HOUSING = "Жильё"
    EDUCATION = "Образование"
    HEALTHCARE = "Здравоохранение"
    SPORT = "Спорт"
    CULTURE = "Культура"
    ADMIN = "Административные здания"
    PRESCHOOL = "ДОУ"
    OFFICE = "Офисно-деловой центр"
    ROADS = "Дороги"


# ============================================================
# Базовые миксины
# ============================================================

class Temporal(BaseModel):
    """Миксин для сущностей с временны́ми рамками."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    start_datetime: datetime | None = None
    stop_datetime: datetime | None = None

    @computed_field
    @property
    def duration(self) -> timedelta | None:
        if self.start_datetime is None or self.stop_datetime is None:
            return None
        return self.stop_datetime - self.start_datetime


class UnitMixin(BaseModel):
    """Миксин с Unit, который умеет сериализоваться в строку."""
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


# ============================================================
# Модели
# ============================================================

class Allocation(UnitMixin, Temporal):
    """Выделение ресурса на операцию."""
    resource_name: str
    resource_kind: ResourceKind
    quantity: float | None = None
    unit: UnitField


class Task(UnitMixin, Temporal):
    """Операция внутри вида работ."""
    name: str
    unit: UnitField
    volume: float | None = None
    measure_multiplier: float | None = None 
    sequence_order: int | None = None
    allocations: list[Allocation] = []


class Job(Temporal):
    """Вид работ."""
    name: str
    matched_catalog_code: str | None = None
    tasks: list[Task] = []


class PPR(Temporal):
    """Проект производства работ."""
    name: str
    document_type: PPRType = PPRType.UNKNOWN
    object_name: str | None = None
    object_type: ObjectType | None = None
    jobs: list[Job] = []