"""Project, document, profile, and fact application workflows."""

from __future__ import annotations

import json
from functools import lru_cache

from control_point.ppr.generator.calculator import recalculate_job
from control_point.ppr.generator.geometry import ObjectProfile
from control_point.ppr.manager.ppr_manager import PPRManager
from control_point.ppr.manager.stage_mapper import StageDraft, jobs_to_stage_drafts
from control_point.ppr.models import PPR, Job, PPRType
from control_point.storage import (
    ControlPointStorage,
    Fact,
    FactDetection,
    FactDetectionInput,
    OperationKind,
    OperationStatus,
    Project,
    ProjectDocument,
    ProjectOperation,
    SourceAsset,
    SourceAssetKind,
    StoredSourceAsset,
    WorkingHours,
)


@lru_cache(maxsize=1)
def _storage() -> ControlPointStorage:
    """Return the process-wide storage instance."""
    return ControlPointStorage()


class ProjectService:
    """Coordinate project persistence with PPR and profile transformations."""

    @staticmethod
    def list_projects() -> list[Project]:
        """List persisted projects."""
        return _storage().list_projects()

    @staticmethod
    def get_project(project_id: int) -> Project | None:
        """Return a project or ``None`` when it does not exist."""
        try:
            return _storage().get_project(project_id)
        except KeyError:
            return None

    @staticmethod
    def create_project(
        name: str,
        address: str,
        working_hours: WorkingHours,
        timezone: str,
        profile: ObjectProfile | None,
    ) -> Project:
        """Create a project from transport-independent values."""
        return _storage().create_project(
            name=name.strip(),
            address=address.strip(),
            working_hours=working_hours,
            timezone=timezone,
            context_json=profile.model_dump_json() if profile else ObjectProfile().model_dump_json(),
        )

    @staticmethod
    def update_project(
        project_id: int,
        *,
        name: str | None = None,
        address: str | None = None,
        working_hours: WorkingHours | None = None,
    ) -> Project | None:
        """Partially update project values without depending on HTTP schemas."""
        try:
            return _storage().update_project(
                project_id,
                name=name,
                address=address,
                working_hours=working_hours,
                context_json=None,
            )
        except KeyError:
            return None

    @staticmethod
    def delete_project(project_id: int) -> bool:
        """Delete a project and report whether it existed."""
        try:
            _storage().delete_project(project_id)
            return True
        except KeyError:
            return False

    @staticmethod
    def has_document(project_id: int) -> bool:
        """Return whether a project has an associated source document."""
        return _storage().has_project_document(project_id)

    # ---------- document ----------

    @staticmethod
    def get_project_document(project_id: int) -> ProjectDocument | None:
        """Return the project document when it exists."""
        return _storage().get_project_document(project_id)

    @staticmethod
    def create_project_document(project_id: int, ppr: PPR) -> ProjectDocument:
        """Persist a generated or extracted PPR and its stage drafts."""
        jobs_json = json.dumps([PPRManager.job_to_dict(j) for j in ppr.jobs])
        doc_type = ppr.document_type.value if hasattr(ppr.document_type, "value") else str(ppr.document_type)
        drafts = jobs_to_stage_drafts(ppr.jobs)
        return _storage().create_project_document_with_stages(
            project_id=project_id,
            name=ppr.name,
            document_type=doc_type,
            jobs=jobs_json,
            drafts=drafts,
        )

    @staticmethod
    def update_project_document(project_id: int, jobs: list[Job]) -> ProjectDocument | None:
        """Replace document jobs and synchronize its derived stage drafts."""
        jobs_json = json.dumps([PPRManager.job_to_dict(job) for job in jobs])
        drafts = jobs_to_stage_drafts(jobs)
        return _storage().update_project_document_with_stages(
            project_id=project_id,
            jobs=jobs_json,
            drafts=drafts,
        )

    # ---------- source assets and operations ----------

    @staticmethod
    def create_source_asset(
        project_id: int,
        *,
        kind: SourceAssetKind,
        filename: str,
        media_type: str,
        content: bytes,
    ) -> SourceAsset:
        """Persist an original source upload before document processing starts."""
        return _storage().create_source_asset(
            project_id,
            kind=kind,
            filename=filename,
            media_type=media_type,
            content=content,
        )

    @staticmethod
    def attach_source_assets_to_document(project_id: int, document_id: int, asset_ids: list[int]) -> list[SourceAsset]:
        """Link all accepted sources to the document generated from them."""
        return _storage().attach_source_assets_to_document(project_id, document_id, asset_ids)

    @staticmethod
    def list_source_assets(project_id: int) -> list[SourceAsset] | None:
        """List project-owned source metadata or return ``None`` for no project."""
        try:
            return _storage().list_source_assets(project_id)
        except KeyError:
            return None

    @staticmethod
    def get_project_source_asset(project_id: int, asset_id: int) -> StoredSourceAsset | None:
        """Return one source only when it belongs to the requested project."""
        try:
            source = _storage().get_source_asset(asset_id)
        except KeyError:
            return None
        return source if source.asset.project_id == project_id else None

    @staticmethod
    def delete_project_source_asset(project_id: int, asset_id: int) -> bool:
        """Delete one project-owned source without changing its generated document."""
        source = ProjectService.get_project_source_asset(project_id, asset_id)
        if source is None:
            return False
        _storage().delete_source_asset(asset_id)
        return True

    @staticmethod
    def create_operation(project_id: int, *, kind: OperationKind) -> ProjectOperation:
        """Create a durable record before a potentially slow workflow begins."""
        return _storage().create_project_operation(project_id, kind=kind)

    @staticmethod
    def update_operation(
        operation_id: int,
        *,
        status: OperationStatus,
        message: str | None = None,
        document_id: int | None = None,
    ) -> ProjectOperation:
        """Persist the current operation status and its optional document result."""
        return _storage().update_project_operation(
            operation_id,
            status=status,
            message=message,
            document_id=document_id,
        )

    @staticmethod
    def list_operations(project_id: int) -> list[ProjectOperation] | None:
        """List a project's durable workflow records or ``None`` if absent."""
        try:
            return _storage().list_project_operations(project_id)
        except KeyError:
            return None

    @staticmethod
    def get_project_operation(project_id: int, operation_id: int) -> ProjectOperation | None:
        """Return an operation only when it belongs to the requested project."""
        try:
            operation = _storage().get_project_operation(operation_id)
        except KeyError:
            return None
        return operation if operation.project_id == project_id else None

    # ---------- context ----------

    @staticmethod
    def add_context_info_to_project(project_id: int, context_info: ObjectProfile | None) -> Project | None:
        """Store inferred site context when one is available."""
        if context_info is None:
            return ProjectService.get_project(project_id)
        try:
            return _storage().update_project(
                project_id,
                context_json=context_info.model_dump_json(),
            )
        except KeyError:
            return None

    @staticmethod
    def update_project_profile(project_id: int, profile: ObjectProfile) -> Project | None:
        """Replace a profile and recalculate partial PPR jobs when necessary."""
        context_json = profile.model_dump_json()

        def _recalculate_jobs(
            jobs_json: str, context_json: str, document_type: str, frozen_equipment: set[tuple[str, str]]
        ) -> tuple[str, list[StageDraft]] | None:
            if document_type != PPRType.PARTIAL.value:
                return None
            obj_profile = ObjectProfile.model_validate_json(context_json)
            jobs = [
                recalculate_job(
                    job,
                    obj_profile,
                    frozenset(name for stage_key, name in frozen_equipment if stage_key == job.uid),
                )
                for job in (PPRManager.dict_to_job(item) for item in json.loads(jobs_json))
            ]
            drafts = jobs_to_stage_drafts(jobs)
            return (
                json.dumps([PPRManager.job_to_dict(j) for j in jobs]),
                drafts,
            )

        try:
            return _storage().update_project_profile(
                project_id=project_id,
                context_json=context_json,
                recalculate_jobs=_recalculate_jobs,
            )
        except KeyError:
            return None

    # ---------- facts ----------

    @staticmethod
    def create_fact(
        project_id: int,
        captured_at,
        image: bytes,
        media_type: str,
        detections: list[FactDetectionInput],
    ) -> Fact:
        """Persist one detected frame and its equipment detections."""
        return _storage().create_fact(
            project_id=project_id,
            captured_at=captured_at,
            image=image,
            media_type=media_type,
            detections=detections,
        )

    @staticmethod
    def list_facts(project_id: int) -> list[Fact]:
        """List stored observation facts for a project."""
        return _storage().list_facts(project_id)

    @staticmethod
    def list_fact_detections(fact_id: int) -> list[FactDetection]:
        """List detections belonging to one stored observation fact."""
        return _storage().list_fact_detections(fact_id)

    @staticmethod
    def get_project_fact(project_id: int, fact_id: int):
        """Return a fact only when it belongs to the requested project."""
        try:
            fact_with_detections = _storage().get_fact(fact_id)
        except KeyError:
            return None
        if fact_with_detections.fact.project_id != project_id:
            return None
        return fact_with_detections

    @staticmethod
    def get_project_fact_image(project_id: int, fact_id: int):
        """Return original fact media only when it belongs to the requested project."""
        fact_with_detections = ProjectService.get_project_fact(project_id, fact_id)
        return fact_with_detections.image if fact_with_detections else None
