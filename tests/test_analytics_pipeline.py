"""Tests for hourly preparation of project analytics facts."""

from datetime import date, datetime, time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from control_point.analytics import (
    AnalyticsInput,
    AnalyticsPipeline,
    AnalyticsPresenter,
    BaselineStage,
    EquipmentFact,
    ProgressPatch,
    ResourceRequirement,
    RiskCalculation,
    StageProgress,
    StageStatus,
    StageStatusReason,
    WorkingCalendarPatch,
    WorkingSchedule,
)
from control_point.analytics.calendar import WorkingCalendarCalculation
from control_point.application.analytics import AnalyticsService
from control_point.application.stages import StageService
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
        project_timezone="Europe/Moscow",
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


def test_full_day_schedule_allocates_both_trucks_at_last_hour_of_stage(monkeypatch: pytest.MonkeyPatch) -> None:
    """Inclusive stage end dates and 24-hour shifts must not produce zero-hour idle alerts."""
    project = SimpleNamespace(working_hours=SimpleNamespace(start=None, end=None))
    stage = SimpleNamespace(
        id=1,
        name="Dump truck operations",
        planned_start_date=date(2026, 9, 20),
        planned_end_date=date(2026, 9, 20),
    )
    monkeypatch.setattr(StageService, "list_stages", lambda _project_id: [stage])
    monkeypatch.setattr(
        StageService,
        "list_equipment",
        lambda _stage_id: [SimpleNamespace(equipment_name="dump_truck", machine_hours=10)],
    )
    baseline = AnalyticsService._build_baseline_stages(1, ZoneInfo("Europe/Moscow"))
    schedule = AnalyticsService._build_schedule(project)

    result = AnalyticsPipeline().calculate(
        AnalyticsInput(
            project_id=1,
            project_timezone="Europe/Moscow",
            working_schedule=schedule,
            baseline_stages=tuple(baseline),
            equipment_facts=(make_fact("2026-09-20T23:45:00+03:00", dump_truck=2),),
        )
    )

    assert baseline[0].deadline_at == datetime.fromisoformat("2026-09-21T00:00:00+03:00")
    assert result.calendar.working_hours_by_hour[result.timeline.hours[0].starts_at] == 1
    assert result.progress.by_stage[1].fact_hours == 2
    assert result.allocation.unplanned_resources == ()
    assert AnalyticsPresenter().present(result).unplanned_resources_log == ()


def test_full_day_schedule_has_exact_24_hour_capacity() -> None:
    """A midnight-to-midnight schedule must not lose a second each day."""
    schedule = WorkingSchedule(time(0), time(0))
    timeline = AnalyticsPipeline().build_timeline(
        AnalyticsInput(
            project_id=1,
            project_timezone="Europe/Moscow",
            working_schedule=schedule,
            baseline_stages=(),
            equipment_facts=(make_fact("2026-09-20T23:45:00+03:00", dump_truck=1),),
        )
    )
    assert WorkingCalendarCalculation.available_hours_between(
        timeline,
        datetime.fromisoformat("2026-09-20T00:00:00+03:00"),
        datetime.fromisoformat("2026-09-21T00:00:00+03:00"),
    ) == 24


@pytest.mark.parametrize("start,end", [(time(8), time(8)), (time(20), time(8))])
def test_non_midnight_same_time_and_overnight_shifts_remain_invalid(start: time, end: time) -> None:
    """Only the midnight-to-midnight sentinel represents a full day."""
    with pytest.raises(ValueError, match="workday_start"):
        WorkingSchedule(start, end)


def test_calculate_marks_working_hours_and_available_stage_time() -> None:
    """Calendar uses the daily shift and end of the last confirmed bucket."""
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
    assert result.calendar.as_of == datetime.fromisoformat("2026-09-28T19:00:00+03:00")
    assert result.calendar.available_hours_to_deadline_by_stage[1] == pytest.approx(5)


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
        deadline_at=datetime.fromisoformat("2026-09-28T13:00:00+03:00"),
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
        1: {EquipmentClass.MOBILE_CRANE: 0.25},
        2: {EquipmentClass.MOBILE_CRANE: 0.75},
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
        deadline_at=datetime.fromisoformat("2026-09-28T13:00:00+03:00"),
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
        deadline_at=datetime.fromisoformat("2026-09-28T13:00:00+03:00"),
        resource_requirements=(),
    )
    result = AnalyticsPipeline().calculate(
        make_input(make_fact("2026-09-28T10:15:00+03:00", excavator=1), baseline_stages=(stage,))
    )

    assert result.progress.by_stage[1].progress_percent is None


