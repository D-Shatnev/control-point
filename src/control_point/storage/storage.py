"""Domain-oriented SQLite API for projects, stages, images, and facts."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from control_point.storage.database import Database
from control_point.storage.models import (
    ContextImage,
    Fact,
    FactDetection,
    FactDetectionInput,
    FactWithDetections,
    Project,
    ProjectDocument,
    ProjectStage,
    StageEquipmentHours,
    StageWithEquipmentHours,
    StoredImage,
    WorkingHours,
)

DEFAULT_DATABASE_PATH = Path("data/db/control_point.sqlite3")

# (name, planned_start_date, planned_end_date, equipment_hours)
StageDraft = tuple[str, date, date, dict[str, float]]

# (jobs_json, context_json, document_type) → (new_jobs_json, drafts) | None
RecalculateJobs = Callable[[str, str, str], tuple[str, list[StageDraft]] | None]


class ControlPointStorage:
    """Persist control point domain data without exposing SQLite details."""

    def __init__(self, database_path: str | Path = DEFAULT_DATABASE_PATH) -> None:
        """Initialize the storage schema at the selected database path.

        Args:
            database_path: SQLite database file to create or open.
        """
        self._database = Database(database_path)
        self.initialize()

    def initialize(self) -> None:
        """Create all storage tables if they do not exist yet."""
        self._database.initialize()

    # ---------- projects ----------

    def create_project(
        self,
        name: str,
        address: str,
        working_hours: WorkingHours | None = None,
        timezone: str = "Europe/Moscow",
        context_json: str = "{}",
    ) -> Project:
        """Create and return a project.

        Args:
            name: Non-empty project name.
            address: Non-empty project address.
            working_hours: Daily working interval; omitted means round-the-clock.
            timezone: IANA timezone name, default ``Europe/Moscow``.
            context_json: Optional JSON-encoded project context.

        Returns:
            Newly created project.
        """
        self._validate_non_empty(name, "name")
        self._validate_non_empty(address, "address")
        hours = working_hours or WorkingHours()
        created_at = datetime.now(ZoneInfo(timezone))

        with self._database.connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO projects
                    (name, address, working_day_start, working_day_end, timezone, context_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    address,
                    self._format_time(hours.start),
                    self._format_time(hours.end),
                    timezone,
                    context_json,
                    created_at.isoformat(),
                ),
            )

        return Project(
            id=int(cursor.lastrowid),
            name=name,
            address=address,
            working_hours=hours,
            timezone=timezone,
            context_json=context_json,
            created_at=created_at,
        )

    def get_project(self, project_id: int) -> Project:
        """Return a project by identifier.

        Raises:
            KeyError: If the project does not exist.
        """
        with self._database.connection() as connection:
            row = self._get_row(connection, "SELECT * FROM projects WHERE id = ?", (project_id,), "project")
        return self._project_from_row(row)

    def list_projects(self) -> list[Project]:
        """Return all projects in identifier order."""
        with self._database.connection() as connection:
            rows = connection.execute("SELECT * FROM projects ORDER BY id").fetchall()
        return [self._project_from_row(row) for row in rows]

    def update_project(
        self,
        project_id: int,
        *,
        name: str | None = None,
        address: str | None = None,
        working_hours: WorkingHours | None = None,
        context_json: str | None = None,
    ) -> Project:
        """Update selected project fields and return the updated project.

        ``timezone`` is intentionally immutable after creation.

        Raises:
            KeyError: If the project does not exist.
            ValueError: If a supplied name or address is empty.
        """
        if name is not None:
            self._validate_non_empty(name, "name")
        if address is not None:
            self._validate_non_empty(address, "address")

        current = self.get_project(project_id)
        updated = Project(
            id=project_id,
            name=current.name if name is None else name,
            address=current.address if address is None else address,
            working_hours=current.working_hours if working_hours is None else working_hours,
            timezone=current.timezone,
            context_json=current.context_json if context_json is None else context_json,
            created_at=current.created_at,
        )

        with self._database.connection() as connection:
            connection.execute(
                """
                UPDATE projects
                SET name = ?, address = ?, working_day_start = ?, working_day_end = ?, context_json = ?
                WHERE id = ?
                """,
                (
                    updated.name,
                    updated.address,
                    self._format_time(updated.working_hours.start),
                    self._format_time(updated.working_hours.end),
                    updated.context_json,
                    project_id,
                ),
            )
        return updated

    def update_project_profile(self, project_id, context_json, recalculate_jobs=None):
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            connection.execute(
                "UPDATE projects SET context_json = ? WHERE id = ?",
                (context_json, project_id),
            )

            print(f"[STORAGE] recalculate_jobs is None? {recalculate_jobs is None}")

            if recalculate_jobs is not None:
                doc_row = connection.execute(
                    "SELECT * FROM project_documents WHERE project_id = ?",
                    (project_id,),
                ).fetchone()
                print(f"[STORAGE] doc_row={doc_row is not None}")
                if doc_row is not None:
                    doc = self._document_from_row(doc_row)
                    print(f"[STORAGE] doc_type={doc.document_type!r}")
                    result = recalculate_jobs(doc.jobs, context_json, doc.document_type)
                    print(f"[STORAGE] recalc result={result is not None}")
                    if result is not None:
                        new_jobs_json, drafts = result
                        connection.execute(
                            "UPDATE project_documents SET jobs = ? WHERE id = ?",
                            (new_jobs_json, doc.id),
                        )
                        self._replace_stages_in_connection(connection, project_id, drafts)
                        print(f"[STORAGE] replaced stages: {len(drafts)}")

            row = connection.execute(
                "SELECT * FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        return self._project_from_row(row)

    def delete_project(self, project_id: int) -> None:
        """Delete a project and all data depending on it.

        Raises:
            KeyError: If the project does not exist.
        """
        self._delete_by_id("projects", project_id, "project")

    # ---------- project documents ----------

    def create_project_document(
        self,
        project_id: int,
        name: str,
        document_type: str,
        jobs: str,
    ) -> ProjectDocument:
        """Create and return a project document.

        Raises:
            KeyError: If the project does not exist.
            ValueError: If name is empty.
        """
        self._validate_non_empty(name, "name")
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            cursor = connection.execute(
                """
                INSERT INTO project_documents (project_id, name, document_type, jobs)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, name, document_type, jobs),
            )
            doc_id = int(cursor.lastrowid)
        return ProjectDocument(doc_id, project_id, name, document_type, jobs)

    def create_project_document_with_stages(
        self,
        project_id: int,
        name: str,
        document_type: str,
        jobs: str,
        drafts: list[StageDraft],
    ) -> ProjectDocument:
        """Create a document and replace project stages atomically.

        Raises:
            KeyError: If the project does not exist.
            ValueError: If name is empty.
        """
        self._validate_non_empty(name, "name")
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            cursor = connection.execute(
                """
                INSERT INTO project_documents (project_id, name, document_type, jobs)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, name, document_type, jobs),
            )
            doc_id = int(cursor.lastrowid)
            self._replace_stages_in_connection(connection, project_id, drafts)
        return ProjectDocument(doc_id, project_id, name, document_type, jobs)

    def get_project_document(self, project_id: int) -> ProjectDocument | None:
        """Return a project document or None if it does not exist."""
        with self._database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        if row is None:
            return None
        return self._document_from_row(row)

    def update_project_document(self, project_id: int, jobs: str) -> ProjectDocument | None:
        """Replace jobs of an existing document and return it, or None if missing."""
        with self._database.connection() as connection:
            cursor = connection.execute(
                "UPDATE project_documents SET jobs = ? WHERE project_id = ?",
                (jobs, project_id),
            )
            if cursor.rowcount == 0:
                return None
            row = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return self._document_from_row(row)

    def update_project_document_with_stages(
        self,
        project_id: int,
        jobs: str,
        drafts: list[StageDraft],
    ) -> ProjectDocument | None:
        """Replace document jobs and project stages atomically.

        Returns None if the document does not exist.
        """
        with self._database.connection() as connection:
            cursor = connection.execute(
                "UPDATE project_documents SET jobs = ? WHERE project_id = ?",
                (jobs, project_id),
            )
            if cursor.rowcount == 0:
                return None
            self._replace_stages_in_connection(connection, project_id, drafts)
            row = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return self._document_from_row(row)

    def has_project_document(self, project_id: int) -> bool:
        """Return whether a document exists for the project."""
        with self._database.connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM project_documents WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return row is not None

    def delete_project_document(self, project_id: int) -> None:
        """Delete a project document.

        Raises:
            KeyError: If the document does not exist.
        """
        with self._database.connection() as connection:
            cursor = connection.execute(
                "DELETE FROM project_documents WHERE project_id = ?",
                (project_id,),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"project document for project {project_id} does not exist")

    @staticmethod
    def _document_from_row(row: sqlite3.Row) -> ProjectDocument:
        """Convert a project_documents row into its public model."""
        return ProjectDocument(
            id=row["id"],
            project_id=row["project_id"],
            name=row["name"],
            document_type=row["document_type"],
            jobs=row["jobs"],
        )

    # ---------- stages ----------

    def replace_stages_for_project(
        self,
        project_id: int,
        drafts: list[StageDraft],
    ) -> None:
        """Replace all stages and equipment hours of the project.

        Raises:
            KeyError: If the project does not exist.
        """
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            self._replace_stages_in_connection(connection, project_id, drafts)

    def _replace_stages_in_connection(
        self,
        connection: sqlite3.Connection,
        project_id: int,
        drafts: list[StageDraft],
    ) -> None:
        """Delete existing stages and insert the given drafts inside an open transaction."""
        connection.execute(
            "DELETE FROM project_stages WHERE project_id = ?",
            (project_id,),
        )
        for name, start, end, equipment_hours in drafts:
            cursor = connection.execute(
                """
                INSERT INTO project_stages (project_id, name, planned_start_date, planned_end_date)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, name, start.isoformat(), end.isoformat()),
            )
            stage_id = int(cursor.lastrowid)
            for eq_name, hours in equipment_hours.items():
                connection.execute(
                    """
                    INSERT INTO stage_equipment_hours (stage_id, equipment_name, machine_hours)
                    VALUES (?, ?, ?)
                    """,
                    (stage_id, eq_name, hours),
                )

    def create_stage(
        self,
        project_id: int,
        name: str,
        planned_start_date: date,
        planned_end_date: date,
    ) -> ProjectStage:
        """Create a project stage with inclusive date boundaries.

        Raises:
            KeyError: If the project does not exist.
            ValueError: If values are invalid.
        """
        self._validate_stage_values(name, planned_start_date, planned_end_date)
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            cursor = connection.execute(
                """
                INSERT INTO project_stages (project_id, name, planned_start_date, planned_end_date)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, name, planned_start_date.isoformat(), planned_end_date.isoformat()),
            )
        return ProjectStage(int(cursor.lastrowid), project_id, name, planned_start_date, planned_end_date)

    def get_stage(self, stage_id: int) -> ProjectStage:
        """Return a project stage by identifier.

        Raises:
            KeyError: If the stage does not exist.
        """
        with self._database.connection() as connection:
            row = self._get_row(connection, "SELECT * FROM project_stages WHERE id = ?", (stage_id,), "stage")
        return self._stage_from_row(row)

    def list_stages(self, project_id: int) -> list[ProjectStage]:
        """Return all stages for a project ordered by date and identifier.

        Raises:
            KeyError: If the project does not exist.
        """
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            rows = connection.execute(
                """
                SELECT * FROM project_stages
                WHERE project_id = ?
                ORDER BY planned_start_date, planned_end_date, id
                """,
                (project_id,),
            ).fetchall()
        return [self._stage_from_row(row) for row in rows]

    def update_stage(
        self,
        stage_id: int,
        *,
        name: str | None = None,
        planned_start_date: date | None = None,
        planned_end_date: date | None = None,
    ) -> ProjectStage:
        """Update selected stage fields and return the updated stage.

        Raises:
            KeyError: If the stage does not exist.
            ValueError: If resulting stage values are invalid.
        """
        current = self.get_stage(stage_id)
        updated = ProjectStage(
            id=stage_id,
            project_id=current.project_id,
            name=current.name if name is None else name,
            planned_start_date=current.planned_start_date if planned_start_date is None else planned_start_date,
            planned_end_date=current.planned_end_date if planned_end_date is None else planned_end_date,
        )
        self._validate_stage_values(updated.name, updated.planned_start_date, updated.planned_end_date)
        with self._database.connection() as connection:
            connection.execute(
                """
                UPDATE project_stages
                SET name = ?, planned_start_date = ?, planned_end_date = ?
                WHERE id = ?
                """,
                (updated.name, updated.planned_start_date.isoformat(), updated.planned_end_date.isoformat(), stage_id),
            )
        return updated

    def delete_stage(self, stage_id: int) -> None:
        """Delete a stage and all configured machine-hour values.

        Raises:
            KeyError: If the stage does not exist.
        """
        self._delete_by_id("project_stages", stage_id, "stage")

    # ---------- stage equipment hours ----------

    def set_stage_equipment_hours(
        self, stage_id: int, equipment_name: str, machine_hours: float
    ) -> StageEquipmentHours:
        """Create or replace machine hours for one equipment type on a stage.

        Raises:
            KeyError: If the stage does not exist.
            ValueError: If equipment name or machine hours are invalid.
        """
        self._validate_non_empty(equipment_name, "equipment_name")
        if machine_hours <= 0:
            raise ValueError("machine_hours must be greater than zero")
        with self._database.connection() as connection:
            self._ensure_exists(connection, "project_stages", stage_id, "stage")
            connection.execute(
                """
                INSERT INTO stage_equipment_hours (stage_id, equipment_name, machine_hours)
                VALUES (?, ?, ?)
                ON CONFLICT(stage_id, equipment_name)
                DO UPDATE SET machine_hours = excluded.machine_hours
                """,
                (stage_id, equipment_name, machine_hours),
            )
        return StageEquipmentHours(
            stage_id=stage_id,
            equipment_name=equipment_name,
            machine_hours=machine_hours,
        )

    def get_stage_equipment_hours(self, stage_id: int, equipment_name: str) -> StageEquipmentHours:
        """Return planned hours for one equipment type on a stage.

        Raises:
            KeyError: If the machine-hour record does not exist.
        """
        with self._database.connection() as connection:
            row = self._get_row(
                connection,
                "SELECT * FROM stage_equipment_hours WHERE stage_id = ? AND equipment_name = ?",
                (stage_id, equipment_name),
                "stage equipment hours",
            )
        return StageEquipmentHours(
            stage_id=row["stage_id"],
            equipment_name=row["equipment_name"],
            machine_hours=row["machine_hours"],
        )

    def list_stage_equipment_hours(self, stage_id: int) -> list[StageEquipmentHours]:
        """Return all planned machine-hour values for a stage.

        Raises:
            KeyError: If the stage does not exist.
        """
        with self._database.connection() as connection:
            self._ensure_exists(connection, "project_stages", stage_id, "stage")
            rows = connection.execute(
                "SELECT * FROM stage_equipment_hours WHERE stage_id = ? ORDER BY equipment_name",
                (stage_id,),
            ).fetchall()
        return [
            StageEquipmentHours(
                stage_id=row["stage_id"],
                equipment_name=row["equipment_name"],
                machine_hours=row["machine_hours"],
            )
            for row in rows
        ]

    def delete_stage_equipment_hours(self, stage_id: int, equipment_name: str) -> None:
        """Delete planned hours for one equipment type from a stage.

        Raises:
            KeyError: If the machine-hour record does not exist.
        """
        with self._database.connection() as connection:
            cursor = connection.execute(
                "DELETE FROM stage_equipment_hours WHERE stage_id = ? AND equipment_name = ?",
                (stage_id, equipment_name),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"stage equipment hours ({stage_id}, {equipment_name!r}) do not exist")

    def get_stage_details(self, stage_id: int) -> StageWithEquipmentHours:
        """Return a stage together with all configured machine-hour values."""
        return StageWithEquipmentHours(self.get_stage(stage_id), self.list_stage_equipment_hours(stage_id))

    # ---------- context images ----------

    def add_context_image(self, project_id: int, content: bytes, media_type: str) -> ContextImage:
        """Store a context image and return it.

        Raises:
            KeyError: If the project does not exist.
            ValueError: If media type is empty.
        """
        self._validate_non_empty(media_type, "media_type")
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            cursor = connection.execute(
                "INSERT INTO context_images (project_id, media_type, content) VALUES (?, ?, ?)",
                (project_id, media_type, content),
            )
            return ContextImage(int(cursor.lastrowid), project_id, StoredImage(media_type, content))

    def get_context_image(self, image_id: int) -> ContextImage:
        """Return a context image including its BLOB content.

        Raises:
            KeyError: If the image does not exist.
        """
        with self._database.connection() as connection:
            row = self._get_row(connection, "SELECT * FROM context_images WHERE id = ?", (image_id,), "context image")
        return ContextImage(row["id"], row["project_id"], StoredImage(row["media_type"], bytes(row["content"])))

    def list_context_images(self, project_id: int) -> list[ContextImage]:
        """Return all project context images including BLOB content.

        Raises:
            KeyError: If the project does not exist.
        """
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            rows = connection.execute(
                "SELECT * FROM context_images WHERE project_id = ? ORDER BY id", (project_id,)
            ).fetchall()
        return [
            ContextImage(row["id"], project_id, StoredImage(row["media_type"], bytes(row["content"])))
            for row in rows
        ]

    def delete_context_image(self, image_id: int) -> None:
        """Delete a context image.

        Raises:
            KeyError: If the image does not exist.
        """
        self._delete_by_id("context_images", image_id, "context image")

    # ---------- facts ----------

    def create_fact(
        self,
        project_id: int,
        captured_at: datetime,
        image: bytes,
        media_type: str,
        detections: Sequence[FactDetectionInput],
    ) -> Fact:
        """Atomically store an immutable fact, image, and all detections.

        Raises:
            KeyError: If the project does not exist.
            ValueError: If fact or detection data is invalid.
        """
        self._validate_datetime(captured_at)
        self._validate_non_empty(media_type, "media_type")
        self._validate_detections(detections)
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            cursor = connection.execute(
                "INSERT INTO facts (project_id, captured_at, media_type, image) VALUES (?, ?, ?, ?)",
                (project_id, captured_at.isoformat(), media_type, image),
            )
            fact_id = int(cursor.lastrowid)
            if detections:
                connection.executemany(
                    """
                    INSERT INTO fact_detections (fact_id, equipment_name, x_min, y_min, x_max, y_max)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (fact_id, detection.equipment_name, *detection.bbox)
                        for detection in detections
                    ],
                )
        return Fact(fact_id, project_id, captured_at)

    def get_fact(self, fact_id: int) -> FactWithDetections:
        """Return a fact, its original image, and all detections.

        Raises:
            KeyError: If the fact does not exist.
        """
        with self._database.connection() as connection:
            row = self._get_row(connection, "SELECT * FROM facts WHERE id = ?", (fact_id,), "fact")
            detection_rows = connection.execute(
                "SELECT * FROM fact_detections WHERE fact_id = ? ORDER BY id", (fact_id,)
            ).fetchall()
        fact = Fact(row["id"], row["project_id"], self._parse_datetime(row["captured_at"]))
        image = StoredImage(row["media_type"], bytes(row["image"]))
        return FactWithDetections(fact, image, [self._detection_from_row(item) for item in detection_rows])

    def get_fact_image(self, fact_id: int) -> StoredImage:
        """Return an original fact image without loading its detections.

        Raises:
            KeyError: If the fact does not exist.
        """
        with self._database.connection() as connection:
            row = self._get_row(
                connection, "SELECT media_type, image FROM facts WHERE id = ?", (fact_id,), "fact"
            )
        return StoredImage(row["media_type"], bytes(row["image"]))

    def list_facts(
        self,
        project_id: int,
        *,
        captured_from: datetime | None = None,
        captured_to: datetime | None = None,
    ) -> list[Fact]:
        """Return project facts in capture-time order, optionally within a range.

        Range boundaries are inclusive.

        Raises:
            KeyError: If the project does not exist.
            ValueError: If a timestamp is naive or range boundaries are reversed.
        """
        if captured_from is not None:
            self._validate_datetime(captured_from)
        if captured_to is not None:
            self._validate_datetime(captured_to)
        if captured_from is not None and captured_to is not None and captured_from > captured_to:
            raise ValueError("captured_from must not be later than captured_to")
        conditions = ["project_id = ?"]
        values: list[int | str] = [project_id]
        if captured_from is not None:
            conditions.append("captured_at >= ?")
            values.append(captured_from.isoformat())
        if captured_to is not None:
            conditions.append("captured_at <= ?")
            values.append(captured_to.isoformat())
        query = (
            f"SELECT id, project_id, captured_at FROM facts "
            f"WHERE {' AND '.join(conditions)} ORDER BY captured_at, id"
        )
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            rows = connection.execute(query, values).fetchall()
        return [Fact(row["id"], row["project_id"], self._parse_datetime(row["captured_at"])) for row in rows]

    def delete_fact(self, fact_id: int) -> None:
        """Delete an immutable fact, its image, and all detections.

        Raises:
            KeyError: If the fact does not exist.
        """
        self._delete_by_id("facts", fact_id, "fact")

    def list_facts_for_stage(self, stage_id: int) -> list[FactWithDetections]:
        """Return facts whose local capture date belongs to a stage inclusively.

        Raises:
            KeyError: If the stage does not exist.
        """
        stage = self.get_stage(stage_id)
        facts = self.list_facts(stage.project_id)
        return [
            self.get_fact(fact.id)
            for fact in facts
            if stage.planned_start_date <= fact.captured_at.date() <= stage.planned_end_date
        ]

    def list_fact_detections(self, fact_id: int) -> list[FactDetection]:
        """Return all immutable detections belonging to a fact.

        Raises:
            KeyError: If the fact does not exist.
        """
        with self._database.connection() as connection:
            self._ensure_exists(connection, "facts", fact_id, "fact")
            rows = connection.execute(
                "SELECT * FROM fact_detections WHERE fact_id = ? ORDER BY id", (fact_id,)
            ).fetchall()
        return [self._detection_from_row(row) for row in rows]

    # ---------- internal helpers ----------

    def _delete_by_id(self, table_name: str, entity_id: int, entity_name: str) -> None:
        """Delete one row by identifier or report that it does not exist."""
        with self._database.connection() as connection:
            cursor = connection.execute(f"DELETE FROM {table_name} WHERE id = ?", (entity_id,))
            if cursor.rowcount == 0:
                raise KeyError(f"{entity_name} {entity_id} does not exist")

    @staticmethod
    def _get_row(
        connection: sqlite3.Connection, query: str, values: tuple[object, ...], entity_name: str
    ) -> sqlite3.Row:
        """Fetch exactly one row or raise a consistent missing-entity error."""
        row = connection.execute(query, values).fetchone()
        if row is None:
            raise KeyError(f"{entity_name} does not exist")
        return row

    @staticmethod
    def _ensure_exists(connection: sqlite3.Connection, table_name: str, entity_id: int, entity_name: str) -> None:
        """Ensure an entity exists before inserting a dependent row."""
        row = connection.execute(f"SELECT 1 FROM {table_name} WHERE id = ?", (entity_id,)).fetchone()
        if row is None:
            raise KeyError(f"{entity_name} {entity_id} does not exist")

    @staticmethod
    def _validate_non_empty(value: str, field_name: str) -> None:
        """Ensure a text value contains a non-whitespace character."""
        if not value.strip():
            raise ValueError(f"{field_name} must not be empty")

    @classmethod
    def _validate_stage_values(cls, name: str, start_date: date, end_date: date) -> None:
        """Validate fields used to create or update a stage."""
        cls._validate_non_empty(name, "name")
        if start_date > end_date:
            raise ValueError("planned_start_date must not be later than planned_end_date")

    @classmethod
    def _validate_detections(cls, detections: Sequence[FactDetectionInput]) -> None:
        """Validate all detections before a fact transaction begins."""
        for detection in detections:
            cls._validate_non_empty(detection.equipment_name, "equipment_name")
            x_min, y_min, x_max, y_max = detection.bbox
            if x_min >= x_max or y_min >= y_max:
                raise ValueError("bbox must have minimum coordinates lower than maximum coordinates")

    @staticmethod
    def _validate_datetime(value: datetime) -> None:
        """Ensure a datetime carries a concrete UTC offset."""
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("datetime must be timezone-aware")

    @staticmethod
    def _format_time(value: time | None) -> str | None:
        """Serialize an optional time for SQLite."""
        return None if value is None else value.isoformat()

    @staticmethod
    def _parse_time(value: str | None) -> time | None:
        """Deserialize an optional SQLite time."""
        return None if value is None else time.fromisoformat(value)

    @staticmethod
    def _parse_datetime(value: str) -> datetime:
        """Deserialize a timezone-aware SQLite timestamp.

        SQLite ``datetime('now')`` produces a naive UTC string; treat it as UTC
        so the value satisfies the aware-datetime contract.
        """
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed

    @classmethod
    def _project_from_row(cls, row: sqlite3.Row) -> Project:
        """Convert a projects row into its public model."""
        return Project(
            id=row["id"],
            name=row["name"],
            address=row["address"],
            working_hours=WorkingHours(
                start=cls._parse_time(row["working_day_start"]),
                end=cls._parse_time(row["working_day_end"]),
            ),
            timezone=row["timezone"],
            context_json=row["context_json"],
            created_at=cls._parse_datetime(row["created_at"]),
        )

    @staticmethod
    def _stage_from_row(row: sqlite3.Row) -> ProjectStage:
        """Convert a project_stages row into its public model."""
        return ProjectStage(
            id=row["id"],
            project_id=row["project_id"],
            name=row["name"],
            planned_start_date=date.fromisoformat(row["planned_start_date"]),
            planned_end_date=date.fromisoformat(row["planned_end_date"]),
        )

    @staticmethod
    def _detection_from_row(row: sqlite3.Row) -> FactDetection:
        """Convert a fact_detections row into its public model."""
        return FactDetection(
            id=row["id"],
            fact_id=row["fact_id"],
            equipment_name=row["equipment_name"],
            bbox=(row["x_min"], row["y_min"], row["x_max"], row["y_max"]),
        )