"""Tests for the sequential photo processing pipeline."""

from datetime import datetime, time
from unittest.mock import MagicMock

import numpy as np

from control_point.detector.yolo import Detection
from control_point.fact_generator.pipeline import run_pipeline
from control_point.fact_generator.pipeline_types import TimedPhoto, WorkingHours


def test_pipeline_does_not_detect_objects_in_non_working_photos() -> None:
    """Send only photos that pass the schedule filter to the detector."""
    non_working_photo = TimedPhoto(
        timestamp=datetime(2026, 9, 28, 7, 59),
        image=np.zeros((1, 1, 3), dtype=np.uint8),
    )
    working_photo = TimedPhoto(
        timestamp=datetime(2026, 9, 28, 8),
        image=np.ones((1, 1, 3), dtype=np.uint8),
    )
    detector = MagicMock()
    detector.detect.return_value = [
        Detection(class_id=0, class_name="excavator", confidence=0.9, bbox=(0.0, 0.0, 1.0, 1.0)),
    ]

    detected_photos = run_pipeline(
        [non_working_photo, working_photo],
        WorkingHours(start=time(8), end=time(17)),
        detector,
    )

    assert len(detected_photos) == 1
    assert detected_photos[0].image is working_photo.image
    assert detected_photos[0].timestamp == working_photo.timestamp
    assert detected_photos[0].detections == detector.detect.return_value
    detector.detect.assert_called_once_with(working_photo.image)
