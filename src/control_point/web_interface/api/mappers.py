import json

from control_point.ppr import PPRManager
from control_point.ppr.generator.geometry import ObjectProfile
from control_point.storage.database import Database
from control_point.storage.models import Project, ProjectDocument
from control_point.web_interface.api.schemas import ProjectOut, WorkingHoursSchema, ProjectDocumentOut
from control_point.web_interface.services import ProjectService


def project_to_out(db: Database, project: Project) -> ProjectOut:
    context = json.loads(project.context_json) if project.context_json else {}
    profile = ObjectProfile.model_validate(context) if context else None

    return ProjectOut(
        id=project.id,
        name=project.name,
        address=project.address,
        working_hours=WorkingHoursSchema.model_validate(project.working_hours),
        timezone=project.timezone,
        created_at=project.created_at,
        profile=profile,
        has_document=ProjectService.has_document(db, project.id),
    )

def doc_to_out(doc: ProjectDocument) -> ProjectDocumentOut:
    jobs = [PPRManager.dict_to_job(j) for j in json.loads(doc.jobs)] if doc.jobs else []

    return ProjectDocumentOut(
        id=doc.id,
        project_id=doc.project_id,
        name=doc.name,
        document_type=doc.document_type,
        jobs=jobs,
    )