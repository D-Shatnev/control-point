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
