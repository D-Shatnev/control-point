# geometry.py
"""
Расчёт базовой геометрии объекта.

ПРОФИЛЬ ОБЪЕКТА:
    Минимальный набор параметров, который оператор вводит вручную:
        - site_length_m, site_width_m       — размеры участка;
        - building_length_m, building_width_m — размеры здания;
        - floors                              — этажность;
        - pit_depth_m                         — глубина котлована (опционально).

    Остальные параметры (толщины, коэффициенты) — со значениями по умолчанию.
    Оператор может их переопределить.

ЧТО СЧИТАЕТСЯ:
    Только базовая геометрия: площади, объёмы, периметры.
    Специфичные параметры (шаг свай, шаг колонн, диаметры) — не считаются.
"""

from math import ceil

from pydantic import BaseModel, Field, ConfigDict


# ============================================================
# Профиль объекта
# ============================================================

class ObjectProfile(BaseModel):
    """Параметры объекта для расчёта геометрии."""

    model_config = ConfigDict(extra="forbid")

    # --- Участок ---
    site_length_m: float = Field(gt=0, description="Длина участка, м")
    site_width_m: float = Field(gt=0, description="Ширина участка, м")

    # --- Здание (пятно застройки) ---
    building_length_m: float = Field(gt=0, description="Длина здания, м")
    building_width_m: float = Field(gt=0, description="Ширина здания, м")
    floors: int = Field(ge=1, description="Этажность")

    # --- Опциональные (с дефолтами) ---
    floor_height_m: float = Field(default=3.0, gt=0, description="Высота этажа, м")
    pit_depth_m: float = Field(default=0.0, ge=0, description="Глубина котлована, м")

    # --- Толщины конструкций (дефолты) ---
    wall_thickness_m: float = Field(default=0.51, gt=0)
    slab_thickness_m: float = Field(default=0.2, gt=0)
    foundation_slab_thickness_m: float = Field(default=0.4, gt=0)
    prep_thickness_m: float = Field(default=0.1, gt=0)
    gravel_base_thickness_m: float = Field(default=0.2, gt=0)
    sand_base_thickness_m: float = Field(default=0.15, gt=0)

    # --- Коэффициенты ---
    pit_slope_coef: float = Field(default=1.15, ge=1.0)
    roof_slope_coef: float = Field(default=1.05, ge=1.0)


# ============================================================
# Участок
# ============================================================

def site_area(p: ObjectProfile) -> float:
    """Площадь участка, м²."""
    return p.site_length_m * p.site_width_m


def site_perimeter(p: ObjectProfile) -> float:
    """Периметр участка, м."""
    return 2 * (p.site_length_m + p.site_width_m)


# ============================================================
# Здание
# ============================================================

def building_footprint_area(p: ObjectProfile) -> float:
    """Площадь пятна застройки, м²."""
    return p.building_length_m * p.building_width_m


def building_perimeter(p: ObjectProfile) -> float:
    """Периметр здания, м."""
    return 2 * (p.building_length_m + p.building_width_m)


def building_total_area(p: ObjectProfile) -> float:
    """Суммарная площадь этажей, м²."""
    return building_footprint_area(p) * p.floors


def building_height(p: ObjectProfile) -> float:
    """Высота здания, м."""
    return p.floors * p.floor_height_m


# ============================================================
# Котлован
# ============================================================

def pit_area(p: ObjectProfile) -> float:
    """Площадь дна котлована, м² (с запасом 5% на крепление)."""
    return building_footprint_area(p) * 1.05


def pit_volume(p: ObjectProfile) -> float:
    """Объём котлована, м³."""
    return pit_area(p) * p.pit_depth_m * p.pit_slope_coef


# ============================================================
# Земляные работы
# ============================================================

def excavation_volume(p: ObjectProfile) -> float:
    """Объём разработки грунта, м³."""
    return pit_volume(p)


def backfill_volume(p: ObjectProfile) -> float:
    """Объём обратной засыпки, м³."""
    underground = building_footprint_area(p) * p.pit_depth_m
    return max(0.0, pit_volume(p) - underground)


def grading_area(p: ObjectProfile) -> float:
    """Площадь планировки, м²."""
    return pit_area(p)


def compaction_volume(p: ObjectProfile) -> float:
    """Объём уплотнения, м³."""
    return backfill_volume(p) + pit_area(p) * 0.3


# ============================================================
# Фундамент
# ============================================================

def foundation_slab_volume(p: ObjectProfile) -> float:
    """Объём фундаментной плиты, м³."""
    return building_footprint_area(p) * p.foundation_slab_thickness_m


def concrete_prep_volume(p: ObjectProfile) -> float:
    """Объём бетонной подготовки, м³."""
    return building_footprint_area(p) * p.prep_thickness_m


def gravel_base_volume(p: ObjectProfile) -> float:
    """Объём щебёночного основания, м³."""
    return building_footprint_area(p) * p.gravel_base_thickness_m


def sand_base_volume(p: ObjectProfile) -> float:
    """Объём песчаного основания, м³."""
    return building_footprint_area(p) * p.sand_base_thickness_m


# ============================================================
# Монолит
# ============================================================

def floor_slab_volume(p: ObjectProfile) -> float:
    """Объём монолитных перекрытий, м³."""
    return building_footprint_area(p) * p.slab_thickness_m * p.floors


# ============================================================
# Стены
# ============================================================

def wall_area(p: ObjectProfile) -> float:
    """Площадь стен по фасаду, м²."""
    return building_perimeter(p) * p.floor_height_m * p.floors


def masonry_volume(p: ObjectProfile) -> float:
    """Объём кладки, м³."""
    return wall_area(p) * p.wall_thickness_m


# ============================================================
# Кровля
# ============================================================

def roof_area(p: ObjectProfile) -> float:
    """Площадь кровли, м²."""
    return building_footprint_area(p) * p.roof_slope_coef


# ============================================================
# Агрегатор
# ============================================================

def compute_all(p: ObjectProfile) -> dict[str, float]:
    """Считает все метрики и возвращает словарь."""
    return {
        "site_area": site_area(p),
        "site_perimeter": site_perimeter(p),
        "building_footprint_area": building_footprint_area(p),
        "building_perimeter": building_perimeter(p),
        "building_total_area": building_total_area(p),
        "building_height": building_height(p),
        "pit_area": pit_area(p),
        "pit_volume": pit_volume(p),
        "excavation_volume": excavation_volume(p),
        "backfill_volume": backfill_volume(p),
        "grading_area": grading_area(p),
        "compaction_volume": compaction_volume(p),
        "foundation_slab_volume": foundation_slab_volume(p),
        "concrete_prep_volume": concrete_prep_volume(p),
        "gravel_base_volume": gravel_base_volume(p),
        "sand_base_volume": sand_base_volume(p),
        "floor_slab_volume": floor_slab_volume(p),
        "wall_area": wall_area(p),
        "masonry_volume": masonry_volume(p),
        "roof_area": roof_area(p),
    }


# ============================================================
# Пример
# ============================================================

if __name__ == "__main__":
    profile = ObjectProfile(
        site_length_m=150,
        site_width_m=100,
        building_length_m=80,
        building_width_m=40,
        floors=5,
        pit_depth_m=6.0,
    )

    for key, value in compute_all(profile).items():
        print(f"  {key}: {value:.2f}")