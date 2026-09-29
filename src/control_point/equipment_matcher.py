from __future__ import annotations

from control_point.equipment import EquipmentClass


# Каждое правило: (подстрока в нормализованном виде, класс).
# Порядок = приоритет. Первое совпадение выигрывает.
_RULES: list[tuple[str, EquipmentClass]] = [
    # --- Специфичные сначала (составные) ---
    ("экскаватор погрузчик", EquipmentClass.BACKHOE_LOADER),
    ("экскаваторы погрузчики", EquipmentClass.BACKHOE_LOADER),
    ("backhoe loader", EquipmentClass.BACKHOE_LOADER),

    ("кран манипулятор", EquipmentClass.CRANE_MANIPULATOR),
    ("краны манипуляторы", EquipmentClass.CRANE_MANIPULATOR),
    ("crane manipulator", EquipmentClass.CRANE_MANIPULATOR),

    ("автобетоносмеситель", EquipmentClass.MIXER_TRUCK),
    ("автобетоносмесители", EquipmentClass.MIXER_TRUCK),

    ("автобетононасос", EquipmentClass.CONCRETE_PUMP_TRUCK),
    ("автобетононасосы", EquipmentClass.CONCRETE_PUMP_TRUCK),

    ("башенный кран", EquipmentClass.STATIC_CRANE),
    ("краны башенные", EquipmentClass.STATIC_CRANE),
    ("кран башенный", EquipmentClass.STATIC_CRANE),

    ("вилочный погрузчик", EquipmentClass.FORKLIFT),
    ("автопогрузчик вилочный", EquipmentClass.FORKLIFT),
    ("автопогрузчики вилочные", EquipmentClass.FORKLIFT),
    ("погрузчик вилочный", EquipmentClass.FORKLIFT),

    ("мини погрузчик", EquipmentClass.COMPACT_LOADER),
    ("compact loader", EquipmentClass.COMPACT_LOADER),

    ("трубоукладчик", EquipmentClass.LOADER),

    # --- Краны (после специфичных) ---
    ("кран на автомобильном ходу", EquipmentClass.MOBILE_CRANE),
    ("краны на автомобильном ходу", EquipmentClass.MOBILE_CRANE),
    ("кран на пневмоколесном ходу", EquipmentClass.MOBILE_CRANE),
    ("краны на пневмоколесном ходу", EquipmentClass.MOBILE_CRANE),
    ("кран на специальном шасси", EquipmentClass.MOBILE_CRANE),
    ("краны на специальном шасси", EquipmentClass.MOBILE_CRANE),
    ("автокран", EquipmentClass.MOBILE_CRANE),
    ("автокраны", EquipmentClass.MOBILE_CRANE),
    ("кран на гусеничном ходу", EquipmentClass.MOBILE_CRANE),
    ("краны на гусеничном ходу", EquipmentClass.MOBILE_CRANE),
    ("кран на железнодорожном ходу", EquipmentClass.MOBILE_CRANE),

    # --- Земляные ---
    ("экскаватор", EquipmentClass.EXCAVATOR),
    ("экскаваторы", EquipmentClass.EXCAVATOR),
    ("excavator", EquipmentClass.EXCAVATOR),

    ("бульдозер", EquipmentClass.BULLDOZER),
    ("бульдозеры", EquipmentClass.BULLDOZER),
    ("bulldozer", EquipmentClass.BULLDOZER),

    ("автогрейдер", EquipmentClass.GRADER),
    ("автогрейдеры", EquipmentClass.GRADER),
    ("грейдер", EquipmentClass.GRADER),
    ("грейдеры", EquipmentClass.GRADER),

    # --- Катки ---
    ("каток", EquipmentClass.ROLLER),
    ("катки", EquipmentClass.ROLLER),
    ("roller", EquipmentClass.ROLLER),

    # --- Самосвалы ---
    ("самосвал", EquipmentClass.DUMP_TRUCK),
    ("самосвалы", EquipmentClass.DUMP_TRUCK),
    ("dump truck", EquipmentClass.DUMP_TRUCK),

    # --- Погрузчики (после вилочных/мини) ---
    ("погрузчик", EquipmentClass.LOADER),
    ("погрузчики", EquipmentClass.LOADER),
    ("loader", EquipmentClass.LOADER),

    # --- Буровые / свайные ---
    ("установка свайно буровая", EquipmentClass.DRILLING_PILE_RIG),
    ("установки свайно буровые", EquipmentClass.DRILLING_PILE_RIG),
    ("установка для устройства буронабивных свай", EquipmentClass.DRILLING_PILE_RIG),
    ("установки буровые для бурения скважин под сваи", EquipmentClass.DRILLING_PILE_RIG),
    ("копер", EquipmentClass.DRILLING_PILE_RIG),
    ("копры", EquipmentClass.DRILLING_PILE_RIG),

    # --- Грузовые с прицепом ---
    ("полуприцеп", EquipmentClass.CARGO_TRUCK_TRAILER),
    ("полуприцепы", EquipmentClass.CARGO_TRUCK_TRAILER),
    ("тягач седельный", EquipmentClass.CARGO_TRUCK_TRAILER),
    ("тягачи седельные", EquipmentClass.CARGO_TRUCK_TRAILER),
]


def _normalize(name: str) -> str:
    """Lower-case, ё→е, дефисы/подчёркивания → пробел, сжать пробелы."""
    return " ".join(
        name.strip()
        .lower()
        .replace("ё", "е")
        .replace("_", " ")
        .replace("-", " ")
        .split()
    )


# Предрасчёт нормализованных правил с сохранением порядка.
_NORMALIZED_RULES: list[tuple[str, EquipmentClass]] = [
    (_normalize(pattern), cls) for pattern, cls in _RULES
]


def match_equipment_class(name: str) -> EquipmentClass | None:
    """Свободное название техники → EquipmentClass или None.

    Пробегает по упорядоченным правилам и возвращает класс первого
    правила, чья подстрока найдена в нормализованном названии.
    """
    normalized = _normalize(name)
    if not normalized:
        return None

    for pattern, cls in _NORMALIZED_RULES:
        if pattern in normalized:
            return cls
    return None