"""HTTP routes for project management and project analysis."""
# ruff: noqa: B008

from __future__ import annotations

import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile

from control_point.analytics import AnalyticsDashboard, AnalyticsPresenter
from control_point.api.mappers import doc_to_out, project_to_out
from control_point.api.schemas import (
    ObjectProfile,
    ProjectCreate,
    ProjectDocumentOut,
    ProjectDocumentUpdate,
    ProjectOut,
    ProjectUpdate,
)
from control_point.application.analytics import AnalyticsService
from control_point.application.media import decode_image, get_detector, parse_captured_at
from control_point.application.projects import ProjectService
from control_point.constants import get_input_data_dir
from control_point.ppr.extractor import PPRExtractor
from control_point.ppr.generator import PPRGenerator
from control_point.storage import FactDetectionInput, WorkingHours
from control_point.vlm import get_client

project_router = APIRouter(prefix="/api/projects", tags=["projects"])


def _working_hours(payload: ProjectCreate | ProjectUpdate) -> WorkingHours | None:
    """Convert the optional HTTP working-hours schema to its storage value object."""
    if payload.working_hours is None:
        return None
    return WorkingHours(start=payload.working_hours.start, end=payload.working_hours.end)


# ---------- projects ----------


@project_router.get("/", response_model=list[ProjectOut])
def list_projects():
    """List every project."""
    projects = ProjectService.list_projects()
    return [project_to_out(p) for p in projects]


@project_router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int):
    """Return one project by identifier."""
    project = ProjectService.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project_to_out(project)


@project_router.post("/", response_model=ProjectOut, status_code=201)
def create_project(payload: ProjectCreate):
    """Create a project."""
    project = ProjectService.create_project(
        name=payload.name,
        address=payload.address,
        working_hours=_working_hours(payload) or WorkingHours(),
        timezone=payload.timezone,
        profile=payload.profile,
    )
    return project_to_out(project)


@project_router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, payload: ProjectUpdate):
    """Partially update a project."""
    project = ProjectService.update_project(
        project_id,
        name=payload.name,
        address=payload.address,
        working_hours=_working_hours(payload),
    )
    if not project:
        raise HTTPException(404, "Project not found")
    return project_to_out(project)


@project_router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int):
    """Delete a project."""
    if not ProjectService.delete_project(project_id):
        raise HTTPException(404, "Project not found")


# ---------- documents ----------


@project_router.get("/{project_id}/document", response_model=ProjectDocumentOut)
def get_project_document(project_id: int):
    """Return the source document attached to a project."""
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
    """Upload source files and create a project document from them."""
    project = ProjectService.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")

    if ProjectService.get_project_document(project_id):
        raise HTTPException(409, "Document for this project already exists")

    if calendar_file is None and ppr_file is None:
        raise HTTPException(422, "Provide either calendar_file or ppr_file")

    if frames and calendar_file is None:
        raise HTTPException(422, "frames are allowed only with calendar_file")

    frames = [f for f in (frames or []) if f and f.filename]

    directory_to_save = get_input_data_dir() / "projects" / str(project.id)
    directory_to_save.mkdir(parents=True, exist_ok=True)

    if ppr_file:
        file_path = directory_to_save / f"{uuid.uuid4()}.pdf"
        file_path.write_bytes(await ppr_file.read())

        extractor = PPRExtractor()
        ppr = await extractor.parse_ppr(file_path)
        if not ppr:
            raise HTTPException(500, "Unable to extract a PPR from the PDF")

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
        raise HTTPException(500, "Unable to generate a PPR from the CSV")

    doc = ProjectService.create_project_document(project.id, ppr)
    ProjectService.add_context_info_to_project(project.id, site_context)
    return doc_to_out(doc)


@project_router.patch("/{project_id}/document", response_model=ProjectDocumentOut)
def update_document(project_id: int, payload: ProjectDocumentUpdate):
    """Replace the jobs stored in a project document."""
    doc = ProjectService.update_project_document(project_id, payload.jobs)
    if not doc:
        raise HTTPException(404, "Project document not found")
    return doc_to_out(doc)


# ---------- profile ----------


@project_router.get("/{project_id}/profile", response_model=ObjectProfile | None)
def get_profile(project_id: int):
    """Return the stored construction-object profile."""
    project = ProjectService.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return ObjectProfile.model_validate_json(project.context_json)


@project_router.put("/{project_id}/profile", response_model=ProjectOut)
def put_profile(project_id: int, payload: ObjectProfile):
    """Replace the construction-object profile."""
    project = ProjectService.update_project_profile(project_id, payload)
    if not project:
        raise HTTPException(404, "Project not found")
    return project_to_out(project)


# ---------- analysis ----------


@project_router.get("/{project_id}/analytics", response_model=AnalyticsDashboard)
def get_project_analytics(project_id: int):
    """Return the current analytics dashboard without uploading new frames."""
    if ProjectService.get_project(project_id) is None:
        raise HTTPException(404, "Project not found")

    result = AnalyticsService.analyze(project_id)
    return AnalyticsPresenter().present(result)


@project_router.post("/{project_id}/analyze", response_model=AnalyticsDashboard)
async def analyze_project(
    project_id: int,
    frames: list[UploadFile] = File(...),
):
    """Store uploaded frames as facts and return the analysis dashboard."""
    project = ProjectService.get_project(project_id)
    if project is None:
        raise HTTPException(404, "Project not found")

    if not frames:
        raise HTTPException(422, "Provide at least one frame")

    detector = get_detector()

    for frame in frames:
        if not frame.filename:
            continue

        captured_at = parse_captured_at(frame.filename, project.timezone)
        if captured_at is None:
            raise HTTPException(422, f"Unable to extract a timestamp from {frame.filename!r}")

        content = await frame.read()
        media_type = frame.content_type or "image/jpeg"

        try:
            image_array = decode_image(content)
        except ValueError as error:
            raise HTTPException(422, f"Unable to decode {frame.filename!r}: {error}") from error

        raw = detector.detect(image_array)
        detections = [FactDetectionInput(equipment_name=det.class_name, bbox=det.bbox) for det in raw]

        ProjectService.create_fact(project_id, captured_at, content, media_type, detections)

    result = AnalyticsService.analyze(project_id)
    return AnalyticsPresenter().present(result)
