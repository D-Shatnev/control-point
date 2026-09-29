import json

from datetime import datetime
from pathlib import Path

from control_point.ppr.models import (
    PPR, Job, Task, Allocation,
    PPRType, ResourceKind, ObjectType, Units
)

class PPRManager:
    @staticmethod
    def save_ppr(ppr: PPR, path: str | Path) -> None:
        path = Path(path)
        data = PPRManager.ppr_to_dict(ppr)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

    @staticmethod
    def ppr_to_dict(ppr: PPR) -> dict:
        data = {
            "name": ppr.name,
            "document_type": ppr.document_type.value if ppr.document_type else None,
            "start_datetime": ppr.start_datetime.isoformat() if ppr.start_datetime else None,
            "stop_datetime": ppr.stop_datetime.isoformat() if ppr.stop_datetime else None,
            "jobs": [PPRManager.job_to_dict(j) for j in ppr.jobs],
        }
        return data

    @staticmethod
    def job_to_dict(job: Job) -> dict:
        return {
            "name": job.name,
            "matched_catalog_code": job.matched_catalog_code,
            "start_datetime": job.start_datetime.isoformat() if job.start_datetime else None,
            "stop_datetime": job.stop_datetime.isoformat() if job.stop_datetime else None,
            "tasks": [PPRManager.task_to_dict(t) for t in job.tasks],
        }

    @staticmethod
    def task_to_dict(task: Task) -> dict:
        return {
            "name": task.name,
            "unit": task.unit.label if task.unit else None,
            "volume": task.volume,
            "measure_multiplier": task.measure_multiplier,
            "sequence_order": task.sequence_order,
            "start_datetime": task.start_datetime.isoformat() if task.start_datetime else None,
            "stop_datetime": task.stop_datetime.isoformat() if task.stop_datetime else None,
            "allocations": [PPRManager.allocation_to_dict(a) for a in task.allocations],
        }

    @staticmethod
    def allocation_to_dict(allocation: Allocation) -> dict:
        return {
            "resource_name": allocation.resource_name,
            "resource_kind": allocation.resource_kind.value,
            "quantity": allocation.quantity,
            "standard": allocation.standard,
            "unit": allocation.unit.label if allocation.unit else None,
            "start_datetime": (
                allocation.start_datetime.isoformat()
                if allocation.start_datetime else None
            ),
            "stop_datetime": (
                allocation.stop_datetime.isoformat()
                if allocation.stop_datetime else None
            ),
        }

    @staticmethod
    def load_ppr(path: str | Path) -> PPR:
        path = Path(path)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return PPRManager.dict_to_ppr(data)

    @staticmethod
    def dict_to_ppr(data: dict) -> PPR:
        return PPR.model_validate(data)

    @staticmethod
    def dict_to_job(data: dict) -> Job:
        return Job.model_validate(data)

    @staticmethod
    def dict_to_task(data: dict) -> Task:
        return Task(
            name=data["name"],
            unit=Units.get_unit_by_label(data.get("unit")),
            volume=data.get("volume"),
            measure_multiplier=float(data["measure_multiplier"]) if data.get("measure_multiplier") else None,
            sequence_order=data.get("sequence_order"),
            start_datetime=PPRManager._parse_datetime(data.get("start_datetime")),
            stop_datetime=PPRManager._parse_datetime(data.get("stop_datetime")),
            allocations=[PPRManager.dict_to_allocation(a) for a in data.get("allocations", [])],
        )

    @staticmethod
    def dict_to_allocation(data: dict) -> Allocation:
        return Allocation(
            resource_name=data["resource_name"],
            resource_kind=ResourceKind(data["resource_kind"].lower()),
            quantity=data.get("quantity"),
            standard=data.get("standard"),
            unit=Units.get_unit_by_label(data.get("unit")),
            start_datetime=PPRManager._parse_datetime(data.get("start_datetime")),
            stop_datetime=PPRManager._parse_datetime(data.get("stop_datetime")),
        )

    @staticmethod
    def _parse_datetime(value: str | None) -> datetime | None:
        if value is None:
            return None
        return datetime.fromisoformat(value)