def test_calculate_returns_required_speed_for_remaining_stage_work() -> None:
    """Risk divides remaining stage work by working capacity until its deadline."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T13:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 4),),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:00:00+03:00", excavator=1),
            baseline_stages=(stage,),
        )
    )

    risk = result.risk.by_stage[1]
    assert (risk.remaining_work_hours, risk.available_working_hours, risk.planned_speed) == pytest.approx((3, 2, 4 / 3))
    assert risk.required_speed == 1.5
    assert risk.is_overdue is False


def test_calculate_marks_unfinished_stage_overdue_after_deadline() -> None:
    """No capacity after deadline produces no finite speed and an overdue flag."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T08:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 2),),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:15:00+03:00", dump_truck=1),
            baseline_stages=(stage,),
        )
    )

    risk = result.risk.by_stage[1]
    assert (risk.remaining_work_hours, risk.available_working_hours, risk.required_speed) == (2, 0, None)
    assert risk.is_overdue is True


def test_calculate_returns_zero_risk_for_completed_and_inapplicable_stages() -> None:
    """Completed and resource-inapplicable stages are never marked overdue."""
    completed = BaselineStage(
        id=1,
        name="Completed excavation",
        starts_at=datetime.fromisoformat("2026-09-28T08:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T14:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 1),),
    )
    manual = BaselineStage(
        id=2,
        name="Manual inspection",
        starts_at=datetime.fromisoformat("2026-09-28T08:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T13:00:00+03:00"),
        resource_requirements=(),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:15:00+03:00", excavator=1),
            baseline_stages=(completed, manual),
        )
    )

    assert result.risk.by_stage[1].required_speed == 0
    assert result.risk.by_stage[1].is_overdue is False
    assert result.risk.by_stage[2].required_speed is None
    assert result.risk.by_stage[2].is_overdue is False


def test_risk_does_not_mark_tiny_float_residue_as_overdue() -> None:
    """A negligible subtraction residue must not turn a completed stage red."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T08:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 1),),
    )
    timeline = AnalyticsPipeline().build_timeline(
        make_input(make_fact("2026-09-28T10:15:00+03:00", dump_truck=1), baseline_stages=(stage,))
    )
    progress = ProgressPatch(
        by_stage={
            1: StageProgress(
                planned_hours=1,
                fact_hours=1,
                remaining_hours=1e-12,
                progress_percent=100,
                by_equipment_class={EquipmentClass.EXCAVATOR: (1, 1)},
            )
        }
    )
    calendar = WorkingCalendarPatch(
        as_of=timeline.ends_at,
        is_working_by_hour={},
        available_hours_to_deadline_by_stage={1: 0},
    )

    risk = RiskCalculation().calculate(timeline, progress, calendar).by_stage[1]

    assert (risk.remaining_work_hours, risk.required_speed, risk.is_overdue) == (0, 0, False)


def test_calculate_merges_missing_working_hours_into_one_blind_spot() -> None:
    """Consecutive absent facts become a single human-readable visual-data gap."""
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T08:15:00+03:00", excavator=1),
            make_fact("2026-09-28T12:15:00+03:00"),
        )
    )

    assert result.timeline.hours[0].has_observation is True
    assert result.timeline.hours[-1].has_observation is True
    assert result.data_quality.blind_spots == (
        pytest.importorskip("control_point.analytics").BlindSpot(
            starts_at=datetime.fromisoformat("2026-09-28T09:00:00+03:00"),
            ends_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        ),
    )


@pytest.mark.parametrize(
    ("detected_excavators", "expected_status"),
    [
        (4, StageStatus.WARNING),
        (3, StageStatus.RED),
    ],
)
def test_calculate_classifies_stage_by_required_speed_ratio(
    detected_excavators: int, expected_status: StageStatus
) -> None:
    """A 20 percent speed increase is warning; any higher increase is red."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T14:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 10),),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T11:00:00+03:00", excavator=detected_excavators),
            baseline_stages=(stage,),
        )
    )

    assert result.status.by_stage[1].status is expected_status
    assert result.status.global_health is expected_status


