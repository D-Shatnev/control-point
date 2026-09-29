"""Explicit process configuration helpers without import-time side effects."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


def load_environment() -> None:
    """Load an optional ``.env`` file without overriding process variables."""
    load_dotenv(override=False)


def get_database_path() -> Path:
    """Return the SQLite database path configured for this process."""
    return Path(os.getenv("CONTROL_POINT_DB_PATH", "data/db/control_point.db"))


def get_input_data_dir() -> Path:
    """Return the directory where uploaded project files are stored."""
    return Path(os.getenv("INPUT_DATA_DIR", "data/input"))


def get_tables_detection_model_path() -> str | None:
    """Return the optional table-page classifier checkpoint path."""
    return os.getenv("TABLES_DETECTION_MODEL_PATH")


def get_tables_detector_device() -> str:
    """Return the Torch device used for table-page classification."""
    return os.getenv("TABLES_DETECTOR_DEVICE", "cpu")
