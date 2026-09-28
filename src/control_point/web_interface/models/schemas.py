# server/models/schemas.py

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from control_point.ppr.models import PPR, PPRType, ObjectType
from control_point.ppr.generator.geometry import ObjectProfile


# ============================================================
# ObjectProfile
# ============================================================

class ObjectProfileUpdate(BaseModel):
    """Частичное обновление профиля объекта оператором."""
    site_length_m: float | None = None
    site_width_m: float | None = None
    building_length_m: float | None = None
    building_width_m: float | None = None
    floors: int | None = None

    floor_height_m: float | None = None
    pit_depth_m: float | None = None

    wall_thickness_m: float | None = None
    slab_thickness_m: float | None = None
    foundation_slab_thickness_m: float | None = None
    prep_thickness_m: float | None = None
    gravel_base_thickness_m: float | None = None
    sand_base_thickness_m: float | None = None

    pit_slope_coef: float | None = None
    roof_slope_coef: float | None = None


# ============================================================
# Site
# ============================================================

class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    address: str | None = None
    description: str | None = None
    created_at: datetime
    has_ppr: bool = False

    # --- Профиль объекта ---
    profile: ObjectProfile | None = None
    profile_source: str = "manual"
    profile_ready: bool = False


class SiteCreate(BaseModel):
    name: str
    address: str | None = None
    description: str | None = None


class SiteUpdate(BaseModel):
    name: str | None = None
    address: str | None = None
    description: str | None = None


# ============================================================
# PPR
# ============================================================


class PPROut(PPR):
    id: str
    site_id: str
    has_ppr_file: bool = False
    has_calendar_file: bool = False
    frames_count: int = 0


class PPRUpdate(BaseModel):
    name: str | None = None
    document_type: PPRType | None = None
    object_name: str | None = None
    object_type: ObjectType | None = None
    start_datetime: datetime | None = None
    stop_datetime: datetime | None = None
    jobs: list | None = None


# ============================================================
# Analysis
# ============================================================

class StageStatusOut(BaseModel):
    """Статус одного этапа (Job) стройки."""
    job_name: str
    job_code: str | None = None

    # --- План (из ППР) ---
    planned_start: datetime | None = None
    planned_stop: datetime | None = None
    planned_progress: float | None = None     # 0..100

    # --- Факт (по кадрам) ---
    actual_stage: str | None = None           # что видно сейчас
    actual_progress: float | None = None      # 0..100, оценка VLM

    # --- Статус ---
    status: str                                # "ok" | "warning" | "alert" | "unknown"
    comment: str | None = None                 # обоснование

    # --- Прогноз ---
    forecast: str | None = None                # текстовый прогноз
    forecast_date: datetime | None = None      # ожидаемое завершение


class AnalysisResultOut(BaseModel):
    """Результат анализа стройки."""
    site_id: str
    analyzed_at: datetime

    # --- Общий статус ---
    overall_status: str                        # "ok" | "warning" | "alert"
    overall_progress: float | None = None      # 0..100
    summary: str | None = None                 # краткое описание

    # --- По этапам ---
    stages: list[StageStatusOut]