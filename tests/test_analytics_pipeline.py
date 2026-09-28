"""Tests for hourly preparation of project analytics facts."""

from datetime import datetime, time

import pytest

from control_point.analytics import (
    AnalyticsInput,
    AnalyticsPipeline,
    BaselineStage,
    EquipmentFact,
    ResourceRequirement,
    WorkingSchedule,
)
from control_point.equipment import EquipmentClass


def make_fact(observed_at: str, **counts: int) -> EquipmentFact:
    """Create an equipment fact from canonical class-value strings."""
    return EquipmentFact(
        observed_at=datetime.fromisoformat(observed_at),
        equipment_counts={EquipmentClass(name): count for name, count in counts.items()},
    )


def make_input(*facts: EquipmentFact, baseline_stages: tuple[BaselineStage, ...] = ()) -> AnalyticsInput:
    """Create a minimal calculator input focused on raw equipment facts."""
    return AnalyticsInput(
        project_id=7,
        working_schedule=WorkingSchedule(time(8), time(20)),
        baseline_stages=baseline_stages,
        equipment_facts=facts,
    )


def test_build_timeline_keeps_per_class_maximum_inside_an_hour() -> None:
    """Counts may decrease across frames, but the hour retains their maximum."""
    timeline = AnalyticsPipeline().build_timeline(
        make_input(
            make_fact("2026-09-28T10:05:00+03:00", excavator=2, dump_truck=1),
            make_fact("2026-09-28T10:55:00+03:00", excavator=1, dump_truck=3),
        )
    )

    assert timeline.hours[0].confirmed_machine_hours == {
        EquipmentClass.EXCAVATOR: 2,
        EquipmentClass.DUMP_TRUCK: 3,
    }


def test_build_timeline_orders_unordered_facts_and_includes_empty_hours() -> None:
    """The timeline is chronological even when database rows arrive unordered."""
    timeline = AnalyticsPipeline().build_timeline(
        make_input(
            make_fact("2026-09-28T12:15:00+03:00", excavator=1),
            make_fact("2026-09-28T10:15:00+03:00", dump_truck=2),
        )
    )

    assert [hour.starts_at.hour for hour in timeline.hours] == [10, 11, 12]
    assert timeline.hours[1].confirmed_machine_hours == {}
    assert timeline.starts_at == datetime.fromisoformat("2026-09-28T10:15:00+03:00")
    assert timeline.ends_at == datetime.fromisoformat("2026-09-28T12:15:00+03:00")


def test_calculate_builds_timeline_with_confirmed_machine_hours() -> None:
    """The full entry point retains confirmed machine hours without conversion."""
    result = AnalyticsPipeline().calculate(make_input(make_fact("2026-09-28T10:15:00+03:00", excavator=3)))

    assert result.timeline.hours[0].confirmed_machine_hours == {EquipmentClass.EXCAVATOR: 3}


