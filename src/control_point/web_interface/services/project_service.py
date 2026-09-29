import json
from datetime import datetime, time
from sqlite3 import Row
from zoneinfo import ZoneInfo

from control_point.web_interface.api.schemas import (
    ProjectCreate,
    ProjectUpdate,
    ObjectProfile,
    ProjectDocumentUpdate,
)
from control_point.storage import Project, ProjectDocument, WorkingHours
from control_point.storage.database import Database
from control_point.ppr.models import PPR, PPRType
from control_point.ppr.manager.ppr_manager import PPRManager
from control_point.ppr.generator.calculator import recalculate_job
from control_point.ppr.manager.stage_mapper import jobs_to_stage_drafts
from control_point.web_interface.services.stage_service import StageService


def _parse_time(value: str | None) -> time | None:
    if value is None:
        return None
    return datetime.strptime(value, "%H:%M").time()


def _row_to_project(row: Row) -> Project:
    return Project(
        id=row["id"],
        name=row["name"],
        address=row["address"],
        working_hours=WorkingHours(
            start=_parse_time(row["working_day_start"]),
            end=_parse_time(row["working_day_end"]),
        ),
        timezone=row["timezone"],
        context_json=row["context_json"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_project_document(row: Row) -> ProjectDocument:
    return ProjectDocument(
        id=row["id"],
        project_id=row["project_id"],
        name=row["name"],
        document_type=row["document_type"],
        jobs=row["jobs"],
    )


class ProjectService:

    @staticmethod
    def list_projects(db: Database) -> list[Project]:
        with db.connection() as conn:
            rows = conn.execute("SELECT * FROM projects").fetchall()
        return [_row_to_project(r) for r in rows]

    @staticmethod
    def get_project(db: Database, project_id: int) -> Project | None:
        with db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
        if not row:
            return None
        return _row_to_project(row)

    @staticmethod
    def get_project_document(db: Database, project_id: int) -> ProjectDocument | None:
        with db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM project_documents WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        if not row:
            return None
        return _row_to_project_document(row)

    @staticmethod
    def has_document(db: Database, project_id: int) -> bool:
        with db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM project_documents WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return row is not None


    @staticmethod
    def create_project(db: Database, payload: ProjectCreate) -> Project | None:
        now = datetime.now(ZoneInfo(payload.timezone)).isoformat()
        wh = payload.working_hours

        with db.connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO projects
                    (name, address, working_day_start, working_day_end, timezone, context_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.name.strip(),
                    payload.address.strip(),
                    wh.start.strftime("%H:%M") if wh.start else None,
                    wh.end.strftime("%H:%M") if wh.end else None,
                    payload.timezone,
                    ObjectProfile().model_dump_json(),
                    now,
                ),
            )
            project_id = cursor.lastrowid

        return ProjectService.get_project(db, project_id)

    @staticmethod
    def create_project_document(db: Database, project_id: int, ppr: PPR) -> ProjectDocument:
        jobs_json = json.dumps([PPRManager.job_to_dict(j) for j in ppr.jobs])
        doc_type = ppr.document_type.value if hasattr(ppr.document_type, "value") else str(ppr.document_type)

        with db.connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO project_documents (project_id, name, document_type, jobs)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, ppr.name, doc_type, jobs_json),
            )
            doc_id = cursor.lastrowid
            StageService.replace_stages_for_project(
                conn, project_id, jobs_to_stage_drafts(ppr.jobs)
            )

        return ProjectDocument(
            id=doc_id,
            project_id=project_id,
            name=ppr.name,
            document_type=doc_type,
            jobs=jobs_json,
        )

    @staticmethod
    def update_project(db: Database, project_id: int, payload: ProjectUpdate) -> Project | None:
        fields = payload.model_dump(exclude_unset=True)
        if not fields:
            return ProjectService.get_project(db, project_id)

        sets = []
        values = []
        for key, value in fields.items():
            if key == "working_hours" and value is not None:
                sets.append("working_day_start = ?")
                sets.append("working_day_end = ?")
                values.append(value.start.strftime("%H:%M") if value.start else None)
                values.append(value.end.strftime("%H:%M") if value.end else None)
            else:
                sets.append(f"{key} = ?")
                values.append(value)

        values.append(project_id)
        sql = f"UPDATE projects SET {', '.join(sets)} WHERE id = ?"

        with db.connection() as conn:
            conn.execute(sql, values)

        return ProjectService.get_project(db, project_id)

    @staticmethod
    def update_project_profile(db: Database, project_id: int, profile: ObjectProfile) -> Project | None:
        context_info = profile.model_dump()

        with db.connection() as conn:
            row = conn.execute(
                "SELECT id FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
            if not row:
                return None

            conn.execute(
                "UPDATE projects SET context_json = ? WHERE id = ?",
                (json.dumps(context_info), project_id),
            )

            doc_row = conn.execute(
                "SELECT * FROM project_documents WHERE project_id = ?", (project_id,)
            ).fetchone()
            doc = _row_to_project_document(doc_row) if doc_row else None

            if doc and doc.document_type == PPRType.PARTIAL.value:
                obj_profile = ObjectProfile.model_validate(context_info)
                jobs = [
                    recalculate_job(PPRManager.dict_to_job(j), obj_profile)
                    for j in json.loads(doc.jobs)
                ]
                conn.execute(
                    "UPDATE project_documents SET jobs = ? WHERE id = ?",
                    (json.dumps([PPRManager.job_to_dict(j) for j in jobs]), doc.id),
                )
                StageService.replace_stages_for_project(
                    conn, project_id, jobs_to_stage_drafts(jobs)
                )

        return ProjectService.get_project(db, project_id)

    @staticmethod
    def update_project_document(
        db: Database,
        project_id: int,
        payload: ProjectDocumentUpdate,
    ) -> ProjectDocument | None:
        jobs_json = json.dumps([PPRManager.job_to_dict(j) for j in payload.jobs])

        with db.connection() as conn:
            cursor = conn.execute(
                "UPDATE project_documents SET jobs = ? WHERE project_id = ?",
                (jobs_json, project_id),
            )
            if cursor.rowcount == 0:
                return None
            StageService.replace_stages_for_project(
                conn, project_id, jobs_to_stage_drafts(payload.jobs)
            )

        return ProjectService.get_project_document(db, project_id)


    @staticmethod
    def add_context_info_to_project(
        db: Database,
        project_id: int,
        context_info: ObjectProfile | None,
    ) -> Project | None:
        if context_info is None:
            return ProjectService.get_project(db, project_id)
        with db.connection() as conn:
            conn.execute(
                "UPDATE projects SET context_json = ? WHERE id = ?",
                (context_info.model_dump_json(), project_id),
            )
        return ProjectService.get_project(db, project_id)


    @staticmethod
    def delete_project(db: Database, project_id: int) -> bool:
        with db.connection() as conn:
            cursor = conn.execute(
                "DELETE FROM projects WHERE id = ?",
                (project_id,),
            )
            return cursor.rowcount > 0