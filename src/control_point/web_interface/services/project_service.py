"""Сервис проектов: обёртка над ControlPointStorage."""

from __future__ import annotations

import json
from functools import lru_cache

from control_point.storage import (
    ControlPointStorage,
    Fact,
    FactDetection,
    FactDetectionInput,
    Project,
    ProjectDocument,
)
# from control_point.storage.storage import StageDraft
from control_point.ppr.models import PPR, PPRType
from control_point.ppr.manager.ppr_manager import PPRManager
from control_point.ppr.generator.calculator import recalculate_job
from control_point.ppr.manager.stage_mapper import jobs_to_stage_drafts
from control_point.web_interface.api.schemas import (
    ObjectProfile,
    ProjectCreate,
    ProjectDocumentUpdate,
    ProjectUpdate,
)


@lru_cache(maxsize=1)
def _storage() -> ControlPointStorage:
    """Единственный экземпляр ControlPointStorage на процесс."""
    return ControlPointStorage()


class ProjectService:
    """Обёртка над ControlPointStorage для проектов и документов."""
    @staticmethod
    def list_projects() -> list[Project]:
        return _storage().list_projects()

    @staticmethod
    def get_project(project_id: int) -> Project | None:
        try:
            return _storage().get_project(project_id)
        except KeyError:
            return None

    @staticmethod
    def create_project(payload: ProjectCreate) -> Project:
        return _storage().create_project(
            name=payload.name.strip(),
            address=payload.address.strip(),
            working_hours=payload.working_hours,
            timezone=payload.timezone,
            context_json=payload.profile.model_dump_json() if payload.profile else ObjectProfile().model_dump_json(),
        )

    @staticmethod
    def update_project(project_id: int, payload: ProjectUpdate) -> Project | None:
        try:
            return _storage().update_project(
                project_id,
                name=payload.name,
                address=payload.address,
                working_hours=payload.working_hours,
                context_json=None,
            )
        except KeyError:
            return None

    @staticmethod
    def delete_project(project_id: int) -> bool:
        try:
            _storage().delete_project(project_id)
            return True
        except KeyError:
            return False

    @staticmethod
    def has_document(project_id: int) -> bool:
        return _storage().has_project_document(project_id)

    # ---------- document ----------

    @staticmethod
    def get_project_document(project_id: int) -> ProjectDocument | None:
        return _storage().get_project_document(project_id)

    @staticmethod
    def create_project_document(project_id: int, ppr: PPR) -> ProjectDocument:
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
    def update_project_document(
        project_id: int,
        payload: ProjectDocumentUpdate,
    ) -> ProjectDocument | None:
        jobs_json = json.dumps([PPRManager.job_to_dict(j) for j in payload.jobs])
        drafts = jobs_to_stage_drafts(payload.jobs)
        return _storage().update_project_document_with_stages(
            project_id=project_id,
            jobs=jobs_json,
            drafts=drafts,
        )

    # ---------- context ----------

    @staticmethod
    def add_context_info_to_project(project_id: int, context_info: ObjectProfile | None) -> Project | None:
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
        context_json = profile.model_dump_json()

        def _recalc(jobs_json: str, context_json: str, document_type: str):
            print(f"[RECALC] called: doc_type={document_type!r}")
            if document_type != PPRType.PARTIAL.value:
                print(f"[RECALC] skipped: not PARTIAL")
                return None
            obj_profile = ObjectProfile.model_validate_json(context_json)
            jobs = [
                recalculate_job(PPRManager.dict_to_job(j), obj_profile)
                for j in json.loads(jobs_json)
            ]
            drafts = jobs_to_stage_drafts(jobs)
            print(f"[RECALC] drafts={drafts}")
            return (
                json.dumps([PPRManager.job_to_dict(j) for j in jobs]),
                drafts,
            )

        try:
            return _storage().update_project_profile(
                project_id=project_id,
                context_json=context_json,
                recalculate_jobs=_recalc,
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
        return _storage().create_fact(
            project_id=project_id,
            captured_at=captured_at,
            image=image,
            media_type=media_type,
            detections=detections,
        )

    @staticmethod
    def list_facts(project_id: int) -> list[Fact]:
        return _storage().list_facts(project_id)

    @staticmethod
    def list_fact_detections(fact_id: int) -> list[FactDetection]:
        return _storage().list_fact_detections(fact_id)