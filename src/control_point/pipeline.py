"""Sequential photo filtering and YOLO fact generation pipeline."""

from __future__ import annotations

from collections.abc import Sequence

from control_point.fact_generator import Detector, generate_facts
from control_point.pipeline_types import TimedFact, TimedPhoto, WorkingHours
from control_point.working_hours_filter import filter_photos_by_working_hours


def run_pipeline(
    photos: Sequence[TimedPhoto],
    working_hours: WorkingHours,
    detector: Detector,
) -> list[TimedFact]:
    """Filter photos by schedule and generate aggregated detection facts.

    Args:
        photos: Photos to filter and process.
        working_hours: Daily working interval.
        detector: Initialized object detector.

    Returns:
        Chronologically ordered facts for photos captured during working hours.
    """
    working_photos = filter_photos_by_working_hours(photos, working_hours)
    return generate_facts(working_photos, detector)
