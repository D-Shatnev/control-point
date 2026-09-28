"""Ultralytics YOLO detector."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from ultralytics import YOLO


@dataclass(frozen=True, slots=True)
class Detection:
    """A single object detected in an image.

    Attributes:
        class_id: Model class identifier.
        class_name: Human-readable model class name.
        confidence: Detection confidence in the range from zero to one.
        bbox: Bounding box as ``(xmin, ymin, xmax, ymax)`` in image pixels.
    """

    class_id: int
    class_name: str
    confidence: float
    bbox: tuple[float, float, float, float]


class YOLODetector:
    """Load a YOLO model once and run warm inference on NumPy images."""

    def __init__(
        self,
        model_path: str | Path = "data/models/best.pt",
        device: str = "cuda:0",
        conf_threshold: float = 0.25,
    ) -> None:
        """Initialize the detector and warm up its inference backend.

        Args:
            model_path: Path to the Ultralytics YOLO checkpoint.
            device: Ultralytics device selector, for example ``cuda:0`` or ``cpu``.
            conf_threshold: Minimum confidence accepted for detections.

        Raises:
            ValueError: If the confidence threshold is outside the valid range.
        """
        if not 0.0 <= conf_threshold <= 1.0:
            raise ValueError("conf_threshold must be between 0.0 and 1.0")

        self.device = device
        self.conf_threshold = conf_threshold
        self.model = YOLO(model_path)
        self._warmup()

    def _warmup(self) -> None:
        """Initialize the selected inference backend with a representative image."""
        dummy_image = np.zeros((640, 640, 3), dtype=np.uint8)
        self.model.predict(source=dummy_image, device=self.device, verbose=False)

    def detect(self, image: np.ndarray) -> list[Detection]:
        """Detect objects in an RGB or BGR image.

        Args:
            image: Image data with shape ``(height, width, channels)``.

        Returns:
            Object detections in model confidence order.

        Raises:
            ValueError: If the input is not a three-channel image.
        """
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("image must have shape (height, width, 3)")

        result = self.model.predict(
            source=image,
            device=self.device,
            conf=self.conf_threshold,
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
