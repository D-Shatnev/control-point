# server/routers/analysis.py

import shutil
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from server.database import get_db
from server.models.db import Site, PPRRecord
from server.models.schemas import AnalysisResultOut
from server.services.analysis_service import analyze_frames

router = APIRouter(prefix="/api/sites/{site_id}/analysis", tags=["analysis"])

UPLOAD_DIR = Path("data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@router.post("/frames", response_model=AnalysisResultOut)
async def analyze_new_frames(
    site_id: str,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(404, "Site not found")

    record = db.query(PPRRecord).filter(PPRRecord.site_id == site_id).first()
    if not record or not record.jobs_json:
        raise HTTPException(400, "PPR not initialized for this site")

    frame_paths: list[Path] = []
    for file in files:
        dest = UPLOAD_DIR / f"{site_id}_analysis_{uuid.uuid4()}_{file.filename}"
        with dest.open("wb") as f:
            shutil.copyfileobj(file.file, f)
        frame_paths.append(dest)

    statuses = analyze_frames(record, frame_paths)

    return AnalysisResultOut(
        site_id=site_id,
        analyzed_at=datetime.utcnow(),
        statuses=[
            AnalysisStatusOut(
                job_name=s.job_name,
                task_name=s.task_name,
                planned_start=s.planned_start,
                planned_stop=s.planned_stop,
                status=s.status,
                comment=s.comment,
            )
            for s in statuses
        ],
    )