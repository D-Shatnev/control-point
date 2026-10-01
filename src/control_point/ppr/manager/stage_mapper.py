"""Map PPR jobs, tasks, and allocations to persistence-ready stage drafts."""

from __future__ import annotations

from datetime import date

from control_point.equipment_matcher import match_equipment_class
from control_point.ppr.models import Job, ResourceKind, Units

_EQUIPMENT_UNITS = (Units.MAN_HOUR, Units.MACH_HOUR)
_DEFAULT_MACHINE_HOURS = 0.1

# (stage_key, name, planned_start_date, planned_end_date, equipment_hours)
StageDraft = tuple[str, str, date, date, dict[str, float]]


def job_to_stage_draft(job: Job) -> StageDraft | None:
    """Assemble a draft stage from a single Job.

    Returns ``None`` if the Job does not have a start/stop datetime and cannot
    become a stage.
    """
    if job.start_datetime is None or job.stop_datetime is None:
        return None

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

    return (
        job.uid,
        job.name,
        job.start_datetime.date(),
        job.stop_datetime.date(),
        hours,
    )


def jobs_to_stage_drafts(jobs: list[Job]) -> list[StageDraft]:
    """Collect drafts of stages, skipping jobs without dates."""
    drafts = []
    for job in jobs:
        draft = job_to_stage_draft(job)
        if draft is not None:
            drafts.append(draft)
    return drafts
