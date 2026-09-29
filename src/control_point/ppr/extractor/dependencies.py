"""Mutable dependencies shared by one PPR PDF extraction run."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class PPRDeps:
    """PDF context and guarded tool state passed to the extraction agent."""

    pdf_path: Path
    tables_map: dict[int, bool] = field(default_factory=dict)
    invalid_attempts: int = 0
    call_history: set[str] = field(default_factory=set)
