"""Canonical construction-equipment classes shared across application modules."""

from enum import StrEnum


class EquipmentClass(StrEnum):
    """Stable identifiers for equipment recognized by the current YOLO model."""

    EXCAVATOR = "excavator"
    DUMP_TRUCK = "dump_truck"
    BULLDOZER = "bulldozer"
    MOBILE_CRANE = "mobile_crane"
    ROLLER = "roller"
    GRADER = "grader"
    MIXER_TRUCK = "mixer_truck"
    FORKLIFT = "forklift"
    LOADER = "loader"
    BACKHOE_LOADER = "backhoe_loader"
    COMPACT_LOADER = "compact_loader"
    CARGO_TRUCK_TRAILER = "cargo_truck_trailer"
    STATIC_CRANE = "static_crane"
    CRANE_MANIPULATOR = "crane_manipulator"
    DRILLING_PILE_RIG = "drilling_pile_rig"
    CONCRETE_PUMP_TRUCK = "concrete_pump_truck"


_EQUIPMENT_CLASS_DISPLAY_NAMES: dict[EquipmentClass, str] = {
    EquipmentClass.EXCAVATOR: "Экскаватор",
    EquipmentClass.DUMP_TRUCK: "Самосвал",
    EquipmentClass.BULLDOZER: "Бульдозер",
    EquipmentClass.MOBILE_CRANE: "Автокран",
    EquipmentClass.ROLLER: "Каток",
    EquipmentClass.GRADER: "Автогрейдер",
    EquipmentClass.MIXER_TRUCK: "Автобетоносмеситель",
    EquipmentClass.FORKLIFT: "Вилочный погрузчик",
    EquipmentClass.LOADER: "Погрузчик",
    EquipmentClass.BACKHOE_LOADER: "Экскаватор-погрузчик",
    EquipmentClass.COMPACT_LOADER: "Мини-погрузчик",
    EquipmentClass.CARGO_TRUCK_TRAILER: "Грузовой автомобиль с прицепом",  # noqa: RUF001
    EquipmentClass.STATIC_CRANE: "Башенный кран",
    EquipmentClass.CRANE_MANIPULATOR: "Кран-манипулятор",
    EquipmentClass.DRILLING_PILE_RIG: "Буровая/сваебойная установка",
    EquipmentClass.CONCRETE_PUMP_TRUCK: "Автобетононасос",
}


def equipment_class_display_name(equipment_class: EquipmentClass) -> str:
    """Return the Russian display name for a canonical equipment class."""
    return _EQUIPMENT_CLASS_DISPLAY_NAMES[equipment_class]
