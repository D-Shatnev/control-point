"""JSON-compatible mapping for PPR domain models, separated from file I/O."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from control_point.ppr.models import PPR, Allocation, Job, ResourceKind, Task, Units


class PPRJsonCodec:
    """Convert PPR domain models to and from stable JSON-compatible dictionaries."""

    @staticmethod
    def ppr_to_dict(ppr: PPR) -> dict[str, Any]:
        """Map a PPR document to its persistence representation."""
        return {
            "name": ppr.name,
            "document_type": ppr.document_type.value if ppr.document_type else None,
            "start_datetime": PPRJsonCodec._datetime_to_string(ppr.start_datetime),
            "stop_datetime": PPRJsonCodec._datetime_to_string(ppr.stop_datetime),
            "jobs": [PPRJsonCodec.job_to_dict(job) for job in ppr.jobs],
        }

    @staticmethod
    def job_to_dict(job: Job) -> dict[str, Any]:
        """Map one job to its persistence representation."""
        return {
            "name": job.name,
            "matched_catalog_code": job.matched_catalog_code,
            "start_datetime": PPRJsonCodec._datetime_to_string(job.start_datetime),
            "stop_datetime": PPRJsonCodec._datetime_to_string(job.stop_datetime),
            "tasks": [PPRJsonCodec.task_to_dict(task) for task in job.tasks],
            "uid": job.uid,
        }

    @staticmethod
    def task_to_dict(task: Task) -> dict[str, Any]:
        """Map one task to its persistence representation."""
        return {
            "name": task.name,
            "unit": task.unit.label if task.unit else None,
            "volume": task.volume,
            "measure_multiplier": task.measure_multiplier,
            "sequence_order": task.sequence_order,
            "start_datetime": PPRJsonCodec._datetime_to_string(task.start_datetime),
            "stop_datetime": PPRJsonCodec._datetime_to_string(task.stop_datetime),
            "allocations": [PPRJsonCodec.allocation_to_dict(allocation) for allocation in task.allocations],
        }

    @staticmethod
    def allocation_to_dict(allocation: Allocation) -> dict[str, Any]:
        """Map one allocation to its persistence representation."""
        return {
            "resource_name": allocation.resource_name,
            "resource_kind": allocation.resource_kind.value,
            "quantity": allocation.quantity,
            "standard": allocation.standard,
            "unit": allocation.unit.label if allocation.unit else None,
            "start_datetime": PPRJsonCodec._datetime_to_string(allocation.start_datetime),
            "stop_datetime": PPRJsonCodec._datetime_to_string(allocation.stop_datetime),
        }

    @staticmethod
    def dict_to_ppr(data: dict[str, Any]) -> PPR:
        """Build a PPR document from its persistence representation."""
        return PPR.model_validate(data)

    @staticmethod
    def dict_to_job(data: dict[str, Any]) -> Job:
        """Build one job from its persistence representation."""
        if not data.get("uid"):
            data = {**data, "uid": uuid4().hex}
        return Job.model_validate(data)

    @staticmethod
    def dict_to_task(data: dict[str, Any]) -> Task:
        """Build one task while accepting the existing unit label contract."""
        return Task(
            name=data["name"],
            unit=Units.get_unit_by_label(data.get("unit")),
            volume=data.get("volume"),
            measure_multiplier=PPRJsonCodec._float_or_none(data.get("measure_multiplier")),
            sequence_order=data.get("sequence_order"),
            start_datetime=PPRJsonCodec._parse_datetime(data.get("start_datetime")),
            stop_datetime=PPRJsonCodec._parse_datetime(data.get("stop_datetime")),
            allocations=[PPRJsonCodec.dict_to_allocation(item) for item in data.get("allocations", [])],
        )

    @staticmethod
    def dict_to_allocation(data: dict[str, Any]) -> Allocation:
        """Build one allocation while retaining case-insensitive resource kinds."""
        return Allocation(
            resource_name=data["resource_name"],
            resource_kind=ResourceKind(data["resource_kind"].lower()),
            quantity=data.get("quantity"),
            standard=data.get("standard"),
            unit=Units.get_unit_by_label(data.get("unit")),
            start_datetime=PPRJsonCodec._parse_datetime(data.get("start_datetime")),
            stop_datetime=PPRJsonCodec._parse_datetime(data.get("stop_datetime")),
        )

    @staticmethod
    def _datetime_to_string(value: datetime | None) -> str | None:
        """Return the persistence representation for an optional datetime."""
        return value.isoformat() if value else None

    @staticmethod
    def _float_or_none(value: object) -> float | None:
        """Convert numeric persistence values without treating zero as absent."""
        return float(value) if value is not None else None

    @staticmethod
    def _parse_datetime(value: str | None) -> datetime | None:
        """Parse the persistence representation for an optional datetime."""
        return datetime.fromisoformat(value) if value is not None else None
