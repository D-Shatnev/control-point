"""HTTP routes for project management and project analysis."""
# ruff: noqa: B008

from __future__ import annotations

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
from control_point.application.documents import (
    DocumentProcessingError,
    InvalidDocumentInputError,
    ProjectDocumentExistsError,
    ProjectDocumentWorkflow,
    ProjectNotFoundError,
    UploadedSource,
)
from control_point.application.media import decode_image, get_detector, parse_captured_at
from control_point.application.projects import ProjectService
from control_point.storage import FactDetectionInput, WorkingHours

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
) -> ProjectDocumentOut:
    """Upload source files and create a project document from them."""
    async def source(upload: UploadFile | None) -> UploadedSource | None:
        if upload is None:
            return None
        return UploadedSource(filename=upload.filename or "", content=await upload.read())

    uploaded_frames = []
    for frame in frames or []:
        uploaded_frame = await source(frame)
        if uploaded_frame is not None:
            uploaded_frames.append(uploaded_frame)

    workflow = ProjectDocumentWorkflow()
    try:
        document = await workflow.initialize(
            project_id,
            ppr_file=await source(ppr_file),
            calendar_file=await source(calendar_file),
            frames=uploaded_frames,
        )
    except ProjectNotFoundError as error:
        raise HTTPException(404, "Project not found") from error
    except ProjectDocumentExistsError as error:
        raise HTTPException(409, "Document for this project already exists") from error
    except InvalidDocumentInputError as error:
        raise HTTPException(422, str(error)) from error
    except DocumentProcessingError as error:
        raise HTTPException(500, str(error)) from error
    return doc_to_out(document)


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
