# server/services/ppr_service.py

import os
from datetime import datetime
from pathlib import Path

from server.models.db import PPRRecord, Site
#from ppr.extractor.agent import parse_ppr
from control_point.ppr.generator.generator import PPRGenerator
from control_point.ppr.generator.geometry import ObjectProfile
from control_point.ppr.manager.ppr_manager import PPRManager
from control_point.ppr.models import PPR
from control_point.vlm import get_client


async def initialize_ppr_for_record(record: PPRRecord, db) -> None:
    """
    Инициализирует PPRRecord:
        - PDF → parse_ppr;
        - CSV (+ кадры) → PPRGenerator.generate.

    Если есть кадры — сначала получаем ObjectProfile через VLM,
    сохраняем в Site, потом передаём в generate.
    """
    site = db.query(Site).filter(Site.id == record.site_id).first()

    # --- 1. Готовим site_context ---
    site_context: ObjectProfile | None = None

    if record.calendar_file_path and record.frames_paths:
        # VLM по кадрам
        vlm = get_client()
        generator = PPRGenerator(vlm)
        site_context = generator.analyze_site(record.frames_paths)

        # Сохраняем профиль в Site
        if site and site_context:
            site.profile_json = site_context.model_dump()
            site.profile_source = "vlm" if site.profile_source != "manual" else "mixed"
            site.profile_ready = True

    # --- 2. Генерируем ППР ---
    if record.ppr_file_path:
        #ppr = await _load_from_pdf(record.ppr_file_path)
        pass
    elif record.calendar_file_path:
        vlm = get_client()
        generator = PPRGenerator(vlm)
        ppr = generator.generate(
            csv_path=record.calendar_file_path,
            site_context=site_context,
        )
        ppr.name = site.name
        ppr.object_name = site.name
        
    else:
        raise ValueError("No PPR file and no calendar file")

    if ppr is None:
        raise RuntimeError("Не удалось собрать ППР")

    # --- 3. Сериализация ---
    data = PPRManager.ppr_to_dict(ppr)
    record.jobs_json = data.get("jobs", [])
    record.name = ppr.name or record.name or "ППР"
    record.document_type = data.get("document_type")
    record.object_name = ppr.object_name

    if record.object_type is None and data.get("object_type"):
        record.object_type = data["object_type"]

    record.start_datetime = data.get("start_datetime")
    record.stop_datetime = data.get("stop_datetime")
    record.updated_at = datetime.now()