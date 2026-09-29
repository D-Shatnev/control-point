"""YOLO detector implementation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import yaml
from ultralytics import YOLO


@dataclass(frozen=True, slots=True)
class Detection:
    """A single object detected in an image.

    Attributes:
        class_id: Model class identifier.
        class_name: Human-readable model class name.
        confidence: Detection confidence in the range from zero to one.
        bbox: Bounding box as (xmin, ymin, xmax, ymax) in image pixels.
    """

    class_id: int
    class_name: str
    confidence: float
    bbox: tuple[float, float, float, float]


class YOLODetector:
    """Load a YOLO model once and run warm inference on NumPy images."""

    # Pylint's generic threshold does not fit the stable public inference API.
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    def __init__(
        self,
        model_path: str | Path = "data/models/yolo/construction_equipment_detector_best_portable.pt",
        device: str = "cuda:0",
        conf_threshold: float = 0.25,
        imgsz: int | None = None,
        iou_threshold: float | None = None,
        max_detections: int | None = None,
        training_args_path: str | Path | None = None,
    ) -> None:
        """Initialize the detector and warm up its inference backend.

        Args:
            model_path: Path to the Ultralytics YOLO checkpoint.
            device: Ultralytics device selector, for example cuda:0 or cpu.
            conf_threshold: Minimum confidence accepted for detections.
            imgsz: Square inference size. By default it is read from args.yaml.
            iou_threshold: IoU threshold used by non-maximum suppression. By
                default it is read from args.yaml.
            max_detections: Maximum detections retained per image. By default
                it is read from args.yaml.
            training_args_path: Training arguments file. Defaults to args.yaml
                located next to the checkpoint.

        Raises:
            ValueError: If an inference parameter is outside its valid range.
        """
        if not 0.0 <= conf_threshold <= 1.0:
            raise ValueError("conf_threshold must be between 0.0 and 1.0")

        model_path = Path(model_path)
        config_path = Path(training_args_path) if training_args_path is not None else model_path.with_name("args.yaml")
        training_args = self.load_training_args(config_path)

        self.device = device
        self.conf_threshold = conf_threshold
        self.imgsz = self._resolve_setting(imgsz, training_args, "imgsz", 640)
        self.iou_threshold = self._resolve_setting(iou_threshold, training_args, "iou", 0.7)
        self.max_detections = self._resolve_setting(max_detections, training_args, "max_det", 300)
        self._validate_inference_settings()
        self.model = YOLO(model_path)
        self._warmup()

    @staticmethod
    def load_training_args(path: Path) -> dict[str, Any]:
        """Read training settings when the checkpoint ships with args.yaml."""
        if not path.is_file():
            return {}

        with path.open(encoding="utf-8") as config_file:
            contents = yaml.safe_load(config_file)
        if not isinstance(contents, dict):
            raise ValueError(f"training arguments in {path} must be a mapping")
        return contents

    @staticmethod
    def _resolve_setting(
        explicit_value: int | float | None,
        training_args: dict[str, Any],
        key: str,
        fallback: int | float,
    ) -> int | float:
        """Prefer an explicit inference setting over training metadata."""
        return explicit_value if explicit_value is not None else training_args.get(key, fallback)

    def _validate_inference_settings(self) -> None:
        """Ensure settings from caller or YAML are valid for prediction."""
        if not isinstance(self.imgsz, int) or isinstance(self.imgsz, bool) or self.imgsz <= 0:
            raise ValueError("imgsz must be a positive integer")
        if not isinstance(self.iou_threshold, (int, float)) or isinstance(self.iou_threshold, bool):
            raise ValueError("iou_threshold must be a number between 0.0 and 1.0")
        if not 0.0 <= self.iou_threshold <= 1.0:
            raise ValueError("iou_threshold must be between 0.0 and 1.0")
        if (
            not isinstance(self.max_detections, int)
            or isinstance(self.max_detections, bool)
            or self.max_detections <= 0
        ):
            raise ValueError("max_detections must be a positive integer")

    def _warmup(self) -> None:
        """Initialize the selected inference backend with a representative image."""
        dummy_image = np.zeros((self.imgsz, self.imgsz, 3), dtype=np.uint8)
        self.model.predict(
            source=dummy_image,
            device=self.device,
            imgsz=self.imgsz,
            conf=self.conf_threshold,
            iou=self.iou_threshold,
            max_det=self.max_detections,
            verbose=False,
        )

    def detect(
        self,
        image: np.ndarray,
        *,
        color_space: Literal["BGR", "RGB"] = "BGR",
    ) -> list[Detection]:
        """Detect objects in an unsigned 8-bit RGB or BGR image.

        Args:
            image: Image data with shape (height, width, 3) and uint8 values.
            color_space: Channel order of image. BGR is the default for OpenCV
                compatibility; RGB input is converted to BGR before inference.

        Returns:
            Object detections in model confidence order.

        Raises:
            TypeError: If image is not a NumPy array.
            ValueError: If image does not use three channels, uint8 values, or a
                supported channel order.
        """
        if not isinstance(image, np.ndarray):
            raise TypeError("image must be a NumPy array")
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("image must have shape (height, width, 3)")
        if image.dtype != np.uint8:
            raise ValueError("image must use uint8 values")
        if color_space not in {"BGR", "RGB"}:
            raise ValueError('color_space must be "BGR" or "RGB"')

        source = image if color_space == "BGR" else np.ascontiguousarray(image[..., ::-1])

        result = self.model.predict(
            source=source,
            device=self.device,
            imgsz=self.imgsz,
            conf=self.conf_threshold,
            iou=self.iou_threshold,
            max_det=self.max_detections,
            verbose=False,
        )[0]
        boxes = result.boxes.xyxy.cpu().numpy()
        scores = result.boxes.conf.cpu().numpy()
        class_ids = result.boxes.cls.cpu().numpy().astype(int)
        names = result.names

        return [
            Detection(
                class_id=int(class_id),
                class_name=str(names[int(class_id)]),
                confidence=float(score),
                bbox=tuple(float(coordinate) for coordinate in box),
            )
            for box, score, class_id in zip(boxes, scores, class_ids, strict=True)
        ]
