"""Tests for hourly preparation of project analytics facts."""

from datetime import datetime, time

import pytest

from control_point.analytics import AnalyticsInput, AnalyticsPipeline, EquipmentFact, WorkingSchedule
from control_point.equipment import EquipmentClass


def make_fact(observed_at: str, **counts: int) -> EquipmentFact:
    """Create an equipment fact from canonical class-value strings."""
    return EquipmentFact(
        observed_at=datetime.fromisoformat(observed_at),
        equipment_counts={EquipmentClass(name): count for name, count in counts.items()},
    )


def make_input(*facts: EquipmentFact) -> AnalyticsInput:
    """Create a minimal calculator input focused on raw equipment facts."""
    return AnalyticsInput(
        project_id=7,
        working_schedule=WorkingSchedule(time(8), time(20)),
        baseline_stages=(),
        equipment_facts=facts,
    )


def test_calculate_keeps_per_class_maximum_inside_an_hour() -> None:
    """Counts may decrease across frames, but the hour retains their maximum."""
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:05:00+03:00", excavator=2, dump_truck=1),
            make_fact("2026-09-28T10:55:00+03:00", excavator=1, dump_truck=3),
        )
    )

    assert result.hourly_equipment[0].equipment_counts == {
        EquipmentClass.EXCAVATOR: 2,
        EquipmentClass.DUMP_TRUCK: 3,
    }


def test_calculate_orders_unordered_facts_and_includes_empty_hours() -> None:
    """The timeline is chronological even when database rows arrive unordered."""
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T12:15:00+03:00", excavator=1),
            make_fact("2026-09-28T10:15:00+03:00", dump_truck=2),
        )
    )

    assert [snapshot.window_start.hour for snapshot in result.hourly_equipment] == [10, 11, 12]
    assert result.hourly_equipment[1].equipment_counts == {}


@pytest.mark.parametrize(
    ("facts", "error_message"),
    [
        ((make_fact("2026-09-28T10:15:00", excavator=1),), "timezone-aware"),
        (
            (
                make_fact("2026-09-28T10:15:00+03:00", excavator=1),
                make_fact("2026-09-28T10:15:00+00:00", excavator=1),
            ),
            "one UTC offset",
        ),
    ],
)
def test_calculate_rejects_incompatible_fact_timezones(facts: tuple[EquipmentFact, ...], error_message: str) -> None:
    """Hour boundaries require a common, explicit time basis."""
    with pytest.raises(ValueError, match=error_message):
        AnalyticsPipeline().calculate(make_input(*facts))
