"""Filtering of timestamped photos by a daily working schedule."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import time

from control_point.fact_generator.pipeline_types import TimedPhoto, WorkingHours


def filter_photos_by_working_hours(
    photos: Sequence[TimedPhoto],
    working_hours: WorkingHours,
) -> list[TimedPhoto]:
    """Return photos captured inside the daily working interval.

    Args:
        photos: Photos to filter while preserving their input order.
        working_hours: Daily interval with an inclusive start and exclusive end.

    Returns:
        Photos captured during working hours.
    """
    if working_hours.start is None:
        return list(photos)

    return [photo for photo in photos if _is_working_time(photo.timestamp.time(), working_hours)]


def _is_working_time(photo_time: time, working_hours: WorkingHours) -> bool:
    """Check whether a time belongs to a non-round-the-clock schedule."""
    start = working_hours.start
    end = working_hours.end
    if start is None or end is None:
        return True
    if start < end:
        return start <= photo_time < end
    return photo_time >= start or photo_time < end