def test_calculate_marks_completed_stage_green_for_project_health() -> None:
    """Completed is distinct on the stage but contributes as green to the project."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T14:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 1),),
    )
    result = AnalyticsPipeline().calculate(
        make_input(make_fact("2026-09-28T10:00:00+03:00", excavator=1), baseline_stages=(stage,))
    )

    assert result.status.by_stage[1].status is StageStatus.COMPLETED
    assert result.status.global_health is StageStatus.GREEN


def test_calculate_ignores_untracked_stages_for_global_health() -> None:
    """A project containing only untracked stages has neutral untracked health."""
    stage = BaselineStage(
        id=1,
        name="Manual inspection",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T14:00:00+03:00"),
        resource_requirements=(),
    )
    result = AnalyticsPipeline().calculate(
        make_input(make_fact("2026-09-28T10:00:00+03:00", excavator=1), baseline_stages=(stage,))
    )

    assert result.status.by_stage[1].status is StageStatus.UNTRACKED
    assert result.status.global_health is StageStatus.UNTRACKED


def test_calculate_exposes_reason_project_progress_and_parallel_current_stages() -> None:
    """Status output differentiates deadline cases and retains all current stages."""
    first_stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T13:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 2),),
    )
    second_stage = BaselineStage(
        id=2,
        name="Pile field",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T13:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.DUMP_TRUCK, 2),),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T11:15:00+03:00", excavator=1, dump_truck=1),
            baseline_stages=(first_stage, second_stage),
        )
    )

    assert result.status.by_stage[1].reason is StageStatusReason.SPEED_EXCEEDED
    assert result.status.project_progress_percent == 50
    assert result.status.current_stage_ids == (1, 2)


def test_calculate_generates_bottleneck_diagnostic_for_critical_speed() -> None:
    """Critical insight diagnoses the class that forms the largest unclosed demand."""
    stage = BaselineStage(
        id=1,
        name="Pile field",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T13:00:00+03:00"),
        resource_requirements=(
            ResourceRequirement(EquipmentClass.DRILLING_PILE_RIG, 8),
            ResourceRequirement(EquipmentClass.MOBILE_CRANE, 2),
        ),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T11:00:00+03:00", drilling_pile_rig=1, mobile_crane=1),
            baseline_stages=(stage,),
        )
    )

    assert result.status.by_stage[1].reason is StageStatusReason.SPEED_EXCEEDED
    assert result.insights.by_stage[1] == (
        "Критический срыв темпа (+140% к плану). Основное отставание формирует "
        "буровая/сваебойная установка: 7 из 8 маш-ч остатка."
    )


def test_calculate_generates_non_resource_insight_for_untracked_stage() -> None:
    """Untracked stages explain why resource analytics is intentionally absent."""
    stage = BaselineStage(
        id=1,
        name="Manual inspection",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        resource_requirements=(),
    )
    result = AnalyticsPipeline().calculate(
        make_input(make_fact("2026-09-28T10:00:00+03:00", excavator=1), baseline_stages=(stage,))
    )

    assert result.insights.by_stage[1] == (
        "Спецтехника по плану не предусмотрена. Контроль машино-часов для этапа не применяется."
    )


def test_calculate_lists_all_bottlenecks_with_equal_unclosed_demand() -> None:
    """Equal largest residuals use the localized plural insight template."""
    stage = BaselineStage(
        id=1,
        name="Pile field",
        starts_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T13:00:00+03:00"),
        resource_requirements=(
            ResourceRequirement(EquipmentClass.DRILLING_PILE_RIG, 5),
            ResourceRequirement(EquipmentClass.MOBILE_CRANE, 5),
        ),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T11:00:00+03:00", drilling_pile_rig=1, mobile_crane=1),
            baseline_stages=(stage,),
        )
    )

    assert result.insights.by_stage[1] == (
        "Критический срыв темпа (+140% к плану). Основное отставание формируют "
        "буровая/сваебойная установка и автокран: по 4 из 8 маш-ч остатка."
    )


def test_calculate_names_bottleneck_in_overdue_insight() -> None:
    """Overdue diagnostics identify the equipment class driving the unfinished work."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T08:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T10:00:00+03:00"),
        resource_requirements=(
            ResourceRequirement(EquipmentClass.EXCAVATOR, 5),
            ResourceRequirement(EquipmentClass.DUMP_TRUCK, 2),
        ),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:15:00+03:00", dump_truck=1),
            baseline_stages=(stage,),
        )
    )

    assert result.insights.by_stage[1] == (
        "Дедлайн истёк 28.09.2026 10:00. Не выполнено 7 маш-ч; основное отставание — "  # noqa: RUF001
        "экскаватор: 5 маш-ч. Дальнейшие работы требуют пересмотра сроков."
    )


