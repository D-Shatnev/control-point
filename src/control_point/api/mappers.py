"""Domain models to API schemas conversion."""

from __future__ import annotations

import json

from control_point.api.schemas import (
    FactDetectionOut,
    FactOut,
    ObjectProfile,
    ProjectDocumentOut,
    ProjectOperationOut,
    ProjectOut,
    SourceAssetOut,
    WorkingHoursSchema,
)
from control_point.application.projects import ProjectService
from control_point.ppr.manager.ppr_manager import PPRManager
from control_point.storage import FactWithDetections, Project, ProjectDocument, ProjectOperation, SourceAsset


def project_to_out(project: Project) -> ProjectOut:
    """Build a ProjectOut schema from a domain Project model."""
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
    """Build a ProjectDocumentOut schema from a domain ProjectDocument model."""
    jobs = [PPRManager.dict_to_job(j) for j in json.loads(doc.jobs)] if doc.jobs else []
    return ProjectDocumentOut(
        id=doc.id,
        project_id=doc.project_id,
        name=doc.name,
        document_type=doc.document_type,
        jobs=jobs,
    )


def source_asset_to_out(asset: SourceAsset) -> SourceAssetOut:
    """Build the public representation of a retained project input."""
    return SourceAssetOut(
        id=asset.id,
        project_id=asset.project_id,
        document_id=asset.document_id,
        kind=asset.kind.value,
        filename=asset.filename,
        media_type=asset.media_type,
        created_at=asset.created_at,
        download_url=f"/api/projects/{asset.project_id}/source-assets/{asset.id}/download",
    )


def operation_to_out(operation: ProjectOperation) -> ProjectOperationOut:
    """Build the public durable-status representation of a project operation."""
    return ProjectOperationOut(
        id=operation.id,
        project_id=operation.project_id,
        document_id=operation.document_id,
        kind=operation.kind.value,
        status=operation.status.value,
        message=operation.message,
        created_at=operation.created_at,
        started_at=operation.started_at,
        finished_at=operation.finished_at,
    )


def fact_to_out(fact_with_detections: FactWithDetections) -> FactOut:
    """Build a traceable API representation of one persisted media fact."""
    fact = fact_with_detections.fact
    return FactOut(
        id=fact.id,
        project_id=fact.project_id,
        captured_at=fact.captured_at,
        detections=[
            FactDetectionOut(
                id=detection.id,
                equipment_name=detection.equipment_name,
                bbox=detection.bbox,
            )
            for detection in fact_with_detections.detections
        ],
        image_url=f"/api/projects/{fact.project_id}/facts/{fact.id}/image",
    )
