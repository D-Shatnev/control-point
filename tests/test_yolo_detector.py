"""Tests for the YOLO detector."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from control_point.yolo_detector import YOLODetector


def test_detect_returns_plain_detection_data() -> None:
    """Convert an Ultralytics result into immutable Python detection data."""
    detector = YOLODetector.__new__(YOLODetector)
    detector.device = "cpu"
    detector.conf_threshold = 0.5
    detector.imgsz = 1280
    detector.iou_threshold = 0.7
    detector.max_detections = 300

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
    assert kwargs["imgsz"] == 1280
    assert kwargs["conf"] == 0.5
    assert kwargs["iou"] == 0.7
    assert kwargs["max_det"] == 300
    assert kwargs["verbose"] is False


def test_load_training_args_reads_inference_settings(tmp_path: Path) -> None:
    """Read inference defaults from the training metadata adjacent to a model."""
    config_path = tmp_path / "args.yaml"
    config_path.write_text("imgsz: 1280\niou: 0.7\nmax_det: 300\n", encoding="utf-8")

    assert YOLODetector.load_training_args(config_path) == {
        "imgsz": 1280,
        "iou": 0.7,
        "max_det": 300,
    }


def test_load_training_args_rejects_non_mapping(tmp_path: Path) -> None:
    """Fail clearly when an args file cannot represent named settings."""
    config_path = tmp_path / "args.yaml"
    config_path.write_text("- invalid\n", encoding="utf-8")

    with pytest.raises(ValueError, match="must be a mapping"):
        YOLODetector.load_training_args(config_path)
