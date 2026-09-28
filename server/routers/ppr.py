# server/routers/ppr.py

import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from server.database import get_db
from server.models.db import Site, PPRRecord
from server.models.schemas import PPROut, PPRUpdate
from control_point.ppr.models import PPR
from control_point.ppr.manager.ppr_manager import PPRManager
from server.services.ppr_service import initialize_ppr_for_record
from fastapi.responses import FileResponse

router = APIRouter(prefix="/api/sites/{site_id}/ppr", tags=["ppr"])

UPLOAD_DIR = Path("data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _record_to_out(record: PPRRecord) -> PPROut:
    """Расширяет PPR метаданными записи."""
    ppr = PPRManager.db_record_to_ppr(record)
    return PPROut(
        **ppr.model_dump(),
        id=record.id,
        site_id=record.site_id,
        has_ppr_file=bool(record.ppr_file_path),
        has_calendar_file=bool(record.calendar_file_path),
        frames_count=len(record.frames_paths or []),
    )


def _get_or_create_record(site_id: str, db: Session) -> PPRRecord:
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(404, "Site not found")

    record = db.query(PPRRecord).filter(PPRRecord.site_id == site_id).first()
    if not record:
        record = PPRRecord(id=str(uuid.uuid4()), site_id=site_id, jobs_json=[])
        db.add(record)
        db.commit()
        db.refresh(record)
    return record


# ============================================================
# Получение / обновление
# ============================================================

@router.get("/", response_model=PPROut)
def get_ppr(site_id: str, db: Session = Depends(get_db)):
    record = _get_or_create_record(site_id, db)
    return _record_to_out(record)


@router.patch("/", response_model=PPROut)
def update_ppr(
    site_id: str,
    payload: PPRUpdate,
    db: Session = Depends(get_db),
):
    record = _get_or_create_record(site_id, db)

    data = payload.model_dump(exclude_unset=True)

    for field in ("name", "document_type", "object_name", "object_type"):
        if field in data:
            value = data[field]
            # enum → строка
            if hasattr(value, "value"):
                value = value.value
            setattr(record, field, value)

    if "start_datetime" in data:
        record.period_start = data["start_datetime"]
    if "stop_datetime" in data:
        record.period_end = data["stop_datetime"]

    if "jobs" in data and data["jobs"] is not None:
        record.jobs_json = data["jobs"]

    db.commit()
    db.refresh(record)
    return _record_to_out(record)


# ============================================================
# Загрузка файлов
# ============================================================

@router.post("/upload/ppr", response_model=PPROut)
async def upload_ppr_file(
    site_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    record = _get_or_create_record(site_id, db)

    dest = UPLOAD_DIR / f"{site_id}_ppr_{file.filename}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    record.ppr_file_path = str(dest)
    db.commit()
    db.refresh(record)
    return _record_to_out(record)


@router.post("/upload/calendar", response_model=PPROut)
async def upload_calendar_file(
    site_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    record = _get_or_create_record(site_id, db)

    dest = UPLOAD_DIR / f"{site_id}_calendar_{file.filename}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    record.calendar_file_path = str(dest)
    db.commit()
    db.refresh(record)
    return _record_to_out(record)


@router.post("/upload/frames", response_model=PPROut)
async def upload_frames(
    site_id: str,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    record = _get_or_create_record(site_id, db)
    paths = list(record.frames_paths or [])

    for file in files:
        dest = UPLOAD_DIR / f"{site_id}_frame_{uuid.uuid4()}_{file.filename}"
        with dest.open("wb") as f:
            shutil.copyfileobj(file.file, f)
        paths.append(str(dest))

    record.frames_paths = paths
    db.commit()
    db.refresh(record)
    return _record_to_out(record)


# ============================================================
# Инициализация
# ============================================================

@router.post("/initialize", response_model=PPROut)
async def initialize_ppr(site_id: str, db: Session = Depends(get_db)):
    record = _get_or_create_record(site_id, db)
    await initialize_ppr_for_record(record, db)

    db.commit()
    db.refresh(record)
    return _record_to_out(record)


@router.get("/download/ppr")
def download_ppr(site_id: str, db: Session = Depends(get_db)):
    """Скачать ППР (PDF)."""
    record = _get_or_create_record(site_id, db)
    if not record.ppr_file_path:
        raise HTTPException(404, "PPR file not uploaded")
    return FileResponse(
        record.ppr_file_path,
        media_type="application/pdf",
        filename=Path(record.ppr_file_path).name,
    )


@router.get("/download/calendar")
def download_calendar(site_id: str, db: Session = Depends(get_db)):
    """Скачать календарный план (CSV)."""
    record = _get_or_create_record(site_id, db)
    if not record.calendar_file_path:
        raise HTTPException(404, "Calendar file not uploaded")
    return FileResponse(
        record.calendar_file_path,
        media_type="text/csv",
        filename=Path(record.calendar_file_path).name,
    )