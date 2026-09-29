"""HTTP routes for project management and project analysis."""
# ruff: noqa: B008

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Response, UploadFile

from control_point.analytics import AnalyticsDashboard, AnalyticsPresenter
from control_point.api.mappers import doc_to_out, fact_to_out, project_to_out
from control_point.api.schemas import (
    FactOut,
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
from control_point.application.frame_analysis import (
    AnalysisProjectNotFoundError,
    FrameAnalysisService,
    InvalidFrameInputError,
    UploadedFrame,
)
from control_point.application.projects import ProjectService
from control_point.storage import WorkingHours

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


@project_router.get("/{project_id}/facts", response_model=list[FactOut])
def list_project_facts(project_id: int):
    """List stored frame facts with detections for dashboard traceability."""
    if ProjectService.get_project(project_id) is None:
        raise HTTPException(404, "Project not found")
    return [
        fact_to_out(fact)
        for fact_id in ProjectService.list_facts(project_id)
        if (fact := ProjectService.get_project_fact(project_id, fact_id.id)) is not None
    ]


@project_router.get("/{project_id}/facts/{fact_id}", response_model=FactOut)
def get_project_fact(project_id: int, fact_id: int):
    """Return one persisted frame fact and every detector observation on it."""
    fact = ProjectService.get_project_fact(project_id, fact_id)
    if fact is None:
        raise HTTPException(404, "Fact not found")
    return fact_to_out(fact)


@project_router.get("/{project_id}/facts/{fact_id}/image", include_in_schema=False)
def get_project_fact_image(project_id: int, fact_id: int):
    """Return the original media retained for a traceable fact."""
    image = ProjectService.get_project_fact_image(project_id, fact_id)
    if image is None:
        raise HTTPException(404, "Fact not found")
    return Response(content=image.content, media_type=image.media_type)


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
    uploaded_frames = [
        UploadedFrame(
            filename=frame.filename or "",
            content=await frame.read(),
            media_type=frame.content_type or "image/jpeg",
        )
        for frame in frames
    ]
    try:
        result = FrameAnalysisService().analyze(project_id, uploaded_frames)
    except AnalysisProjectNotFoundError as error:
        raise HTTPException(404, "Project not found") from error
    except InvalidFrameInputError as error:
        raise HTTPException(422, str(error)) from error
    return AnalyticsPresenter().present(result)
