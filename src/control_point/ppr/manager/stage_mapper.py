"""Map PPR jobs, tasks, and allocations to persistence-ready stage drafts."""

from __future__ import annotations

from datetime import date

from control_point.ppr.models import Job, ResourceKind, Units
from control_point.equipment_matcher import match_equipment_class

_EQUIPMENT_UNITS = (Units.MAN_HOUR, Units.MACH_HOUR)
_DEFAULT_MACHINE_HOURS = 0.1

# (name, planned_start_date, planned_end_date, equipment_hours)
StageDraft = tuple[str, date, date, dict[str, float]]


class PPRStageMappingError(ValueError):
    """Raised when a PPR job cannot form a valid project baseline stage."""


def job_to_stage_draft(job: Job) -> StageDraft:
    """Map one dated PPR job to the stage persistence contract."""
    if job.start_datetime is None or job.stop_datetime is None:
        raise PPRStageMappingError(f"Job {job.name!r} cannot become a project stage without start and stop datetimes")
    hours: dict[str, float] = {}
    for task in job.tasks:
        for alloc in task.allocations:
            if alloc.resource_kind != ResourceKind.MACHINERY:
                continue
            if alloc.unit not in _EQUIPMENT_UNITS:
                continue
            eq_class = match_equipment_class(alloc.resource_name)
            if eq_class is None:
                continue
            value = alloc.quantity if alloc.quantity is not None else _DEFAULT_MACHINE_HOURS
            if value == 0:
                continue
            key = eq_class.value
            hours[key] = hours.get(key, 0.0) + value
    return (job.name, job.start_datetime.date(), job.stop_datetime.date(), hours)


def jobs_to_stage_drafts(jobs: list[Job]) -> list[StageDraft]:
    """Map all PPR jobs to baseline stage drafts."""
    return [job_to_stage_draft(job) for job in jobs]
