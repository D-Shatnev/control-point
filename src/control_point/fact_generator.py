"""Generation of timestamped object-count facts from photos."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

import numpy as np

from control_point.pipeline_types import TimedFact, TimedPhoto
from control_point.yolo_detector import Detection


class Detector(Protocol):
    """Minimal detector interface required by the fact generator."""

    def detect(self, image: np.ndarray) -> list[Detection]:
        """Detect objects in an image."""


def generate_facts(photos: Sequence[TimedPhoto], detector: Detector) -> list[TimedFact]:
    """Detect and aggregate object counts for each exact photo timestamp.

    Args:
        photos: Photos to process.
        detector: Initialized object detector.

    Returns:
        Facts sorted chronologically. Counts from photos with equal timestamps
        are summed rather than deduplicated.
    """
    counts_by_timestamp: defaultdict[datetime, Counter[str]] = defaultdict(Counter)
    for photo in photos:
        counts_by_timestamp[photo.timestamp].update(
            detection.class_name for detection in detector.detect(photo.image)
        )

    return [
        TimedFact(timestamp=timestamp, objects=dict(counts))
        for timestamp, counts in sorted(counts_by_timestamp.items())
    ]
