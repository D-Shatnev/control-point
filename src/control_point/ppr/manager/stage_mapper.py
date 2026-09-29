"""Маппинг PPR-домена (Job/Task/Allocation) в данные для записи stage."""

from __future__ import annotations

from datetime import date

from control_point.ppr.models import Job, ResourceKind, Units


_EQUIPMENT_UNITS = (Units.MAN_HOUR, Units.MACH_HOUR)
_DEFAULT_MACHINE_HOURS = 0.1

# (name, planned_start_date, planned_end_date, equipment_hours)
StageDraft = tuple[str, date, date, dict[str, float]]


def job_to_stage_draft(job: Job) -> StageDraft:
    hours: dict[str, float] = {}
    for task in job.tasks:
        for alloc in task.allocations:
            if alloc.resource_kind != ResourceKind.MACHINERY:
                continue
            if alloc.unit not in _EQUIPMENT_UNITS:
                continue
            value = alloc.quantity if alloc.quantity is not None else _DEFAULT_MACHINE_HOURS
            if value == 0:
                continue
            hours[alloc.resource_name] = hours.get(alloc.resource_name, 0.0) + value

    return (
        job.name,
        job.start_datetime.date(),
        job.stop_datetime.date(),
        hours,
    )


def jobs_to_stage_drafts(jobs: list[Job]) -> list[StageDraft]:
    return [job_to_stage_draft(job) for job in jobs]