def test_present_returns_json_ready_equipment_breakdown_and_project_alerts() -> None:
    """Dashboard DTO retains the class-level evidence behind an insight."""
    stage = BaselineStage(
        id=1,
        name="Pile field",
        starts_at=datetime.fromisoformat("2026-09-28T08:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        resource_requirements=(
            ResourceRequirement(EquipmentClass.DRILLING_PILE_RIG, 5),
            ResourceRequirement(EquipmentClass.DUMP_TRUCK, 2),
        ),
    )
    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T08:15:00+03:00", drilling_pile_rig=1, dump_truck=1),
            make_fact("2026-09-28T10:15:00+03:00"),
            baseline_stages=(stage,),
        )
    )

    dashboard = AnalyticsPresenter().present(result).to_dict()

    assert dashboard["project_status"] == {
        "total_progress_percent": 28.57,
        "global_health": "red",
        "current_stage_ids": [1],
        "last_observed_at": "2026-09-28T10:15:00+03:00",
        "analytics_as_of": "2026-09-28T11:00:00+03:00",
    }
    assert dashboard["stages"][0]["metrics"]["planned_speed"] == 1.75
    assert dashboard["stages"][0]["equipment_breakdown"] == [
        {
            "equipment_class": "drilling_pile_rig",
            "name": "Буровая/сваебойная установка",
            "planned_hours": 5,
            "fact_hours": 1,
            "remaining_hours": 4,
            "progress_percent": 20.0,
        },
        {
            "equipment_class": "dump_truck",
            "name": "Самосвал",
            "planned_hours": 2,
            "fact_hours": 1,
            "remaining_hours": 1,
            "progress_percent": 50.0,
        },
    ]
    assert dashboard["project_alerts"][0]["type"] == "blind_spot"


def test_equipment_fact_rejects_naive_observed_at() -> None:
    """Raw camera facts require an explicit timezone before pipeline processing."""
    with pytest.raises(ValueError, match="timezone-aware"):
        make_fact("2026-09-28T10:15:00", excavator=1)


def test_baseline_stage_rejects_naive_timestamps() -> None:
    """Schedule boundaries must have a concrete timezone before normalization."""
    with pytest.raises(ValueError, match="timezone-aware"):
        BaselineStage(
            id=1,
            name="Excavation",
            starts_at=datetime.fromisoformat("2026-09-28T10:00:00"),
            deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
            resource_requirements=(),
        )


