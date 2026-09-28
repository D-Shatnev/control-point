"""Tests for generating object-count facts."""

from datetime import datetime
from unittest.mock import MagicMock

import numpy as np

from control_point.fact_generator import generate_facts
from control_point.pipeline_types import TimedPhoto
from control_point.yolo_detector import Detection


def _photo(timestamp: datetime) -> TimedPhoto:
    """Create a photo with test image data."""
    return TimedPhoto(timestamp=timestamp, image=np.zeros((1, 1, 3), dtype=np.uint8))


def _detection(class_name: str) -> Detection:
    """Create a detection for a model class."""
    return Detection(class_id=0, class_name=class_name, confidence=0.9, bbox=(0.0, 0.0, 1.0, 1.0))


def test_generate_facts_sums_detections_from_photos_with_equal_timestamp() -> None:
    """Sum object counts instead of deduplicating equal-timestamp photos."""
    timestamp = datetime(2026, 9, 28, 10, 15)
    first_photo = _photo(timestamp)
    second_photo = _photo(timestamp)
    detector = MagicMock()
    detector.detect.side_effect = [
        [_detection("excavator")],
        [_detection("excavator"), _detection("excavator"), _detection("concrete_pump")],
    ]

    facts = generate_facts([first_photo, second_photo], detector)

    assert [(fact.timestamp, fact.objects) for fact in facts] == [
        (timestamp, {"excavator": 3, "concrete_pump": 1}),
    ]
    assert detector.detect.call_count == 2


def test_generate_facts_keeps_empty_detection_result() -> None:
    """Return an empty object mapping for a photo without detections."""
    timestamp = datetime(2026, 9, 28, 10, 15)
    detector = MagicMock()
    detector.detect.return_value = []

    facts = generate_facts([_photo(timestamp)], detector)

    assert [(fact.timestamp, fact.objects) for fact in facts] == [(timestamp, {})]


def test_generate_facts_separates_days_and_sorts_timestamps() -> None:
    """Do not merge facts from different dates sharing a time of day."""
    later_timestamp = datetime(2026, 9, 29, 10, 15)
    earlier_timestamp = datetime(2026, 9, 28, 10, 15)
    detector = MagicMock()
    detector.detect.side_effect = [[_detection("excavator")], [_detection("dump_truck")]]

    facts = generate_facts([_photo(later_timestamp), _photo(earlier_timestamp)], detector)

    assert [(fact.timestamp, fact.objects) for fact in facts] == [
        (earlier_timestamp, {"dump_truck": 1}),
        (later_timestamp, {"excavator": 1}),
    ]
