# server/services/analysis_service.py

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from server.models.db import PPRRecord

@dataclass
class AnalysisStatus:
    """Локальный dataclass для результата анализа."""
    job_name: str
    task_name: str | None
    planned_start: datetime | None
    planned_stop: datetime | None
    status: str
    comment: str | None = None


def analyze_frames(record: PPRRecord, frame_paths: list[Path]) -> list[AnalysisStatus]:
    """
    Анализирует кадры и возвращает статусы по каждому Job.

    Сейчас: сравнение текущей даты с плановыми сроками Job.
    В будущем: сюда добавится VLM-анализ кадров.
    """
    statuses: list[AnalysisStatus] = []
    now = datetime.utcnow()

    for job in record.jobs_json or []:
        start = _parse_dt(job.get("start_datetime"))
        stop = _parse_dt(job.get("stop_datetime"))

        if start is None or stop is None:
            status = "unknown"
            comment = "Сроки не заданы"
        elif now < start:
            status = "not_started"
            comment = f"Начнётся {start.date()}"
        elif start <= now <= stop:
            status = "on_track"
            comment = f"Идёт до {stop.date()}"
        else:
            status = "behind"
            comment = f"Должно было закончиться {stop.date()}"

        statuses.append(AnalysisStatus(
            job_name=job["name"],
            task_name=None,
            planned_start=start,
            planned_stop=stop,
            status=status,
            comment=comment,
        ))

    return statuses


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)