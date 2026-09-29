"""Tests for mapping validated PPR jobs into project baseline stage drafts."""

from datetime import datetime

import pytest

from control_point.ppr.manager.stage_mapper import PPRStageMappingError, job_to_stage_draft
from control_point.ppr.models import Allocation, Job, ResourceKind, Task, Units


def test_job_to_stage_draft_accumulates_machine_hours() -> None:
    """Only machinery allocations measured in configured time units enter the stage baseline."""
    job = Job(
        name="Foundation",
        start_datetime=datetime(2026, 1, 2),
        stop_datetime=datetime(2026, 1, 5),
        tasks=[
            Task(
                name="Task",
                unit=Units.M2,
                allocations=[
                    Allocation(
                        resource_name="Excavator",
                        resource_kind=ResourceKind.MACHINERY,
                        quantity=4.5,
                        unit=Units.MACH_HOUR,
                    ),
                    Allocation(
                        resource_name="Concrete",
                        resource_kind=ResourceKind.MATERIAL,
                        quantity=12,
                        unit=Units.M3,
                    ),
                ],
            )
        ],
    )

    assert job_to_stage_draft(job) == (
        "Foundation",
        datetime(2026, 1, 2).date(),
        datetime(2026, 1, 5).date(),
        {"Excavator": 4.5},
    )


def test_job_to_stage_draft_rejects_undated_job() -> None:
    """A nullable PPR schedule cannot silently produce an invalid project baseline."""
    with pytest.raises(PPRStageMappingError, match="start and stop"):
        job_to_stage_draft(Job(name="Undated"))
