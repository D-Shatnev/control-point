"""Tests for side-effect-free application configuration helpers."""

from __future__ import annotations

import os

from control_point.constants import get_database_path, get_input_data_dir, load_environment


def test_environment_is_read_when_a_setting_is_requested(monkeypatch) -> None:
    """Settings reflect the current process environment instead of import-time snapshots."""
    monkeypatch.setenv("CONTROL_POINT_DB_PATH", "runtime.sqlite3")
    monkeypatch.setenv("INPUT_DATA_DIR", "runtime-input")

    assert get_database_path().as_posix() == "runtime.sqlite3"
    assert get_input_data_dir().as_posix() == "runtime-input"


def test_environment_loader_does_not_override_process_values(monkeypatch) -> None:
    """Explicit process configuration has precedence over values in a dotenv file."""
    monkeypatch.setenv("VLLM_API_KEY", "configured-by-process")

    load_environment()

    assert os.environ["VLLM_API_KEY"] == "configured-by-process"
