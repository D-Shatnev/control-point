# ruff: noqa: RUF001, RUF002
"""Equipment classification module.

This module provides functionality to match arbitrary Russian equipment
names to predefined equipment classes using lemmatization and ordered rules.
"""

from __future__ import annotations

import unicodedata

import pymorphy3

from control_point.equipment import EquipmentClass

# ---------- Lemmatization ----------

_morph = pymorphy3.MorphAnalyzer()


def _is_cyrillic(word: str) -> bool:
    """Return True if the word contains any Cyrillic characters."""
    return any(
        "CYRILLIC" in unicodedata.name(ch, "")
        for ch in word
    )


def _lemmatize_word(word: str) -> str:
    """Convert a Russian word to its base form; leave Latin/digits unchanged."""
    if not _is_cyrillic(word):
        return word
    return _morph.parse(word)[0].normal_form


def _normalize(name: str) -> str:
    """Convert to lowercase, replace 'ё' with 'е', hyphens/underscores/commas with spaces, and lemmatize."""
    cleaned = (
        name.strip()
        .lower()
        .replace("ё", "е")
        .replace("_", " ")
        .replace("-", " ")
        .replace(",", " ")
    )
    return " ".join(_lemmatize_word(w) for w in cleaned.split())


# ---------- Exclusions ----------
# Checked BEFORE rules. If matched, return None.
# These are attachments and non-target cranes.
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


# ---------- Rules ----------
# IMPORTANT: Order dictates priority. Specific rules must come before general ones.
# Patterns are in their lemmatized form (as processed by pymorphy3).
_RULES: list[tuple[str, EquipmentClass]] = [
    # --- Compound: Backhoe Loader ---
    ("экскаватор погрузчик", EquipmentClass.BACKHOE_LOADER),
    ("backhoe loader", EquipmentClass.BACKHOE_LOADER),

    # --- Compound: Cranes ---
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

    # --- Compound: Loaders ---
    ("вилочный погрузчик", EquipmentClass.FORKLIFT),
    ("автопогрузчик вилочный", EquipmentClass.FORKLIFT),
    ("погрузчик вилочный", EquipmentClass.FORKLIFT),
    ("forklift", EquipmentClass.FORKLIFT),

    ("мини погрузчик", EquipmentClass.COMPACT_LOADER),
    ("compact loader", EquipmentClass.COMPACT_LOADER),

    # --- Concrete ---
    ("автобетоносмеситель", EquipmentClass.MIXER_TRUCK),
    ("автобетононасос", EquipmentClass.CONCRETE_PUMP_TRUCK),

    # --- Earthmoving ---
    ("экскаватор", EquipmentClass.EXCAVATOR),
    ("excavator", EquipmentClass.EXCAVATOR),

    ("бульдозер", EquipmentClass.BULLDOZER),
    ("bulldozer", EquipmentClass.BULLDOZER),

    ("автогрейдер", EquipmentClass.GRADER),
    ("грейдер", EquipmentClass.GRADER),
    ("grader", EquipmentClass.GRADER),

    ("каток", EquipmentClass.ROLLER),
    ("roller", EquipmentClass.ROLLER),

    # --- Transport ---
    ("самосвал", EquipmentClass.DUMP_TRUCK),
    ("dump truck", EquipmentClass.DUMP_TRUCK),

    ("тягач седельный", EquipmentClass.CARGO_TRUCK_TRAILER),
    ("тягач", EquipmentClass.CARGO_TRUCK_TRAILER),
    ("полуприцеп", EquipmentClass.CARGO_TRUCK_TRAILER),
    ("прицеп", EquipmentClass.CARGO_TRUCK_TRAILER),

    # --- Loaders (after forklift/compact) ---
    ("погрузчик", EquipmentClass.LOADER),
    ("трубоукладчик", EquipmentClass.LOADER),
    ("loader", EquipmentClass.LOADER),

    # --- Drilling / Piling ---
    ("установка свайно буровая", EquipmentClass.DRILLING_PILE_RIG),
    ("установка для устройства буронабивной сваи", EquipmentClass.DRILLING_PILE_RIG),
    ("установка буровая для бурения скважины под сваи", EquipmentClass.DRILLING_PILE_RIG),
    ("копер", EquipmentClass.DRILLING_PILE_RIG),
]


# ---------- Pre-calculated Normalized Forms ----------

_NORMALIZED_RULES: list[tuple[str, EquipmentClass]] = [
    (_normalize(pattern), cls) for pattern, cls in _RULES
]

_NORMALIZED_EXCLUDES: tuple[str, ...] = tuple(
    _normalize(pattern) for pattern in _EXCLUDE_PATTERNS
)


# ---------- Public Function ----------

def match_equipment_class(name: str) -> EquipmentClass | None:
    """Map an arbitrary equipment name to an EquipmentClass or return None.

    Execution order:
    1. Normalization (lowercase, 'ё' to 'е', hyphens to spaces, lemmatization).
    2. Exclusions (attachments, bridge/gantry cranes).
    3. Ordered rules (the first match wins).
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
