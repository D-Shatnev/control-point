"""Compatibility facade for PPR JSON file persistence and domain serialization."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from control_point.ppr.manager.serialization import PPRJsonCodec
from control_point.ppr.models import PPR, Allocation, Job, Task


class PPRManager:
    """Persist PPR documents while retaining the historical static mapping API."""

    @staticmethod
    def save_ppr(ppr: PPR, path: str | Path) -> None:
        """Write one PPR document as UTF-8 JSON."""
        with Path(path).open("w", encoding="utf-8") as output:
            json.dump(PPRJsonCodec.ppr_to_dict(ppr), output, ensure_ascii=False, indent=4)

    @staticmethod
    def load_ppr(path: str | Path) -> PPR:
        """Read one PPR document from UTF-8 JSON."""
        with Path(path).open(encoding="utf-8") as source:
            return PPRJsonCodec.dict_to_ppr(json.load(source))

    @staticmethod
    def ppr_to_dict(ppr: PPR) -> dict[str, Any]:
        """Map a PPR document to a JSON-compatible dictionary."""
        return PPRJsonCodec.ppr_to_dict(ppr)

    @staticmethod
    def job_to_dict(job: Job) -> dict[str, Any]:
        """Map a job to a JSON-compatible dictionary."""
        return PPRJsonCodec.job_to_dict(job)

    @staticmethod
    def task_to_dict(task: Task) -> dict[str, Any]:
        """Map a task to a JSON-compatible dictionary."""
        return PPRJsonCodec.task_to_dict(task)

    @staticmethod
    def allocation_to_dict(allocation: Allocation) -> dict[str, Any]:
        """Map an allocation to a JSON-compatible dictionary."""
        return PPRJsonCodec.allocation_to_dict(allocation)

    @staticmethod
    def dict_to_ppr(data: dict[str, Any]) -> PPR:
        """Build a PPR document from a JSON-compatible dictionary."""
        return PPRJsonCodec.dict_to_ppr(data)

    @staticmethod
    def dict_to_job(data: dict[str, Any]) -> Job:
        """Build a job from a JSON-compatible dictionary."""
        return PPRJsonCodec.dict_to_job(data)

    @staticmethod
    def dict_to_task(data: dict[str, Any]) -> Task:
        """Build a task from a JSON-compatible dictionary."""
        return PPRJsonCodec.dict_to_task(data)

    @staticmethod
    def dict_to_allocation(data: dict[str, Any]) -> Allocation:
        """Build an allocation from a JSON-compatible dictionary."""
        return PPRJsonCodec.dict_to_allocation(data)