def test_calculate_uses_bucket_end_for_calendar_and_current_stages() -> None:
    """The last bucket is fact, not future capacity, after one camera observation."""
    first_stage = BaselineStage(
        id=1,
        name="First stage",
        starts_at=datetime.fromisoformat("2026-09-28T09:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T10:30:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 1),),
    )
    second_stage = BaselineStage(
        id=2,
        name="Second stage",
        starts_at=datetime.fromisoformat("2026-09-28T10:30:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 1),),
    )

    result = AnalyticsPipeline().calculate(
        make_input(
            make_fact("2026-09-28T10:01:00+03:00", excavator=1),
            baseline_stages=(first_stage, second_stage),
        )
    )

    assert result.timeline.last_observed_at == datetime.fromisoformat("2026-09-28T10:01:00+03:00")
    assert result.timeline.analytics_as_of == datetime.fromisoformat("2026-09-28T11:00:00+03:00")
    assert result.calendar.as_of == result.timeline.analytics_as_of
    assert result.status.current_stage_ids == (2,)
    assert result.allocation.allocated_machine_hours_by_stage == {
        1: {EquipmentClass.EXCAVATOR: 0.5},
        2: {EquipmentClass.EXCAVATOR: 0.5},
    }


def test_calculate_logs_off_shift_resource_without_progress() -> None:
    """Equipment from a wholly non-working bucket cannot become stage fact."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T07:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 2),),
    )
    result = AnalyticsPipeline().calculate(
        make_input(make_fact("2026-09-28T07:15:00+03:00", excavator=1), baseline_stages=(stage,))
    )

    assert result.progress.by_stage[1].fact_hours == 0
    assert result.allocation.unplanned_resources[0].reason.value == "off_shift_activity"
    assert result.allocation.unplanned_resources[0].machine_hours == 1


def test_calculate_marks_empty_facts_as_data_unavailable_and_alerts_dashboard() -> None:
    """No camera facts produces unavailable analytics, not a green stage."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T08:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 2),),
    )
    result = AnalyticsPipeline().calculate(make_input(baseline_stages=(stage,)))
    dashboard = AnalyticsPresenter().present(result).to_dict()

    assert result.status.by_stage[1].status is StageStatus.UNTRACKED
    assert result.status.by_stage[1].reason is StageStatusReason.DATA_UNAVAILABLE
    assert result.status.global_health is StageStatus.UNTRACKED
    assert dashboard["project_alerts"] == [
        {
            "type": "data_unavailable",
            "message": "Нет визуальных данных за весь период мониторинга. Аналитика недоступна.",
            "starts_at": None,
            "ends_at": None,
        }
    ]


@pytest.mark.parametrize("invalid_plan", [float("nan"), float("inf"), float("-inf")])
def test_resource_requirement_rejects_non_finite_plan(invalid_plan: float) -> None:
    """Baseline quantities must be usable finite machine-hour values."""
    with pytest.raises(ValueError, match="finite"):
        ResourceRequirement(EquipmentClass.EXCAVATOR, invalid_plan)


def test_pipeline_normalizes_aware_timestamps_to_project_iana_timezone() -> None:
    """UTC facts and stage timestamps are converted to the project IANA timezone."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T07:00:00+00:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T09:00:00+00:00"),
        resource_requirements=(),
    )
    timeline = AnalyticsPipeline().build_timeline(
        make_input(make_fact("2026-09-28T07:15:00+00:00", excavator=1), baseline_stages=(stage,))
    )

    assert timeline.hours[0].starts_at == datetime.fromisoformat("2026-09-28T10:00:00+03:00")
    assert timeline.baseline_stages[0].starts_at == datetime.fromisoformat("2026-09-28T10:00:00+03:00")


def test_pipeline_keeps_distinct_buckets_across_dst_offset_change() -> None:
    """IANA normalization preserves both real hours that share a DST wall-clock hour."""
    analytics_input = AnalyticsInput(
        project_id=7,
        project_timezone="Europe/Berlin",
        working_schedule=WorkingSchedule(time(0), time(23, 59)),
        baseline_stages=(),
        equipment_facts=(
            make_fact("2026-10-25T00:15:00+00:00", excavator=1),
            make_fact("2026-10-25T01:15:00+00:00", excavator=2),
        ),
    )

    timeline = AnalyticsPipeline().build_timeline(analytics_input)

    assert len(timeline.hours) == 2
    assert [hour.starts_at.utcoffset() for hour in timeline.hours] == [
        datetime.fromisoformat("2026-10-25T02:00:00+02:00").utcoffset(),
        datetime.fromisoformat("2026-10-25T02:00:00+01:00").utcoffset(),
    ]
    assert [hour.confirmed_machine_hours[EquipmentClass.EXCAVATOR] for hour in timeline.hours] == [1, 2]


def test_pipeline_aligns_hour_buckets_to_project_local_hour_in_non_whole_hour_timezone() -> None:
    """A local 10:01 fact belongs to 10:00-11:00, not to a UTC-aligned :45 bucket."""
    analytics_input = AnalyticsInput(
        project_id=7,
        project_timezone="Asia/Kathmandu",
        working_schedule=WorkingSchedule(time(8), time(20)),
        baseline_stages=(),
        equipment_facts=(make_fact("2026-09-28T04:16:00+00:00", excavator=1),),
    )

    timeline = AnalyticsPipeline().build_timeline(analytics_input)

    assert timeline.hours[0].starts_at == datetime.fromisoformat("2026-09-28T10:01:00+05:45").replace(
        minute=0, second=0
    )
    assert timeline.hours[0].ends_at == datetime.fromisoformat("2026-09-28T11:00:00+05:45")


def test_calculate_caps_machine_hours_by_partial_working_shift_overlap() -> None:
    """A 08:15 shift can only credit 45 minutes from the 08:00-09:00 bucket."""
    stage = BaselineStage(
        id=1,
        name="Excavation",
        starts_at=datetime.fromisoformat("2026-09-28T08:00:00+03:00"),
        deadline_at=datetime.fromisoformat("2026-09-28T12:00:00+03:00"),
        resource_requirements=(ResourceRequirement(EquipmentClass.EXCAVATOR, 2),),
    )
    analytics_input = AnalyticsInput(
        project_id=7,
        project_timezone="Europe/Moscow",
        working_schedule=WorkingSchedule(time(8, 15), time(20, 15)),
        baseline_stages=(stage,),
        equipment_facts=(make_fact("2026-09-28T08:20:00+03:00", excavator=1),),
    )

    result = AnalyticsPipeline().calculate(analytics_input)

    window_start = datetime.fromisoformat("2026-09-28T08:00:00+03:00")
    assert result.calendar.working_hours_by_hour[window_start] == pytest.approx(0.75)
    assert result.progress.by_stage[1].fact_hours == pytest.approx(0.75)
    assert result.allocation.unplanned_resources[0].machine_hours == pytest.approx(0.25)
