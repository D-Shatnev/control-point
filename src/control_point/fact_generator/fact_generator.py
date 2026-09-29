"""Generation of timestamped object-count facts from photos."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

import numpy as np

from control_point.detector import Detection
from control_point.fact_generator.pipeline_types import DetectedPhoto, TimedPhoto


class Detector(Protocol):
    """Minimal detector interface required by the fact generator."""

    def detect(self, image: np.ndarray) -> list[Detection]:
        """Detect objects in an image."""


def generate_facts(photos: Sequence[TimedPhoto], detector: Detector) -> list[DetectedPhoto]:
    """Detect objects in each photo without merging equal timestamps.

    Args:
        photos: Photos to process.
        detector: Initialized object detector.

    Returns:
        Processed photos in the same order as the input sequence.
    """
    return [
        DetectedPhoto(
            image=photo.image,
            timestamp=photo.timestamp,
            detections=detector.detect(photo.image),
        )
        for photo in photos
    ]
