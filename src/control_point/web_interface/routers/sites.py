# server/routers/sites.py

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from control_point.ppr.generator.geometry import ObjectProfile
from control_point.ppr import PPRManager

from server.database import get_db
from server.models.db import Site
from server.models.schemas import (
    SiteOut,
    SiteCreate,
    SiteUpdate,
    ObjectProfileUpdate,
)

router = APIRouter(prefix="/api/sites", tags=["sites"])


# ============================================================
# Утилиты
# ============================================================

def _site_to_out(site: Site) -> SiteOut:
    """
    Преобразует Site (ORM) в SiteOut (Pydantic).
    Достаёт профиль из profile_json и валидирует в ObjectProfile.
    """
    profile = None
    if site.profile_json:
        try:
            profile = ObjectProfile.model_validate(site.profile_json)
        except Exception:
            profile = None

    return SiteOut(
        id=site.id,
        name=site.name,
        address=site.address,
        description=site.description,
        created_at=site.created_at,
        has_ppr=site.ppr is not None,
        profile=profile,
        profile_source=site.profile_source or "manual",
        profile_ready=bool(site.profile_ready),
    )


def _get_site_or_404(site_id: str, db: Session) -> Site:
    """Возвращает Site по id или бросает 404."""
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(404, "Site not found")
    return site


# ============================================================
# CRUD
# ============================================================

@router.get("/", response_model=list[SiteOut])
def list_sites(db: Session = Depends(get_db)):
    """Список всех строек."""
    sites = db.query(Site).order_by(Site.created_at.desc()).all()
    return [_site_to_out(s) for s in sites]


@router.post("/", response_model=SiteOut, status_code=201)
def create_site(payload: SiteCreate, db: Session = Depends(get_db)):
    """Создать стройку."""
    site = Site(
        id=str(uuid.uuid4()),
        name=payload.name.strip(),
        address=payload.address,
        description=payload.description,
    )
    db.add(site)
    db.commit()
    db.refresh(site)
    return _site_to_out(site)


@router.get("/{site_id}", response_model=SiteOut)
def get_site(site_id: str, db: Session = Depends(get_db)):
    """Получить стройку по id."""
    site = _get_site_or_404(site_id, db)
    return _site_to_out(site)


@router.patch("/{site_id}", response_model=SiteOut)
def update_site(
    site_id: str,
    payload: SiteUpdate,
    db: Session = Depends(get_db),
):
    """Частичное обновление метаданных стройки."""
    site = _get_site_or_404(site_id, db)

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(site, field, value)

    db.commit()
    db.refresh(site)
    return _site_to_out(site)


@router.delete("/{site_id}", status_code=204)
def delete_site(site_id: str, db: Session = Depends(get_db)):
    """Удалить стройку."""
    site = _get_site_or_404(site_id, db)
    db.delete(site)
    db.commit()


# ============================================================
# Профиль объекта
# ============================================================

@router.get("/{site_id}/profile", response_model=ObjectProfile | None)
def get_profile(site_id: str, db: Session = Depends(get_db)):
    """Получить профиль объекта. None — если профиль не задан."""
    site = _get_site_or_404(site_id, db)
    if not site.profile_json:
        return None
    return ObjectProfile.model_validate(site.profile_json)


@router.put("/{site_id}/profile", response_model=SiteOut)
def put_profile(
    site_id: str,
    payload: ObjectProfile,
    db: Session = Depends(get_db),
):
    """
    Полная замена профиля объекта оператором.

    Принимает ObjectProfile целиком (все обязательные поля).
    """
    site = _get_site_or_404(site_id, db)

    site.profile_json = payload.model_dump()

    # Источник: если был vlm — стал mixed, иначе manual
    if site.profile_source == "vlm":
        site.profile_source = "mixed"
    else:
        site.profile_source = "manual"

    site.profile_ready = True
    db.commit()
    db.refresh(site)
    return _site_to_out(site)


@router.patch("/{site_id}/profile", response_model=SiteOut)
def patch_profile(
    site_id: str,
    payload: ObjectProfileUpdate,
    db: Session = Depends(get_db),
):
    """
    Частичное обновление профиля.

    После сохранения профиля — пересчитывает все Job в PPRRecord
    от норматива и сохраняет результат в jobs_json.
    """
    from control_point.ppr.generator.calculator import recalc_job
    from server.models.db import PPRRecord

    site = _get_site_or_404(site_id, db)

    current = site.profile_json or {}
    update = payload.model_dump(exclude_unset=True)
    current.update(update)

    try:
        profile = ObjectProfile.model_validate(current)
    except Exception as e:
        raise HTTPException(400, f"Invalid profile: {e}")

    site.profile_json = profile.model_dump()

    if site.profile_source == "vlm":
        site.profile_source = "mixed"
    else:
        site.profile_source = "manual"

    site.profile_ready = True

    # --- пересчёт ППР ---
    record = db.query(PPRRecord).filter(PPRRecord.site_id == site_id).first()
    if record and record.jobs_json:
        try:
            # собираем PPR из jobs_json (норматив)
            ppr = PPRManager.db_record_to_ppr(record)

            # пересчитываем каждый Job
            ppr.jobs = [recalc_job(j, profile, debug=False) for j in ppr.jobs]

            # сохраняем обратно
            record.jobs_json = [j.model_dump() for j in ppr.jobs]
            record.updated_at = datetime.now()
        except Exception as e:
            print(f"recalc error: {e}")

    db.commit()
    db.refresh(site)
    return _site_to_out(site)


# ============================================================
# VLM — анализ кадров
# ============================================================

@router.post("/{site_id}/analyze-photos", response_model=SiteOut)
def analyze_photos(site_id: str, db: Session = Depends(get_db)):
    """
    Запускает VLM по кадрам стройки.
    Заполняет профиль объекта.
    """
    site = _get_site_or_404(site_id, db)

    if not site.ppr or not site.ppr.frames_paths:
        raise HTTPException(400, "No frames uploaded for this site")

    # TODO: вызов VLM
    # from server.services.vlm_service import analyze_site_photos
    # try:
    #     profile = analyze_site_photos(site.ppr.frames_paths)
    # except Exception as e:
    #     raise HTTPException(500, f"VLM analysis failed: {e}")
    #
    # site.profile_json = profile.model_dump()
    # site.profile_source = "vlm" if site.profile_source == "manual" else "mixed"
    # site.profile_ready = True
    # db.commit()
    # db.refresh(site)
    # return _site_to_out(site)

    raise HTTPException(501, "VLM analysis not implemented yet")