"""Tests for the YOLO detector."""

from __future__ import annotations

from inspect import signature
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from control_point.detector import Detection, YOLODetector


def test_default_checkpoint_is_portable() -> None:
    """Use the checkpoint whose serialized model class has a stable import path."""
    assert (
        signature(YOLODetector).parameters["model_path"].default
        == "data/models/yolo/construction_equipment_detector_best_portable.pt"
    )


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
    assert isinstance(detections[0], Detection)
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


def test_detect_converts_rgb_input_to_bgr() -> None:
    """Convert RGB input before passing it to the BGR-oriented YOLO backend."""
    detector = YOLODetector.__new__(YOLODetector)
    detector.device = "cpu"
    detector.conf_threshold = 0.5
    detector.imgsz = 1280
    detector.iou_threshold = 0.7
    detector.max_detections = 300

    result = MagicMock()
    result.boxes.xyxy.cpu.return_value.numpy.return_value = np.empty((0, 4))
    result.boxes.conf.cpu.return_value.numpy.return_value = np.empty(0)
    result.boxes.cls.cpu.return_value.numpy.return_value = np.empty(0)
    model = MagicMock()
    model.predict.return_value = [result]
    detector.model = model

    rgb_image = np.array([[[255, 0, 10]]], dtype=np.uint8)
    detector.detect(rgb_image, color_space="RGB")

    source = model.predict.call_args.kwargs["source"]
    assert np.array_equal(source, np.array([[[10, 0, 255]]], dtype=np.uint8))
    assert source.flags.c_contiguous


@pytest.mark.parametrize(
    ("image", "color_space", "error"),
    [
        (np.zeros((64, 64), dtype=np.uint8), "BGR", "shape"),
        (np.zeros((64, 64, 3), dtype=np.float32), "BGR", "uint8"),
        (np.zeros((64, 64, 3), dtype=np.uint8), "HSV", "color_space"),
    ],
)
def test_detect_rejects_invalid_input(
    image: np.ndarray,
    color_space: str,
    error: str,
) -> None:
    """Reject unsupported image layouts, data types, and color spaces."""
    detector = YOLODetector.__new__(YOLODetector)

    with pytest.raises(ValueError, match=error):
        detector.detect(image, color_space=color_space)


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
