"""Serialization contracts for the PPR manager."""

from datetime import datetime

from control_point.ppr.manager.ppr_manager import PPRManager
from control_point.ppr.models import PPR, Allocation, Job, PPRType, ResourceKind, Task, Units


def test_ppr_manager_round_trips_domain_values() -> None:
    """Units, enums, nullable values, standards, and datetimes survive the JSON-compatible mapping."""
    source = PPR(
        name="Draft",
        document_type=PPRType.PARTIAL,
        jobs=[
            Job(
                name="Foundation",
                start_datetime=datetime(2026, 1, 1),
                stop_datetime=datetime(2026, 1, 3),
                tasks=[
                    Task(
                        name="Excavation",
                        unit=Units.M3,
                        measure_multiplier=1000,
                        allocations=[
                            Allocation(
                                resource_name="Excavator",
                                resource_kind=ResourceKind.MACHINERY,
                                quantity=120.5,
                                standard=12.05,
                                unit=Units.MACH_HOUR,
                            )
                        ],
                    )
                ],
            )
        ],
    )

    restored = PPRManager.dict_to_ppr(PPRManager.ppr_to_dict(source))

    assert restored == source
