"""HTTP-роутер проектов."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile

from control_point.analytics import AnalyticsPipeline, AnalyticsPresenter
from control_point.storage import FactDetectionInput
from control_point.constants import INPUT_DATA_DIR
from control_point.ppr.extractor import PPRExtractor
from control_point.ppr.generator import PPRGenerator
from control_point.vlm import get_client
from control_point.web_interface.api.mappers import doc_to_out, project_to_out
from control_point.web_interface.api.schemas import (
    AnalyticsDashboard,
    ObjectProfile,
    ProjectCreate,
    ProjectDocumentOut,
    ProjectDocumentUpdate,
    ProjectOut,
    ProjectUpdate,
)
from control_point.web_interface.services import ProjectService
from control_point.web_interface.services.analytics_service import AnalyticsService
from control_point.web_interface.services.captured_at_parser import parse_captured_at
from control_point.web_interface.services.detector import get_detector
from control_point.web_interface.services.image_decoder import decode_image


project_router = APIRouter(prefix="/api/projects", tags=["projects"])


# ---------- projects ----------

@project_router.get("/", response_model=list[ProjectOut])
def list_projects():
    """Список всех проектов."""
    projects = ProjectService.list_projects()
    return [project_to_out(p) for p in projects]


@project_router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int):
    """Получить проект по id."""
    project = ProjectService.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project_to_out(project)


@project_router.post("/", response_model=ProjectOut, status_code=201)
def create_project(payload: ProjectCreate):
    """Создать проект."""
    project = ProjectService.create_project(payload)
    return project_to_out(project)


@project_router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, payload: ProjectUpdate):
    """Частичное обновление данных проекта."""
    project = ProjectService.update_project(project_id, payload)
    if not project:
        raise HTTPException(404, "Project not found")
    return project_to_out(project)


@project_router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int):
    """Удалить проект."""
    if not ProjectService.delete_project(project_id):
        raise HTTPException(404, "Project not found")


# ---------- document ----------

@project_router.get("/{project_id}/document", response_model=ProjectDocumentOut)
def get_project_document(project_id: int):
    """Получить документ проекта."""
    doc = ProjectService.get_project_document(project_id)
    if not doc:
        raise HTTPException(404, "Project document not found")
    return doc_to_out(doc)


@project_router.post(
    "/{project_id}/document",
    response_model=ProjectDocumentOut,
    status_code=201,
)
async def create_project_document(
    project_id: int,
    calendar_file: UploadFile | None = File(None),
    ppr_file: UploadFile | None = File(None),
    frames: list[UploadFile] | None = File(None),
):
    """Загрузить файлы для считывания календарного плана."""
    project = ProjectService.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")

    if ProjectService.get_project_document(project_id):
        raise HTTPException(409, "Document for this project already exists")

    if calendar_file is None and ppr_file is None:
        raise HTTPException(422, "Нужен calendar_file или ppr_file")

    if frames and calendar_file is None:
        raise HTTPException(422, "frames допустимы только с calendar_file")

    frames = [f for f in (frames or []) if f and f.filename]

    directory_to_save = INPUT_DATA_DIR / "projects" / str(project.id)
    directory_to_save.mkdir(parents=True, exist_ok=True)

    if ppr_file:
        file_path = directory_to_save / f"{uuid.uuid4()}.pdf"
        file_path.write_bytes(await ppr_file.read())

        extractor = PPRExtractor()
        ppr = await extractor.parse_ppr(file_path)
        if not ppr:
            raise HTTPException(500, "Не удалось извлечь ППР из PDF")

        doc = ProjectService.create_project_document(project.id, ppr)
        return doc_to_out(doc)

    file_path = directory_to_save / f"{uuid.uuid4()}.csv"
    file_path.write_bytes(await calendar_file.read())

    ppr_generator = PPRGenerator(get_client())

    site_context = None
    if frames:
        frame_paths = []
        for frame in frames:
            frame_path = directory_to_save / f"frame_{uuid.uuid4()}_{frame.filename}"
            frame_path.write_bytes(await frame.read())
            frame_paths.append(frame_path)
        site_context = ppr_generator.analyze_site(frame_paths)

    ppr = ppr_generator.generate(file_path, site_context)
    if not ppr:
        raise HTTPException(500, "Не удалось сгенерировать ППР из CSV")

    doc = ProjectService.create_project_document(project.id, ppr)
    ProjectService.add_context_info_to_project(project.id, site_context)
    return doc_to_out(doc)


@project_router.patch("/{project_id}/document", response_model=ProjectDocumentOut)
def update_document(project_id: int, payload: ProjectDocumentUpdate):
    """Частичное обновление документа (только jobs)."""
    doc = ProjectService.update_project_document(project_id, payload)
    if not doc:
        raise HTTPException(404, "Project document not found")
    return doc_to_out(doc)


# ---------- profile ----------

@project_router.get("/{project_id}/profile", response_model=ObjectProfile | None)
def get_profile(project_id: int):
    """Получить профиль объекта."""
    project = ProjectService.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return ObjectProfile.model_validate_json(project.context_json)


@project_router.put("/{project_id}/profile", response_model=ProjectOut)
def put_profile(project_id: int, payload: ObjectProfile):
    """Полная замена профиля объекта оператором."""
    project = ProjectService.update_project_profile(project_id, payload)
    if not project:
        raise HTTPException(404, "Project not found")
    return project_to_out(project)


# ---------- analyze ----------

@project_router.post("/{project_id}/analyze", response_model=AnalyticsDashboard)
async def analyze_project(
    project_id: int,
    frames: list[UploadFile] = File(...),
):
    """Загрузить кадры, сохранить как facts и вернуть результат анализа."""
    project = ProjectService.get_project(project_id)
    if project is None:
        raise HTTPException(404, "Project not found")

    if not frames:
        raise HTTPException(422, "Нужен хотя бы один кадр")

    detector = get_detector()

    for frame in frames:
        if not frame.filename:
            continue

        captured_at = parse_captured_at(frame.filename, project.timezone)
        if captured_at is None:
            raise HTTPException(422, f"Не удалось извлечь дату из {frame.filename!r}")

        content = await frame.read()
        media_type = frame.content_type or "image/jpeg"

        try:
            image_array = decode_image(content)
        except ValueError as error:
            raise HTTPException(422, f"Не удалось декодировать {frame.filename!r}: {error}")

        raw = detector.detect(image_array)
        detections = [
            FactDetectionInput(equipment_name=det.class_name, bbox=det.bbox)
            for det in raw
        ]

        ProjectService.create_fact(project_id, captured_at, content, media_type, detections)

    result = AnalyticsService.analyze(project_id)
    return AnalyticsPresenter().present(result)