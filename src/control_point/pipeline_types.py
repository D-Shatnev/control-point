"""Data models shared by the photo processing pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

import numpy as np


@dataclass(frozen=True, slots=True)
class TimedPhoto:
    """An image captured at a specific point in time.

    Attributes:
        timestamp: Capture timestamp used for filtering and fact aggregation.
        image: Three-channel image data accepted by the detector.
    """

    timestamp: datetime
    image: np.ndarray


@dataclass(frozen=True, slots=True)
class WorkingHours:
    """Daily working interval independent of the day of week.

    Both values set to ``None`` represent a round-the-clock schedule. A start
    time later than the end time represents an interval crossing midnight.

    Attributes:
        start: Inclusive start of the working interval.
        end: Exclusive end of the working interval.

    Raises:
        ValueError: If only one boundary is set or both boundaries are equal.
    """

    start: time | None = None
    end: time | None = None

    def __post_init__(self) -> None:
        """Validate that the schedule has an unambiguous meaning."""
        if (self.start is None) != (self.end is None):
            raise ValueError("start and end must both be set or both be None")
        if self.start is not None and self.start == self.end:
            raise ValueError("start and end must not be equal")


@dataclass(frozen=True, slots=True)
class TimedFact:
    """Object counts aggregated for a single capture timestamp.

    Attributes:
        timestamp: Timestamp shared by the processed photos.
        objects: Count of detected objects keyed by model class name.
    """

    timestamp: datetime
    objects: dict[str, int]
