import uuid

from fastapi import APIRouter, Depends, HTTPException, File, UploadFile
from control_point.storage.database import Database, get_db
from control_point.web_interface.services import ProjectService
from control_point.web_interface.api.schemas import (
    ProjectOut, ProjectCreate, ProjectUpdate, ObjectProfile, ProjectDocumentUpdate, ProjectDocumentOut
)
from control_point.web_interface.api.mappers import project_to_out, doc_to_out
from control_point.ppr.generator import PPRGenerator
from control_point.ppr.extractor import PPRExtractor
from control_point.constants import get_input_data_dir

from control_point.vlm import get_client

project_router = APIRouter(prefix="/api/projects", tags=["projects"])

@project_router.get("/", response_model=list[ProjectOut])
def list_projects(db: Database = Depends(get_db)):
    """Список всех проектов."""
    projects = ProjectService.list_projects(db)
    return [project_to_out(db, p) for p in projects]


@project_router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Database = Depends(get_db)):
    """Получить проект по id."""
    project = ProjectService.get_project(db, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project_to_out(db, project)


@project_router.post("/", response_model=ProjectOut, status_code=201)
def create_project(payload: ProjectCreate, db: Database = Depends(get_db)):
    """Создать проект"""
    project = ProjectService.create_project(db, payload)
    return project_to_out(db, project)

@project_router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int,
    payload: ProjectUpdate,
    db: Database = Depends(get_db),
):
    """Частичное обновление данных проекта."""
    project = ProjectService.update_project(db, project_id, payload)
    if not project:
        raise HTTPException(404, "Project not found")
    return project_to_out(db, project)

@project_router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, db: Database = Depends(get_db)):
    """Удалить проект."""
    deleted = ProjectService.delete_project(db, project_id)
    if not deleted:
        raise HTTPException(404, "Project not found")

@project_router.get("/{project_id}/document", response_model=ProjectDocumentOut)
def get_project_document(project_id: int, db: Database = Depends(get_db)):
    """Получить документ проекта."""
    doc = ProjectService.get_project_document(db, project_id)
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
    db: Database = Depends(get_db),
):
    """Загрузить файлы для считывания календарного плана"""
    project = ProjectService.get_project(db, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    existing = ProjectService.get_project_document(db, project_id)
    if existing:
        raise HTTPException(409, "Document for this project already exists")

    if calendar_file is None and ppr_file is None:
        raise HTTPException(422, "Нужен calendar_file или ppr_file")

    if frames and calendar_file is None:
        raise HTTPException(422, "frames допустимы только с calendar_file")

    frames = [f for f in (frames or []) if f and f.filename]

    directory_to_save = get_input_data_dir() / "projects" / str(project.id)
    directory_to_save.mkdir(parents=True, exist_ok=True)

    if ppr_file:
        file_path = directory_to_save / f"{uuid.uuid4()}.pdf"
        content = await ppr_file.read()
        file_path.write_bytes(content)

        extractor = PPRExtractor()
        ppr = await extractor.parse_ppr(file_path)

        if not ppr:
            raise HTTPException(500, "Не удалось извлечь ППР из PDF")

        doc = ProjectService.create_project_document(db, project.id, ppr)
        return doc_to_out(doc)

    file_path = directory_to_save / f"{uuid.uuid4()}.csv"
    content = await calendar_file.read()
    file_path.write_bytes(content)

    ppr_generator = PPRGenerator(get_client())

    site_context = None
    if frames:
        site_context = ppr_generator.analyze_site(frames)

    ppr = ppr_generator.generate(file_path, site_context)

    if not ppr:
        raise HTTPException(500, "Не удалось сгенерировать ППР из CSV")

    doc = ProjectService.create_project_document(db, project.id, ppr)
    ProjectService.add_context_info_to_project(db, project.id, site_context)
    return doc_to_out(doc)

@project_router.patch("/{project_id}/document", response_model=ProjectDocumentOut)
def update_document(
    project_id: int,
    payload: ProjectDocumentUpdate,
    db: Database = Depends(get_db),
):
    """Частичное обновление документа (только jobs)."""
    doc = ProjectService.update_project_document(db, project_id, payload)
    if not doc:
        raise HTTPException(404, "Project document not found")
    return doc_to_out(doc)

@project_router.get("/{project_id}/profile", response_model=ObjectProfile | None)
def get_profile(project_id: int, db: Database = Depends(get_db)):
    """Получить профиль объекта."""
    project = ProjectService.get_project(db, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return ObjectProfile.model_validate_json(project.context_json)

@project_router.put("/{project_id}/profile", response_model=ProjectOut)
def put_profile(
    project_id: int,
    payload: ObjectProfile,
    db: Database = Depends(get_db),
):
    """Полная замена профиля объекта оператором."""
    project = ProjectService.update_project_profile(db, project_id, payload)
    if not project:
        raise HTTPException(404, "Project not found")
    return project_to_out(db, project)