def test_calculate_marks_working_hours_and_available_stage_time() -> None:
    """Calendar uses the daily shift and exact last observation as its reference."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T08:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-29T12:00:00+03:00"),
        resource_requirements=(),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T07:15:00+03:00", excavator=1),
            make_fact("2026-09-28T18:47:00+03:00", excavator=1),
            baseline_stages=(stage,),
        )
    )

    assert result.calendar.is_working_by_hour[datetime.fromisoformat("2026-09-28T07:00:00+03:00")] is False
    assert result.calendar.is_working_by_hour[datetime.fromisoformat("2026-09-28T08:00:00+03:00")] is True
    assert result.calendar.as_of == datetime.fromisoformat("2026-09-28T18:47:00+03:00")
    assert result.calendar.available_hours_to_deadline_by_stage[1] == pytest.approx(5 + 13 / 60)


def test_calculate_resolves_stages_that_overlap_each_hour() -> None:
    """A stage is active when any portion of its interval overlaps the hour."""
    first_stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T10:15:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T11:00:00+03:00"),
        resource_requirements=(),
    )
    second_stage = BaselineStage(
        id=2,
        name="Pile field",
        starts_at=datetime.fromisoformat("2026-09-28T10:45:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:30:00+03:00"),
        resource_requirements=(),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:15:00+03:00", excavator=1),
            make_fact("2026-09-28T12:15:00+03:00", excavator=1),
            baseline_stages=(first_stage, second_stage),
        )
    )

    assert result.active_stages.active_stage_ids_by_hour == {
        datetime.fromisoformat("2026-09-28T10:00:00+03:00"): (1, 2),
        datetime.fromisoformat("2026-09-28T11:00:00+03:00"): (2,),
        datetime.fromisoformat("2026-09-28T12:00:00+03:00"): (2,),
    }


def test_calculate_allocates_resources_by_class_risk_and_records_unplanned() -> None:
    """Conflicting resource goes to the stage with the greater class-specific risk."""
    excavation = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 20),),
    )
    pile_field = BaselineStage(
        id=2,
        name="Pile field",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T11:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 20),),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:15:00+03:00", excavator=1, dump_truck=1),
            make_fact("2026-09-28T11:15:00+03:00", excavator=2, dump_truck=1),
            baseline_stages=(excavation, pile_field),
        )
    )

    assert result.allocation.allocated_machine_hours_by_stage == {
        1: {EquipmentClass.EXCAVATOR: 2},
        2: {EquipmentClass.EXCAVATOR: 1},
    }
    assert len(result.allocation.unplanned_resources) == 2
    assert {resource.equipment_class for resource in result.allocation.unplanned_resources} == {
        EquipmentClass.DUMP_TRUCK
    }


def test_calculate_spills_capped_high_risk_demand_to_next_stage() -> None:
    """A satisfied high-risk stage cannot retain resource needed by another stage."""
    first_stage = BaselineStage(
        id=1,
        name="Small excavation",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T10:15:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.MOBILE_CRANE, 0.3),),
    )
    second_stage = BaselineStage(
        id=2,
        name="Large excavation",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T11:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.MOBILE_CRANE, 1),),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:15:00+03:00", mobile_crane=1),
            baseline_stages=(first_stage, second_stage),
        )
    )

    assert result.allocation.allocated_machine_hours_by_stage == {
        1: {EquipmentClass.MOBILE_CRANE: 0.3},
        2: {EquipmentClass.MOBILE_CRANE: 0.7},
    }


def test_calculate_splits_resource_between_equal_risk_stages() -> None:
    """Stages with equal class-specific Nreq receive equal parts of the resource."""
    first_stage = BaselineStage(
        id=1,
        name="Excavation A",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T11:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.MOBILE_CRANE, 1),),
    )
    second_stage = BaselineStage(
        id=2,
        name="Excavation B",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T11:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.MOBILE_CRANE, 1),),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:15:00+03:00", mobile_crane=1),
            baseline_stages=(first_stage, second_stage),
        )
    )

    assert result.allocation.allocated_machine_hours_by_stage == {
        1: {EquipmentClass.MOBILE_CRANE: 0.5},
        2: {EquipmentClass.MOBILE_CRANE: 0.5},
    }


def test_calculate_summarizes_plan_and_allocated_fact_by_stage() -> None:
    """Progress retains per-class values and calculates stage-level totals."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        resource_requirements=(
            ResourceRequirement(EquipmentClass.EXCAVATOR, 4),
            ResourceRequirement(EquipmentClass.DUMP_TRUCK, 2),
        ),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:15:00+03:00", excavator=1, dump_truck=1),
            baseline_stages=(stage,),
        )
    )

    progress = result.progress.by_stage[1]
    assert (progress.planned_hours, progress.fact_hours, progress.remaining_hours) == (6, 2, 4)
    assert progress.progress_percent == pytest.approx(100 / 3)
    assert progress.by_equipment_class == {
        EquipmentClass.EXCAVATOR: (4, 1),
        EquipmentClass.DUMP_TRUCK: (2, 1),
    }


def test_calculate_marks_progress_as_not_applicable_without_planned_resources() -> None:
    """A stage without machine-hour requirements has no resource progress percentage."""
    stage = BaselineStage(
        id=1,
        name="Manual inspection",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        resource_requirements=(),
    )
    result = AnalyticsPipeline().calculate(
        make_input(make_fact("2026-09-28T10:15:00+03:00", excavator=1), baseline_stages=(stage,))
    )

    assert result.progress.by_stage[1].progress_percent is None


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
        AnalyticsPipeline().build_timeline(make_input(*facts))
