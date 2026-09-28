"""Tests for the YOLO detector."""

from __future__ import annotations

from unittest.mock import MagicMock

import numpy as np

from control_point.yolo_detector import YOLODetector


def test_detect_returns_plain_detection_data() -> None:
    """Convert an Ultralytics result into immutable Python detection data."""
    detector = YOLODetector.__new__(YOLODetector)
    detector.device = "cpu"
    detector.conf_threshold = 0.5

    boxes = MagicMock()
    boxes.xyxy.cpu.return_value.numpy.return_value = np.array([[1.0, 2.0, 30.0, 40.0]])
    boxes.conf.cpu.return_value.numpy.return_value = np.array([0.9])
    boxes.cls.cpu.return_value.numpy.return_value = np.array([1.0])
    result = MagicMock()
    result.boxes = boxes
    result.names = {1: "dump_truck"}

    model = MagicMock()
    model.predict.return_value = [result]
    detector.model = model

    image = np.zeros((64, 64, 3), dtype=np.uint8)
    detections = detector.detect(image)

    assert len(detections) == 1
    assert detections[0].class_id == 1
    assert detections[0].class_name == "dump_truck"
    assert detections[0].confidence == 0.9
    assert detections[0].bbox == (1.0, 2.0, 30.0, 40.0)
    model.predict.assert_called_once()
    _, kwargs = model.predict.call_args
    assert kwargs["source"] is image
    assert kwargs["device"] == "cpu"
    assert kwargs["conf"] == 0.5
    assert kwargs["verbose"] is False
