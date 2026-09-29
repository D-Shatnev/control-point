"""Преобразование доменных моделей в API-схемы."""

from __future__ import annotations

import json

from control_point.ppr.manager.ppr_manager import PPRManager
from control_point.storage import Project, ProjectDocument
from control_point.web_interface.api.schemas import (
    ObjectProfile,
    ProjectDocumentOut,
    ProjectOut,
    WorkingHoursSchema,
)
from control_point.web_interface.services import ProjectService


def project_to_out(project: Project) -> ProjectOut:
    """Собрать ProjectOut из доменного Project."""
    profile = ObjectProfile.model_validate_json(project.context_json)
    return ProjectOut(
        id=project.id,
        name=project.name,
        address=project.address,
        working_hours=WorkingHoursSchema(
            start=project.working_hours.start,
            end=project.working_hours.end,
        ),
        timezone=project.timezone,
        created_at=project.created_at,
        profile=profile,
        has_document=ProjectService.has_document(project.id),
    )


def doc_to_out(doc: ProjectDocument) -> ProjectDocumentOut:
    """Собрать ProjectDocumentOut из доменного ProjectDocument."""
    jobs = [PPRManager.dict_to_job(j) for j in json.loads(doc.jobs)] if doc.jobs else []
    return ProjectDocumentOut(
        id=doc.id,
        project_id=doc.project_id,
        name=doc.name,
        document_type=doc.document_type,
        jobs=jobs,
    )