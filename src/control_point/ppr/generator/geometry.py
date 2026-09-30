"""Calculate deterministic site geometry used to scale normative PPR quantities."""

from pydantic import BaseModel, ConfigDict, Field


class ObjectProfile(BaseModel):
    """Site and building dimensions used to derive normative scaling metrics."""

    model_config = ConfigDict(extra="forbid")

    # Site
    site_length_m: float = Field(gt=0, description="Длина участка, м", default=100)
    site_width_m: float = Field(gt=0, description="Ширина участка, м", default=80)

    # Building footprint
    building_length_m: float = Field(gt=0, description="Длина здания, м", default=60)
    building_width_m: float = Field(gt=0, description="Ширина здания, м", default=40)
    floors: int = Field(ge=1, description="Этажность", default=1)

    # Optional profile values with defaults
    floor_height_m: float = Field(default=3.0, gt=0, description="Высота этажа, м")
    pit_depth_m: float = Field(default=0.0, ge=0, description="Глубина котлована, м")

    # Default structural thicknesses
    wall_thickness_m: float = Field(default=0.51, gt=0)
    slab_thickness_m: float = Field(default=0.2, gt=0)
    foundation_slab_thickness_m: float = Field(default=0.4, gt=0)
    prep_thickness_m: float = Field(default=0.1, gt=0)
    gravel_base_thickness_m: float = Field(default=0.2, gt=0)
    sand_base_thickness_m: float = Field(default=0.15, gt=0)

    # Scaling coefficients
    pit_slope_coef: float = Field(default=1.15, ge=1.0)
    roof_slope_coef: float = Field(default=1.05, ge=1.0)


def site_area(p: ObjectProfile) -> float:
    """Return site area in square metres."""
    return p.site_length_m * p.site_width_m


def site_perimeter(p: ObjectProfile) -> float:
    """Return site perimeter in metres."""
    return 2 * (p.site_length_m + p.site_width_m)


def building_footprint_area(p: ObjectProfile) -> float:
    """Return building footprint area in square metres."""
    return p.building_length_m * p.building_width_m


def building_perimeter(p: ObjectProfile) -> float:
    """Return building perimeter in metres."""
    return 2 * (p.building_length_m + p.building_width_m)


def building_total_area(p: ObjectProfile) -> float:
    """Return total floor area in square metres."""
    return building_footprint_area(p) * p.floors


def building_height(p: ObjectProfile) -> float:
    """Return building height in metres."""
    return p.floors * p.floor_height_m


def pit_area(p: ObjectProfile) -> float:
    """Return pit floor area with the existing five-percent support allowance."""
    return building_footprint_area(p) * 1.05


def pit_volume(p: ObjectProfile) -> float:
    """Return excavation pit volume in cubic metres."""
    return pit_area(p) * p.pit_depth_m * p.pit_slope_coef


def excavation_volume(p: ObjectProfile) -> float:
    """Return earthworks excavation volume in cubic metres."""
    return pit_volume(p)


def backfill_volume(p: ObjectProfile) -> float:
    """Return backfill volume in cubic metres."""
    underground = building_footprint_area(p) * p.pit_depth_m
    return max(0.0, pit_volume(p) - underground)


def grading_area(p: ObjectProfile) -> float:
    """Return grading area in square metres."""
    return pit_area(p)


def compaction_volume(p: ObjectProfile) -> float:
    """Return compaction volume in cubic metres."""
    return backfill_volume(p) + pit_area(p) * 0.3


def foundation_slab_volume(p: ObjectProfile) -> float:
    """Return foundation slab volume in cubic metres."""
    return building_footprint_area(p) * p.foundation_slab_thickness_m


def concrete_prep_volume(p: ObjectProfile) -> float:
    """Return concrete preparation volume in cubic metres."""
    return building_footprint_area(p) * p.prep_thickness_m


def gravel_base_volume(p: ObjectProfile) -> float:
    """Return gravel base volume in cubic metres."""
    return building_footprint_area(p) * p.gravel_base_thickness_m


def sand_base_volume(p: ObjectProfile) -> float:
    """Return sand base volume in cubic metres."""
    return building_footprint_area(p) * p.sand_base_thickness_m


def floor_slab_volume(p: ObjectProfile) -> float:
    """Return total floor-slab volume in cubic metres."""
    return building_footprint_area(p) * p.slab_thickness_m * p.floors


def wall_area(p: ObjectProfile) -> float:
    """Return facade wall area in square metres."""
    return building_perimeter(p) * p.floor_height_m * p.floors


def masonry_volume(p: ObjectProfile) -> float:
    """Return masonry volume in cubic metres."""
    return wall_area(p) * p.wall_thickness_m


def roof_area(p: ObjectProfile) -> float:
    """Return roof area in square metres."""
    return building_footprint_area(p) * p.roof_slope_coef


def landscaping_area(p: ObjectProfile) -> float:
    """Return the open site area outside the building footprint in square metres.

    Used as a lower-anchor scale for site-wide works (landscaping, planting,
    paving) that have no dedicated geometry input of their own.
    """
    return max(0.0, site_area(p) - building_footprint_area(p))


def compute_all(p: ObjectProfile) -> dict[str, float]:
    """Return all geometry metrics available for normative scaling."""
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
        "landscaping_area": landscaping_area(p),
    }
