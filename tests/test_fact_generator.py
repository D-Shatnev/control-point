"""Tests for generating per-photo detection results."""

from datetime import datetime
from unittest.mock import MagicMock

import numpy as np

from control_point.detector.yolo import Detection
from control_point.fact_generator.fact_generator import generate_facts
from control_point.fact_generator.pipeline_types import TimedPhoto


def _photo(timestamp: datetime, value: int = 0) -> TimedPhoto:
    """Create a photo with distinguishable test image data."""
    return TimedPhoto(
        timestamp=timestamp,
        image=np.full((1, 1, 3), value, dtype=np.uint8),
    )


def _detection(class_name: str) -> Detection:
    """Create a detection for a model class."""
    return Detection(
        class_id=0,
        class_name=class_name,
        confidence=0.9,
        bbox=(0.0, 0.0, 1.0, 1.0),
    )


def test_generate_facts_returns_one_result_per_photo_in_input_order() -> None:
    """Keep photos with equal timestamps separate and preserve input order."""
    timestamp = datetime(2026, 9, 28, 10, 15)
    first_photo = _photo(timestamp, value=1)
    second_photo = _photo(timestamp, value=2)
    detector = MagicMock()
    first_detections = [_detection("excavator")]
    second_detections = [_detection("concrete_pump")]
    detector.detect.side_effect = [first_detections, second_detections]

    detected_photos = generate_facts([first_photo, second_photo], detector)

    assert len(detected_photos) == 2
    assert detected_photos[0].image is first_photo.image
    assert detected_photos[0].timestamp == timestamp
    assert detected_photos[0].detections == first_detections
    assert detected_photos[1].image is second_photo.image
    assert detected_photos[1].timestamp == timestamp
    assert detected_photos[1].detections == second_detections
    assert detector.detect.call_count == 2
    np.testing.assert_array_equal(detector.detect.call_args_list[0].args[0], first_photo.image)
    np.testing.assert_array_equal(detector.detect.call_args_list[1].args[0], second_photo.image)


def test_generate_facts_keeps_empty_detection_result() -> None:
    """Return a photo with an empty detection list when nothing is detected."""
    timestamp = datetime(2026, 9, 28, 10, 15)
    photo = _photo(timestamp)
    detector = MagicMock()
    detector.detect.return_value = []

    detected_photos = generate_facts([photo], detector)

    assert len(detected_photos) == 1
    assert detected_photos[0].image is photo.image
    assert detected_photos[0].timestamp == timestamp
    assert detected_photos[0].detections == []
