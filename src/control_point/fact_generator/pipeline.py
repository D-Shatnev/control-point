"""Sequential photo filtering and YOLO fact generation pipeline."""

from __future__ import annotations

from collections.abc import Sequence

from control_point.fact_generator.fact_generator import Detector, generate_facts
from control_point.fact_generator.pipeline_types import DetectedPhoto, TimedPhoto, WorkingHours
from control_point.fact_generator.working_hours_filter import filter_photos_by_working_hours


def run_pipeline(
    photos: Sequence[TimedPhoto],
    working_hours: WorkingHours,
    detector: Detector,
) -> list[DetectedPhoto]:
    """Filter photos by schedule and generate per-photo detections.

    Args:
        photos: Photos to filter and process.
        working_hours: Daily working interval.
        detector: Initialized object detector.

    Returns:
        Detected photos captured during working hours, preserving input order.
    """
    working_photos = filter_photos_by_working_hours(photos, working_hours)
    return generate_facts(working_photos, detector)
