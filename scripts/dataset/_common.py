"""Provide shared paths and environment loading for dataset preparation scripts.

The dataset workspace intentionally lives outside tracked project files. It
contains downloaded source datasets and generated review artifacts, which can
be large or machine-specific. This module resolves that workspace consistently
for every dataset pipeline command.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

DATASET_WORKSPACE_ENV_VAR = "DATASET_WORKSPACE"
"""Environment variable containing the dataset workspace path."""

PROJECT_ROOT = Path(__file__).resolve().parents[2]
"""Absolute path to the repository root."""

DEFAULT_WORKSPACE = PROJECT_ROOT / "data" / "input"
"""Workspace used when no explicit location is configured."""


def load_project_environment() -> None:
    """Load the closest project environment file without overwriting shell values.

    Values exported by the caller take precedence over values stored in
    .env. This makes commands configurable in CI and keeps the same
    behaviour as the training scripts.
    """
    dotenv_path = find_dotenv(usecwd=True)
    if dotenv_path:
        load_dotenv(dotenv_path, override=False)


def workspace_root(workspace: Path | str | None = None) -> Path:
    """Resolve an explicit or configured dataset workspace path.

    Args:
        workspace: Explicit workspace path. When omitted, the environment
            variable DATASET_WORKSPACE is used. If neither is provided, the
            default workspace is returned.

    Returns:
        An absolute, user-expanded workspace path. The directory is not created
        or validated here because commands have different input/output needs.
    """
    if workspace is not None:
        return Path(workspace).expanduser().resolve()

    load_project_environment()
    configured_workspace = os.getenv(DATASET_WORKSPACE_ENV_VAR)
    return Path(configured_workspace).expanduser().resolve() if configured_workspace else DEFAULT_WORKSPACE


def duplicate_artifact_paths(
    workspace_option: Path | None, merged_option: Path | None, comparison_option: Path | None
) -> tuple[Path, Path, Path]:
    """Resolve common paths used by duplicate-remediation commands.

    Args:
        workspace_option: Optional dataset workspace path.
        merged_option: Optional merged dataset directory path.
        comparison_option: Optional duplicate comparison report path.

    Returns:
        Workspace, merged dataset directory and comparison report paths.
    """
    workspace = workspace_root(workspace_option)
    merged_directory = merged_option.resolve() if merged_option else workspace / "merged_yolo"
    comparison_path = (
        comparison_option.resolve()
        if comparison_option
        else workspace / "duplicate_audit" / "annotation_comparison.json"
    )
    return workspace, merged_directory, comparison_path
