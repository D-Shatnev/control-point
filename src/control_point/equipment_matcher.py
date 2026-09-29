from __future__ import annotations

import unicodedata

import pymorphy3

from control_point.equipment import EquipmentClass


# ---------- Лемматизация ----------

_morph = pymorphy3.MorphAnalyzer()


def _is_cyrillic(word: str) -> bool:
    """True, если слово состоит из кириллических букв."""
    return any(
        "CYRILLIC" in unicodedata.name(ch, "")
        for ch in word
    )


def _lemmatize_word(word: str) -> str:
    """Привести русское слово к начальной форме; латиницу/цифры не трогать."""
    if not _is_cyrillic(word):
        return word
    return _morph.parse(word)[0].normal_form


def _normalize(name: str) -> str:
    """Lower-case, ё→е, дефисы/подчёркивания/запятые → пробел, лемматизация."""
    cleaned = (
        name.strip()
        .lower()
        .replace("ё", "е")
        .replace("_", " ")
        .replace("-", " ")
        .replace(",", " ")
    )
    return " ".join(_lemmatize_word(w) for w in cleaned.split())


# ---------- Исключения ----------
# Проверяются ДО правил. Если совпало — возвращаем None.
# Это навесное оборудование и НЕ-целевые краны.
_EXCLUDE_PATTERNS: tuple[str, ...] = (
    "на базе экскаватор",
    "на базе трактор",
    "на базе кран",
    "на базе автомобиль",
    "на базе шасси",
    "кран мостовой",
    "кран козловой",
    "кран полукозловой",
    "кран портальный",
    "кран консольный",
    "кран подвесной",
    "кран шахтный",
    "кран укладочный",
)


# ---------- Правила ----------
# ВАЖНО: порядок = приоритет. Специфичные раньше общих.
# Формулировки — в лемматизированной форме (после pymorphy3).
_RULES: list[tuple[str, EquipmentClass]] = [
    # --- Составные: экскаватор-погрузчик ---
    ("экскаватор погрузчик", EquipmentClass.BACKHOE_LOADER),
    ("backhoe loader", EquipmentClass.BACKHOE_LOADER),

    # --- Составные: краны ---
    ("кран манипулятор", EquipmentClass.CRANE_MANIPULATOR),
    ("crane manipulator", EquipmentClass.CRANE_MANIPULATOR),

    ("башенный кран", EquipmentClass.STATIC_CRANE),
    ("кран башенный", EquipmentClass.STATIC_CRANE),

    ("кран на автомобильный ход", EquipmentClass.MOBILE_CRANE),
    ("кран на пневмоколесный ход", EquipmentClass.MOBILE_CRANE),
    ("кран на гусеничный ход", EquipmentClass.MOBILE_CRANE),
    ("кран на железнодорожный ход", EquipmentClass.MOBILE_CRANE),
    ("кран на специальный шасси", EquipmentClass.MOBILE_CRANE),
    ("кран на короткобазовый шасси", EquipmentClass.MOBILE_CRANE),
    ("автокран", EquipmentClass.MOBILE_CRANE),

    # --- Составные: погрузчики ---
    ("вилочный погрузчик", EquipmentClass.FORKLIFT),
    ("автопогрузчик вилочный", EquipmentClass.FORKLIFT),
    ("погрузчик вилочный", EquipmentClass.FORKLIFT),
    ("forklift", EquipmentClass.FORKLIFT),

    ("мини погрузчик", EquipmentClass.COMPACT_LOADER),
    ("compact loader", EquipmentClass.COMPACT_LOADER),

    # --- Бетон ---
    ("автобетоносмеситель", EquipmentClass.MIXER_TRUCK),
    ("автобетононасос", EquipmentClass.CONCRETE_PUMP_TRUCK),

    # --- Земляные ---
    ("экскаватор", EquipmentClass.EXCAVATOR),
    ("excavator", EquipmentClass.EXCAVATOR),

    ("бульдозер", EquipmentClass.BULLDOZER),
    ("bulldozer", EquipmentClass.BULLDOZER),

    ("автогрейдер", EquipmentClass.GRADER),
    ("грейдер", EquipmentClass.GRADER),
    ("grader", EquipmentClass.GRADER),

    ("каток", EquipmentClass.ROLLER),
    ("roller", EquipmentClass.ROLLER),

    # --- Транспорт ---
    ("самосвал", EquipmentClass.DUMP_TRUCK),
    ("dump truck", EquipmentClass.DUMP_TRUCK),

    ("тягач седельный", EquipmentClass.CARGO_TRUCK_TRAILER),
    ("тягач", EquipmentClass.CARGO_TRUCK_TRAILER),
    ("полуприцеп", EquipmentClass.CARGO_TRUCK_TRAILER),
    ("прицеп", EquipmentClass.CARGO_TRUCK_TRAILER),

    # --- Погрузчики (после вилочных/мини) ---
    ("погрузчик", EquipmentClass.LOADER),
    ("трубоукладчик", EquipmentClass.LOADER),
    ("loader", EquipmentClass.LOADER),

    # --- Буровые / свайные ---
    ("установка свайно буровая", EquipmentClass.DRILLING_PILE_RIG),
    ("установка для устройства буронабивной сваи", EquipmentClass.DRILLING_PILE_RIG),
    ("установка буровая для бурения скважины под сваи", EquipmentClass.DRILLING_PILE_RIG),
    ("копер", EquipmentClass.DRILLING_PILE_RIG),
]


# ---------- Предрасчёт нормализованных форм ----------

_NORMALIZED_RULES: list[tuple[str, EquipmentClass]] = [
    (_normalize(pattern), cls) for pattern, cls in _RULES
]

_NORMALIZED_EXCLUDES: tuple[str, ...] = tuple(
    _normalize(pattern) for pattern in _EXCLUDE_PATTERNS
)


# ---------- Публичная функция ----------

def match_equipment_class(name: str) -> EquipmentClass | None:
    """Свободное название техники → EquipmentClass или None.

    Порядок:
    1. Нормализация (lower, ё→е, дефисы → пробел, лемматизация).
    2. Исключения (навесное оборудование, мостовые/козловые краны).
    3. Упорядоченные правила (первое совпадение выигрывает).
    """
    if not name or not name.strip():
        return None

    normalized = _normalize(name)
    if not normalized:
        return None

    for pattern in _NORMALIZED_EXCLUDES:
        if pattern in normalized:
            return None

    for pattern, cls in _NORMALIZED_RULES:
        if pattern in normalized:
            return cls

    return None