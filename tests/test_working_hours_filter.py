"""Tests for filtering photos by daily working hours."""

from datetime import datetime, time

import numpy as np
import pytest

from control_point.fact_generator.pipeline_types import TimedPhoto, WorkingHours
from control_point.fact_generator.working_hours_filter import filter_photos_by_working_hours


def _photo(hour: int, minute: int = 0) -> TimedPhoto:
    """Create a photo with a fixed date and requested capture time."""
    return TimedPhoto(
        timestamp=datetime(2026, 9, 28, hour, minute),
        image=np.zeros((1, 1, 3), dtype=np.uint8),
    )


def test_filter_includes_start_and_excludes_end() -> None:
    """Keep photos in the daily interval with [start, end) boundaries."""
    photos = [_photo(7, 59), _photo(8), _photo(16, 59), _photo(17)]

    result = filter_photos_by_working_hours(
        photos,
        WorkingHours(start=time(8), end=time(17)),
    )

    assert [photo.timestamp.time() for photo in result] == [time(8), time(16, 59)]


def test_filter_returns_all_photos_for_round_the_clock_schedule() -> None:
    """Preserve every photo for a 24/7 schedule."""
    photos = [_photo(0), _photo(12), _photo(23, 59)]

    assert filter_photos_by_working_hours(photos, WorkingHours()) == photos


def test_filter_handles_interval_crossing_midnight() -> None:
    """Keep photos from both portions of an overnight shift."""
    photos = [_photo(5, 59), _photo(6), _photo(21, 59), _photo(22), _photo(23)]

    result = filter_photos_by_working_hours(
        photos,
        WorkingHours(start=time(22), end=time(6)),
    )

    assert [photo.timestamp.time() for photo in result] == [time(5, 59), time(22), time(23)]


@pytest.mark.parametrize(
    ("start", "end"),
    [(time(8), None), (None, time(17)), (time(8), time(8))],
)
def test_working_hours_rejects_ambiguous_boundaries(
    start: time | None,
    end: time | None,
) -> None:
    """Reject incomplete and zero-length schedules."""
    with pytest.raises(ValueError):
        WorkingHours(start=start, end=end)
