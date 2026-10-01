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


def _positive_environment_int(name: str, default: int) -> int:
    """Read one positive integer setting with a safe, explicit default."""
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


def get_max_upload_bytes() -> int:
    """Return the maximum accepted size of one uploaded source file."""
    return _positive_environment_int("CONTROL_POINT_MAX_UPLOAD_BYTES", 20 * 1024 * 1024)


def get_max_image_pixels() -> int:
    """Return the maximum accepted decoded image area."""
    return _positive_environment_int("CONTROL_POINT_MAX_IMAGE_PIXELS", 40_000_000)


def get_max_frames_per_request() -> int:
    """Return the upper bound for frames accepted by one analysis request."""
    return _positive_environment_int("CONTROL_POINT_MAX_FRAMES_PER_REQUEST", 1000)


def get_max_concurrent_operations() -> int:
    """Return the number of heavy project workflows allowed in one process."""
    return _positive_environment_int("CONTROL_POINT_MAX_CONCURRENT_OPERATIONS", 2)
