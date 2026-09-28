"""Tests for hourly preparation of project analytics facts."""

from datetime import datetime, time

import pytest

from control_point.analytics import (
    AnalyticsInput,
    AnalyticsPipeline,
    EquipmentFact,
    KtiNormalization,
    WorkingSchedule,
)
from control_point.analytics.settings import KTI_ENVIRONMENT_VARIABLE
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


def test_build_timeline_keeps_per_class_maximum_inside_an_hour() -> None:
    """Counts may decrease across frames, but the hour retains their maximum."""
    timeline = AnalyticsPipeline().build_timeline(
        make_input(
            make_fact("2026-09-28T10:05:00+03:00", excavator=2, dump_truck=1),
            make_fact("2026-09-28T10:55:00+03:00", excavator=1, dump_truck=3),
        )
    )

    assert timeline.hours[0].physical_equipment_counts == {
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
    assert timeline.hours[1].physical_equipment_counts == {}


def test_kti_normalization_converts_physical_counts_to_normative_machine_hours() -> None:
    """KTI conversion preserves each hour and divides every class count by KTI."""
    timeline = AnalyticsPipeline().build_timeline(make_input(make_fact("2026-09-28T10:15:00+03:00", excavator=2)))

    patch = KtiNormalization(kti=0.75).calculate(timeline)

    assert patch.kti == 0.75
    assert patch.normative_machine_hours_by_hour[timeline.hours[0].starts_at] == {EquipmentClass.EXCAVATOR: 2 / 0.75}


def test_calculate_builds_timeline_and_applies_kti_normalization() -> None:
    """The full entry point composes the base timeline with every enabled patch."""
    result = AnalyticsPipeline().calculate(make_input(make_fact("2026-09-28T10:15:00+03:00", excavator=3)))

    assert result.timeline.hours[0].physical_equipment_counts == {EquipmentClass.EXCAVATOR: 3}
    assert result.kti.normative_machine_hours_by_hour[result.timeline.hours[0].starts_at] == {
        EquipmentClass.EXCAVATOR: 4.0
    }


def test_pipeline_loads_kti_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The environment overrides the default KTI when a pipeline is created."""
    monkeypatch.setenv(KTI_ENVIRONMENT_VARIABLE, "0.8")

    timeline = AnalyticsPipeline().build_timeline(make_input(make_fact("2026-09-28T10:15:00+03:00", excavator=1)))

    assert KtiNormalization().calculate(timeline).kti == 0.8


@pytest.mark.parametrize("raw_kti", ["invalid", "0", "1.1", "-0.1"])
def test_pipeline_rejects_invalid_environment_kti(monkeypatch: pytest.MonkeyPatch, raw_kti: str) -> None:
    """Invalid configuration must fail before a calculation can start."""
    monkeypatch.setenv(KTI_ENVIRONMENT_VARIABLE, raw_kti)

    with pytest.raises(ValueError):
        KtiNormalization()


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
