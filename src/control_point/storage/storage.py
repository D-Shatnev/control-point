"""Domain-oriented SQLite API for projects, stages, images, and facts."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from control_point.storage.database import Database
from control_point.storage.models import (
    ContextImage,
    Fact,
    FactDetection,
    FactDetectionInput,
    FactWithDetections,
    OperationKind,
    OperationStatus,
    Project,
    ProjectDocument,
    ProjectOperation,
    ProjectStage,
    SourceAsset,
    SourceAssetKind,
    StageEquipmentHours,
    StageWithEquipmentHours,
    StoredImage,
    StoredSourceAsset,
    WorkingHours,
)

DEFAULT_DATABASE_PATH = Path("data/db/control_point.sqlite3")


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

    def create_project(
        self,
        name: str,
        address: str,
        working_hours: WorkingHours | None = None,
        context_json: str = "{}",
        *,
        timezone: str = "Europe/Moscow",
    ) -> Project:
        """Create and return a project.

        Args:
            name: Non-empty project name.
            address: Non-empty project address.
            working_hours: Daily working interval; omitted means round-the-clock.
            timezone: Valid IANA timezone used to interpret project-local facts.
            context_json: JSON-encoded structured project context.

        Returns:
            Newly created project.
        """
        self._validate_non_empty(name, "name")
        self._validate_non_empty(address, "address")
        self._validate_timezone(timezone)
        self._validate_json(context_json, "context_json")
        hours = working_hours or WorkingHours()
        with self._database.connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO projects (name, address, working_day_start, working_day_end, timezone, context_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    address,
                    self._format_time(hours.start),
                    self._format_time(hours.end),
                    timezone,
                    context_json,
                ),
            )
            row = self._get_row(
                connection,
                "SELECT * FROM projects WHERE id = ?",
                (cursor.lastrowid,),
                "project",
            )
        return self._project_from_row(row)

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

        Raises:
            KeyError: If the project does not exist.
            ValueError: If a supplied name is empty.
        """
        for value, field_name in ((name, "name"), (address, "address")):
            if value is not None:
                self._validate_non_empty(value, field_name)
        if context_json is not None:
            self._validate_json(context_json, "context_json")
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

    def delete_project(self, project_id: int) -> None:
        """Delete a project and all data depending on it.

        Raises:
            KeyError: If the project does not exist.
        """
        self._delete_by_id("projects", project_id, "project")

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
            ContextImage(row["id"], project_id, StoredImage(row["media_type"], bytes(row["content"]))) for row in rows
        ]

    def delete_context_image(self, image_id: int) -> None:
        """Delete a context image.

        Raises:
            KeyError: If the image does not exist.
        """
        self._delete_by_id("context_images", image_id, "context image")

    def create_stage(
        self, project_id: int, name: str, planned_start_date: date, planned_end_date: date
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
            connection.execute(
                """
                INSERT INTO manual_project_stages (project_id, name, planned_start_date, planned_end_date)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, name, planned_start_date.isoformat(), planned_end_date.isoformat()),
            )
            connection.execute(
                """
                DELETE FROM suppressed_project_stages
                WHERE project_id = ? AND name = ? AND planned_start_date = ? AND planned_end_date = ?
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
            source_values = (
                current.project_id,
                current.name,
                current.planned_start_date.isoformat(),
                current.planned_end_date.isoformat(),
            )
            is_manual_stage = connection.execute(
                """
                SELECT 1 FROM manual_project_stages
                WHERE project_id = ? AND name = ? AND planned_start_date = ? AND planned_end_date = ?
                """,
                source_values,
            ).fetchone() is not None
            if not is_manual_stage:
                connection.execute(
                    """
                    INSERT INTO generated_stage_structure_overrides
                        (project_id, source_name, source_start_date, source_end_date,
                         name, planned_start_date, planned_end_date)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(project_id, source_name, source_start_date, source_end_date)
                    DO UPDATE SET name = excluded.name, planned_start_date = excluded.planned_start_date,
                                  planned_end_date = excluded.planned_end_date
                    """,
                    (
                        *source_values,
                        updated.name,
                        updated.planned_start_date.isoformat(),
                        updated.planned_end_date.isoformat(),
                    ),
                )
            connection.execute(
                """
                UPDATE manual_project_stages
                SET name = ?, planned_start_date = ?, planned_end_date = ?
                WHERE project_id = ? AND name = ? AND planned_start_date = ? AND planned_end_date = ?
                """,
                (
                    updated.name,
                    updated.planned_start_date.isoformat(),
                    updated.planned_end_date.isoformat(),
                    current.project_id,
                    current.name,
                    current.planned_start_date.isoformat(),
                    current.planned_end_date.isoformat(),
                ),
            )
            connection.execute(
                """
                UPDATE stage_equipment_overrides
                SET stage_name = ?, planned_start_date = ?, planned_end_date = ?
                WHERE project_id = ? AND stage_name = ? AND planned_start_date = ? AND planned_end_date = ?
                """,
                (
                    updated.name,
                    updated.planned_start_date.isoformat(),
                    updated.planned_end_date.isoformat(),
                    *source_values,
                ),
            )
            connection.execute(
                """
                UPDATE suppressed_stage_equipment
                SET stage_name = ?, planned_start_date = ?, planned_end_date = ?
                WHERE project_id = ? AND stage_name = ? AND planned_start_date = ? AND planned_end_date = ?
                """,
                (
                    updated.name,
                    updated.planned_start_date.isoformat(),
                    updated.planned_end_date.isoformat(),
                    *source_values,
                ),
            )
            connection.execute(
                """
                UPDATE manual_stage_equipment
                SET stage_name = ?, planned_start_date = ?, planned_end_date = ?
                WHERE project_id = ? AND stage_name = ? AND planned_start_date = ? AND planned_end_date = ?
                """,
                (
                    updated.name,
                    updated.planned_start_date.isoformat(),
                    updated.planned_end_date.isoformat(),
                    current.project_id,
                    current.name,
                    current.planned_start_date.isoformat(),
                    current.planned_end_date.isoformat(),
                ),
            )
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
        with self._database.connection() as connection:
            stage = self._get_row(
                connection,
                "SELECT project_id, name, planned_start_date, planned_end_date FROM project_stages WHERE id = ?",
                (stage_id,),
                "stage",
            )
            values = (stage["project_id"], stage["name"], stage["planned_start_date"], stage["planned_end_date"])
            is_manual_stage = connection.execute(
                """
                SELECT 1 FROM manual_project_stages
                WHERE project_id = ? AND name = ? AND planned_start_date = ? AND planned_end_date = ?
                """,
                values,
            ).fetchone() is not None
            connection.execute(
                """
                DELETE FROM manual_stage_equipment
                WHERE project_id = ? AND stage_name = ? AND planned_start_date = ? AND planned_end_date = ?
                """,
                values,
            )
            connection.execute(
                """
                DELETE FROM manual_project_stages
                WHERE project_id = ? AND name = ? AND planned_start_date = ? AND planned_end_date = ?
                """,
                values,
            )
            if not is_manual_stage:
                connection.execute(
                    """
                    INSERT INTO suppressed_project_stages (project_id, name, planned_start_date, planned_end_date)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(project_id, name, planned_start_date, planned_end_date) DO NOTHING
                    """,
                    values,
                )
            connection.execute("DELETE FROM project_stages WHERE id = ?", (stage_id,))

    def has_project_document(self, project_id: int) -> bool:
        """Return whether a project has an attached source document.

        Raises:
            KeyError: If the project does not exist.
        """
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            return (
                connection.execute("SELECT 1 FROM project_documents WHERE project_id = ?", (project_id,)).fetchone()
                is not None
            )

    def get_project_document(self, project_id: int) -> ProjectDocument | None:
        """Return the source document attached to a project, if present.

        Raises:
            KeyError: If the project does not exist.
        """
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            row = connection.execute("SELECT * FROM project_documents WHERE project_id = ?", (project_id,)).fetchone()
        return None if row is None else self._document_from_row(row)

    def create_project_document_with_stages(
        self,
        project_id: int,
        name: str,
        document_type: str,
        jobs: str,
        drafts: Sequence[tuple[str, date, date, dict[str, float]]],
    ) -> ProjectDocument:
        """Create a document and replace the project's derived stage baseline.

        Raises:
            KeyError: If the project does not exist.
            ValueError: If document or stage data is invalid.
        """
        self._validate_non_empty(name, "name")
        self._validate_non_empty(document_type, "document_type")
        self._validate_json(jobs, "jobs")
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            cursor = connection.execute(
                """
                INSERT INTO project_documents (project_id, name, document_type, jobs)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, name, document_type, jobs),
            )
            self._insert_stage_drafts(connection, project_id, drafts)
        return ProjectDocument(int(cursor.lastrowid), project_id, name, document_type, jobs)

    def update_project_document_with_stages(
        self,
        project_id: int,
        jobs: str,
        drafts: Sequence[tuple[str, date, date, dict[str, float]]],
    ) -> ProjectDocument | None:
        """Update document jobs and rebuild their derived project stages.

        Returns ``None`` if the project has no document.
        """
        self._validate_json(jobs, "jobs")
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            cursor = connection.execute(
                "UPDATE project_documents SET jobs = ? WHERE project_id = ?", (jobs, project_id)
            )
            if cursor.rowcount == 0:
                return None
            connection.execute("DELETE FROM project_stages WHERE project_id = ?", (project_id,))
            self._insert_stage_drafts(connection, project_id, drafts)
            row = self._get_row(
                connection,
                "SELECT * FROM project_documents WHERE project_id = ?",
                (project_id,),
                "project document",
            )
        return self._document_from_row(row)

    # ---------- source assets and operations ----------

    def create_source_asset(
        self,
        project_id: int,
        *,
        kind: SourceAssetKind,
        filename: str,
        media_type: str,
        content: bytes,
        document_id: int | None = None,
    ) -> SourceAsset:
        """Persist one original document input and return its metadata."""
        self._validate_non_empty(filename, "filename")
        self._validate_non_empty(media_type, "media_type")
        if not content:
            raise ValueError("content must not be empty")
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            if document_id is not None:
                self._ensure_document_belongs_to_project(connection, project_id, document_id)
            cursor = connection.execute(
                """
                INSERT INTO source_assets (project_id, document_id, kind, filename, media_type, content)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (project_id, document_id, kind.value, filename, media_type, content),
            )
            row = self._get_row(
                connection, "SELECT * FROM source_assets WHERE id = ?", (cursor.lastrowid,), "source asset"
            )
        return self._source_asset_from_row(row)

    def attach_source_assets_to_document(
        self, project_id: int, document_id: int, asset_ids: Sequence[int]
    ) -> list[SourceAsset]:
        """Associate project-owned source assets with a newly created document."""
        with self._database.connection() as connection:
            self._ensure_document_belongs_to_project(connection, project_id, document_id)
            for asset_id in asset_ids:
                row = self._get_row(
                    connection, "SELECT project_id FROM source_assets WHERE id = ?", (asset_id,), "source asset"
                )
                if row["project_id"] != project_id:
                    raise KeyError("source asset does not belong to project")
            connection.executemany(
                "UPDATE source_assets SET document_id = ? WHERE id = ?",
                ((document_id, asset_id) for asset_id in asset_ids),
            )
            rows = connection.execute(
                "SELECT * FROM source_assets WHERE document_id = ? ORDER BY id", (document_id,)
            ).fetchall()
        return [self._source_asset_from_row(row) for row in rows]

    def list_source_assets(self, project_id: int) -> list[SourceAsset]:
        """List original sources for one project in upload order."""
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            rows = connection.execute(
                "SELECT * FROM source_assets WHERE project_id = ? ORDER BY id", (project_id,)
            ).fetchall()
        return [self._source_asset_from_row(row) for row in rows]

    def get_source_asset(self, asset_id: int) -> StoredSourceAsset:
        """Return one source asset including its original binary content."""
        with self._database.connection() as connection:
            row = self._get_row(connection, "SELECT * FROM source_assets WHERE id = ?", (asset_id,), "source asset")
        return StoredSourceAsset(asset=self._source_asset_from_row(row), content=row["content"])

    def delete_source_asset(self, asset_id: int) -> None:
        """Delete one retained original source without changing its document."""
        self._delete_by_id("source_assets", asset_id, "source asset")

    def create_project_operation(
        self,
        project_id: int,
        *,
        kind: OperationKind,
        status: OperationStatus = OperationStatus.QUEUED,
        message: str | None = None,
        document_id: int | None = None,
    ) -> ProjectOperation:
        """Create a durable project-workflow status record."""
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            if document_id is not None:
                self._ensure_document_belongs_to_project(connection, project_id, document_id)
            cursor = connection.execute(
                """
                INSERT INTO project_operations (project_id, document_id, kind, status, message)
                VALUES (?, ?, ?, ?, ?)
                """,
                (project_id, document_id, kind.value, status.value, message),
            )
            row = self._get_row(
                connection, "SELECT * FROM project_operations WHERE id = ?", (cursor.lastrowid,), "project operation"
            )
        return self._operation_from_row(row)

    def update_project_operation(
        self,
        operation_id: int,
        *,
        status: OperationStatus,
        message: str | None = None,
        document_id: int | None = None,
    ) -> ProjectOperation:
        """Transition a workflow operation and record its timestamps."""
        with self._database.connection() as connection:
            current = self._get_row(
                connection, "SELECT * FROM project_operations WHERE id = ?", (operation_id,), "project operation"
            )
            if document_id is not None:
                self._ensure_document_belongs_to_project(connection, current["project_id"], document_id)
            started_at = "datetime('now')" if status is OperationStatus.RUNNING else "started_at"
            finished_at = (
                "datetime('now')" if status in {OperationStatus.SUCCEEDED, OperationStatus.FAILED} else "finished_at"
            )
            connection.execute(
                f"""
                UPDATE project_operations
                SET status = ?, message = ?, document_id = COALESCE(?, document_id),
                    started_at = {started_at}, finished_at = {finished_at}
                WHERE id = ?
                """,
                (status.value, message, document_id, operation_id),
            )
            row = self._get_row(
                connection, "SELECT * FROM project_operations WHERE id = ?", (operation_id,), "project operation"
            )
        return self._operation_from_row(row)

    def get_project_operation(self, operation_id: int) -> ProjectOperation:
        """Return one project workflow operation."""
        with self._database.connection() as connection:
            row = self._get_row(
                connection, "SELECT * FROM project_operations WHERE id = ?", (operation_id,), "project operation"
            )
        return self._operation_from_row(row)

    def list_project_operations(self, project_id: int) -> list[ProjectOperation]:
        """List a project's workflow operations, newest first."""
        with self._database.connection() as connection:
            self._ensure_exists(connection, "projects", project_id, "project")
            rows = connection.execute(
                "SELECT * FROM project_operations WHERE project_id = ? ORDER BY id DESC", (project_id,)
            ).fetchall()
        return [self._operation_from_row(row) for row in rows]

    def update_project_profile(
        self,
        project_id: int,
        context_json: str,
        recalculate_jobs: Callable[
            [str, str, str], tuple[str, Sequence[tuple[str, date, date, dict[str, float]]]] | None
        ],
    ) -> Project:
        """Update project context and optionally regenerate partial-document stages.

        ``recalculate_jobs`` receives jobs JSON, context JSON, and document type.
        It may return updated jobs JSON and stage drafts, or ``None`` to leave a
        document unchanged.
        """
        self._validate_json(context_json, "context_json")
        with self._database.connection() as connection:
            project_row = self._get_row(connection, "SELECT * FROM projects WHERE id = ?", (project_id,), "project")
            document_row = connection.execute(
                "SELECT * FROM project_documents WHERE project_id = ?", (project_id,)
            ).fetchone()
            connection.execute("UPDATE projects SET context_json = ? WHERE id = ?", (context_json, project_id))
            if document_row is not None:
                recalculated = recalculate_jobs(document_row["jobs"], context_json, document_row["document_type"])
                if recalculated is not None:
                    jobs, drafts = recalculated
                    self._validate_json(jobs, "jobs")
                    connection.execute("UPDATE project_documents SET jobs = ? WHERE project_id = ?", (jobs, project_id))
                    drafts = self._apply_equipment_overrides(connection, project_id, drafts)
                    connection.execute("DELETE FROM project_stages WHERE project_id = ?", (project_id,))
                    self._insert_stage_drafts(connection, project_id, drafts)
            project_row = self._get_row(
                connection, "SELECT * FROM projects WHERE id = ?", (project_row["id"],), "project"
            )
        return self._project_from_row(project_row)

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
            stage = self._get_row(
                connection,
                "SELECT project_id, name, planned_start_date, planned_end_date FROM project_stages WHERE id = ?",
                (stage_id,),
                "stage",
            )
            existed = connection.execute(
                "SELECT 1 FROM stage_equipment_hours WHERE stage_id = ? AND equipment_name = ?",
                (stage_id, equipment_name),
            ).fetchone() is not None
            connection.execute(
                """
                INSERT INTO stage_equipment_hours (stage_id, equipment_name, machine_hours)
                VALUES (?, ?, ?)
                ON CONFLICT(stage_id, equipment_name)
                DO UPDATE SET machine_hours = excluded.machine_hours
                """,
                (stage_id, equipment_name, machine_hours),
            )
            is_manual_stage = connection.execute(
                """
                SELECT 1 FROM manual_project_stages
                WHERE project_id = ? AND name = ? AND planned_start_date = ? AND planned_end_date = ?
                """,
                (stage["project_id"], stage["name"], stage["planned_start_date"], stage["planned_end_date"]),
            ).fetchone() is not None
            if is_manual_stage or not existed:
                connection.execute(
                    """
                    INSERT INTO manual_stage_equipment
                        (project_id, stage_name, planned_start_date, planned_end_date, equipment_name, machine_hours)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(project_id, stage_name, planned_start_date, planned_end_date, equipment_name)
                    DO UPDATE SET machine_hours = excluded.machine_hours
                    """,
                    (
                        stage["project_id"], stage["name"], stage["planned_start_date"], stage["planned_end_date"],
                        equipment_name, machine_hours,
                    ),
                )
                connection.execute(
                    """
                    DELETE FROM suppressed_stage_equipment
                    WHERE project_id = ? AND stage_name = ? AND planned_start_date = ? AND planned_end_date = ?
                      AND equipment_name = ?
                    """,
                    (
                        stage["project_id"], stage["name"], stage["planned_start_date"], stage["planned_end_date"],
                        equipment_name,
                    ),
                )
        return StageEquipmentHours(stage_id, equipment_name, machine_hours)

    def set_stage_equipment_override(self, stage_id: int, equipment_name: str, machine_hours: float) -> None:
        """Persist a manual value across profile-driven stage regeneration."""
        self._validate_non_empty(equipment_name, "equipment_name")
        if machine_hours <= 0:
            raise ValueError("machine_hours must be greater than zero")
        with self._database.connection() as connection:
            stage = self._get_row(
                connection,
                "SELECT project_id, name, planned_start_date, planned_end_date FROM project_stages WHERE id = ?",
                (stage_id,),
                "stage",
            )
            connection.execute(
                """
                INSERT INTO stage_equipment_overrides
                    (project_id, stage_name, planned_start_date, planned_end_date, equipment_name, machine_hours)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, stage_name, planned_start_date, planned_end_date, equipment_name)
                DO UPDATE SET machine_hours = excluded.machine_hours
                """,
                (
                    stage["project_id"], stage["name"], stage["planned_start_date"], stage["planned_end_date"],
                    equipment_name, machine_hours,
                ),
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
        return StageEquipmentHours(row["stage_id"], row["equipment_name"], row["machine_hours"])

    def list_stage_equipment_hours(self, stage_id: int) -> list[StageEquipmentHours]:
        """Return all planned machine-hour values for a stage.

        Raises:
            KeyError: If the stage does not exist.
        """
        with self._database.connection() as connection:
            self._ensure_exists(connection, "project_stages", stage_id, "stage")
            rows = connection.execute(
                "SELECT * FROM stage_equipment_hours WHERE stage_id = ? ORDER BY equipment_name", (stage_id,)
            ).fetchall()
        return [StageEquipmentHours(row["stage_id"], row["equipment_name"], row["machine_hours"]) for row in rows]

    def delete_stage_equipment_hours(self, stage_id: int, equipment_name: str) -> None:
        """Delete planned hours for one equipment type from a stage.

        Raises:
            KeyError: If the machine-hour record does not exist.
        """
        with self._database.connection() as connection:
            stage = self._get_row(
                connection,
                "SELECT project_id, name, planned_start_date, planned_end_date FROM project_stages WHERE id = ?",
                (stage_id,),
                "stage",
            )
            cursor = connection.execute(
                "DELETE FROM stage_equipment_hours WHERE stage_id = ? AND equipment_name = ?",
                (stage_id, equipment_name),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"stage equipment hours ({stage_id}, {equipment_name!r}) do not exist")
            manual_equipment = connection.execute(
                """
                SELECT 1 FROM manual_stage_equipment
                WHERE project_id = ? AND stage_name = ? AND planned_start_date = ? AND planned_end_date = ?
                  AND equipment_name = ?
                """,
                (
                    stage["project_id"],
                    stage["name"],
                    stage["planned_start_date"],
                    stage["planned_end_date"],
                    equipment_name,
                ),
            ).fetchone() is not None
            connection.execute(
                """
                DELETE FROM manual_stage_equipment
                WHERE project_id = ? AND stage_name = ? AND planned_start_date = ? AND planned_end_date = ?
                  AND equipment_name = ?
                """,
                (
                    stage["project_id"],
                    stage["name"],
                    stage["planned_start_date"],
                    stage["planned_end_date"],
                    equipment_name,
                ),
            )
            if not manual_equipment:
                connection.execute(
                    """
                    INSERT INTO suppressed_stage_equipment
                        (project_id, stage_name, planned_start_date, planned_end_date, equipment_name)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(project_id, stage_name, planned_start_date, planned_end_date, equipment_name) DO NOTHING
                    """,
                    (
                        stage["project_id"],
                        stage["name"],
                        stage["planned_start_date"],
                        stage["planned_end_date"],
                        equipment_name,
                    ),
                )

    def get_stage_details(self, stage_id: int) -> StageWithEquipmentHours:
        """Return a stage together with all configured machine-hour values."""
        return StageWithEquipmentHours(self.get_stage(stage_id), self.list_stage_equipment_hours(stage_id))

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
            connection.executemany(
                """
                INSERT INTO fact_detections (fact_id, equipment_name, x_min, y_min, x_max, y_max)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [(fact_id, detection.equipment_name, *detection.bbox) for detection in detections],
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
            row = self._get_row(connection, "SELECT media_type, image FROM facts WHERE id = ?", (fact_id,), "fact")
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
            f"SELECT id, project_id, captured_at FROM facts WHERE {' AND '.join(conditions)} ORDER BY captured_at, id"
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

    @classmethod
    def _insert_stage_drafts(
        cls,
        connection: sqlite3.Connection,
        project_id: int,
        drafts: Sequence[tuple[str, date, date, dict[str, float]]],
    ) -> None:
        """Insert validated stages and their equipment requirements atomically."""
        for name, start_date, end_date, equipment_hours in drafts:
            cls._validate_stage_values(name, start_date, end_date)
            cursor = connection.execute(
                """
                INSERT INTO project_stages (project_id, name, planned_start_date, planned_end_date)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, name, start_date.isoformat(), end_date.isoformat()),
            )
            stage_id = int(cursor.lastrowid)
            for equipment_name, machine_hours in equipment_hours.items():
                cls._validate_non_empty(equipment_name, "equipment_name")
                if machine_hours <= 0:
                    raise ValueError("machine_hours must be greater than zero")
                connection.execute(
                    """
                    INSERT INTO stage_equipment_hours (stage_id, equipment_name, machine_hours)
                    VALUES (?, ?, ?)
                    """,
                    (stage_id, equipment_name, machine_hours),
                )

    @staticmethod
    def _apply_equipment_overrides(
        connection: sqlite3.Connection,
        project_id: int,
        drafts: Sequence[tuple[str, date, date, dict[str, float]]],
    ) -> list[tuple[str, date, date, dict[str, float]]]:
        """Apply manual values and entities to the generated stage drafts."""
        structure_rows = connection.execute(
            """
            SELECT source_name, source_start_date, source_end_date, name, planned_start_date, planned_end_date
            FROM generated_stage_structure_overrides
            WHERE project_id = ?
            """,
            (project_id,),
        ).fetchall()
        structures = {
            (
                row["source_name"],
                date.fromisoformat(row["source_start_date"]),
                date.fromisoformat(row["source_end_date"]),
            ): (row["name"], date.fromisoformat(row["planned_start_date"]), date.fromisoformat(row["planned_end_date"]))
            for row in structure_rows
        }
        rows = connection.execute(
            """
            SELECT stage_name, planned_start_date, planned_end_date, equipment_name, machine_hours
            FROM stage_equipment_overrides
            WHERE project_id = ?
            """,
            (project_id,),
        ).fetchall()
        overrides = {
            (
                row["stage_name"],
                date.fromisoformat(row["planned_start_date"]),
                date.fromisoformat(row["planned_end_date"]),
                row["equipment_name"],
            ): row["machine_hours"]
            for row in rows
        }
        combined = {
            structures.get((name, start_date, end_date), (name, start_date, end_date)): {
                equipment_name: overrides.get(
                    (*structures.get((name, start_date, end_date), (name, start_date, end_date)), equipment_name),
                    machine_hours,
                )
                for equipment_name, machine_hours in equipment_hours.items()
            }
            for name, start_date, end_date, equipment_hours in drafts
        }
        manual_stages = connection.execute(
            """
            SELECT name, planned_start_date, planned_end_date
            FROM manual_project_stages
            WHERE project_id = ?
            """,
            (project_id,),
        ).fetchall()
        for stage in manual_stages:
            key = (
                stage["name"],
                date.fromisoformat(stage["planned_start_date"]),
                date.fromisoformat(stage["planned_end_date"]),
            )
            combined.setdefault(key, {})
        manual_equipment = connection.execute(
            """
            SELECT stage_name, planned_start_date, planned_end_date, equipment_name, machine_hours
            FROM manual_stage_equipment
            WHERE project_id = ?
            """,
            (project_id,),
        ).fetchall()
        for equipment in manual_equipment:
            key = (
                equipment["stage_name"],
                date.fromisoformat(equipment["planned_start_date"]),
                date.fromisoformat(equipment["planned_end_date"]),
            )
            combined.setdefault(key, {})[equipment["equipment_name"]] = equipment["machine_hours"]
        suppressed_stages = connection.execute(
            """
            SELECT name, planned_start_date, planned_end_date
            FROM suppressed_project_stages
            WHERE project_id = ?
            """,
            (project_id,),
        ).fetchall()
        for stage in suppressed_stages:
            combined.pop(
                (
                    stage["name"],
                    date.fromisoformat(stage["planned_start_date"]),
                    date.fromisoformat(stage["planned_end_date"]),
                ),
                None,
            )
        suppressed_equipment = connection.execute(
            """
            SELECT stage_name, planned_start_date, planned_end_date, equipment_name
            FROM suppressed_stage_equipment
            WHERE project_id = ?
            """,
            (project_id,),
        ).fetchall()
        for equipment in suppressed_equipment:
            key = (
                equipment["stage_name"],
                date.fromisoformat(equipment["planned_start_date"]),
                date.fromisoformat(equipment["planned_end_date"]),
            )
            if key in combined:
                combined[key].pop(equipment["equipment_name"], None)
        return [(name, start_date, end_date, equipment) for (name, start_date, end_date), equipment in combined.items()]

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
    def _ensure_document_belongs_to_project(
        connection: sqlite3.Connection, project_id: int, document_id: int
    ) -> None:
        """Ensure a referenced document is owned by the current project."""
        row = connection.execute(
            "SELECT 1 FROM project_documents WHERE id = ? AND project_id = ?", (document_id, project_id)
        ).fetchone()
        if row is None:
            raise KeyError(f"project document {document_id} does not belong to project {project_id}")

    @staticmethod
    def _validate_non_empty(value: str, field_name: str) -> None:
        """Ensure a text value contains a non-whitespace character."""
        if not value.strip():
            raise ValueError(f"{field_name} must not be empty")

    @staticmethod
    def _validate_json(value: str, field_name: str) -> None:
        """Ensure a string is valid JSON before it reaches the database."""
        try:
            json.loads(value)
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError(f"{field_name} must be valid JSON") from error

    @classmethod
    def _validate_timezone(cls, value: str) -> None:
        """Ensure a project timezone is a non-empty IANA timezone name."""
        cls._validate_non_empty(value, "timezone")
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timezone must be a valid IANA timezone") from error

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
        """Deserialize a SQLite timestamp as a timezone-aware datetime."""
        parsed = datetime.fromisoformat(value)
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed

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
    def _document_from_row(row: sqlite3.Row) -> ProjectDocument:
        """Convert a project_documents row into its public model."""
        return ProjectDocument(
            id=row["id"],
            project_id=row["project_id"],
            name=row["name"],
            document_type=row["document_type"],
            jobs=row["jobs"],
        )

    @classmethod
    def _source_asset_from_row(cls, row: sqlite3.Row) -> SourceAsset:
        """Convert a source-assets row into public metadata."""
        return SourceAsset(
            id=row["id"],
            project_id=row["project_id"],
            document_id=row["document_id"],
            kind=SourceAssetKind(row["kind"]),
            filename=row["filename"],
            media_type=row["media_type"],
            created_at=cls._parse_datetime(row["created_at"]),
        )

    @classmethod
    def _operation_from_row(cls, row: sqlite3.Row) -> ProjectOperation:
        """Convert an operations row into an immutable public model."""
        return ProjectOperation(
            id=row["id"],
            project_id=row["project_id"],
            document_id=row["document_id"],
            kind=OperationKind(row["kind"]),
            status=OperationStatus(row["status"]),
            message=row["message"],
            created_at=cls._parse_datetime(row["created_at"]),
            started_at=cls._parse_datetime(row["started_at"]) if row["started_at"] else None,
            finished_at=cls._parse_datetime(row["finished_at"]) if row["finished_at"] else None,
        )

    @staticmethod
    def _stage_from_row(row: sqlite3.Row) -> ProjectStage:
        """Convert a project_stages row into its public model."""
        return ProjectStage(
            row["id"],
            row["project_id"],
            row["name"],
            date.fromisoformat(row["planned_start_date"]),
            date.fromisoformat(row["planned_end_date"]),
        )

    @staticmethod
    def _detection_from_row(row: sqlite3.Row) -> FactDetection:
        """Convert a fact_detections row into its public model."""
        return FactDetection(
            row["id"],
            row["fact_id"],
            row["equipment_name"],
            (row["x_min"], row["y_min"], row["x_max"], row["y_max"]),
        )
