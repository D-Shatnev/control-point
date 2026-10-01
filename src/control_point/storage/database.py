"""SQLite connection and schema initialization helpers."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from control_point.constants import get_database_path


class Database:
    """Create configured SQLite connections for the control point storage."""

    def __init__(self, path: str | Path) -> None:
        """Store the database file path.

        Args:
            path: SQLite database file to create or open.
        """
        self.path = Path(path)

    def initialize(self) -> None:
        """Create the database schema when it does not already exist."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        schema_path = Path(__file__).with_name("schema.sql")
        with self.connection() as connection:
            connection.executescript(schema_path.read_text(encoding="utf-8"))
            self._migrate_equipment_overrides(connection)

    @staticmethod
    def _migrate_equipment_overrides(connection: sqlite3.Connection) -> None:
        """Add stage dates to legacy manual-equipment override keys."""
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(stage_equipment_overrides)").fetchall()
        }
        if "planned_start_date" in columns:
            return
        connection.executescript(
            """
            ALTER TABLE stage_equipment_overrides RENAME TO stage_equipment_overrides_legacy;
            CREATE TABLE stage_equipment_overrides (
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                stage_name TEXT NOT NULL CHECK (length(trim(stage_name)) > 0),
                planned_start_date TEXT NOT NULL,
                planned_end_date TEXT NOT NULL,
                equipment_name TEXT NOT NULL CHECK (length(trim(equipment_name)) > 0),
                machine_hours REAL NOT NULL CHECK (machine_hours > 0),
                PRIMARY KEY (project_id, stage_name, planned_start_date, planned_end_date, equipment_name)
            );
            INSERT INTO stage_equipment_overrides
                (project_id, stage_name, planned_start_date, planned_end_date, equipment_name, machine_hours)
            SELECT legacy.project_id, legacy.stage_name, stage.planned_start_date, stage.planned_end_date,
                   legacy.equipment_name, legacy.machine_hours
            FROM stage_equipment_overrides_legacy AS legacy
            JOIN project_stages AS stage
              ON stage.project_id = legacy.project_id AND stage.name = legacy.stage_name;
            DROP TABLE stage_equipment_overrides_legacy;
            """
        )

    @contextmanager
    def connection(self) -> Generator[sqlite3.Connection]:
        """Yield a configured connection and close it after the transaction."""
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

def get_db() -> Database:
    """Return a database access object"""
    if hasattr(get_db, "cache"):
        return get_db.cache
    db = Database(get_database_path())
    db.initialize()
    get_db.cache = db
    return db
