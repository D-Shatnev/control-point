"""Media ingestion helpers used by application workflows."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import cv2
import numpy as np
from dateutil import parser as dateutil_parser

from control_point.detector import YOLODetector

_TIMESTAMP_PATTERNS: list[tuple[re.Pattern[str], tuple[str, ...]]] = [
    (
        re.compile(r"(\d{4})(\d{2})(\d{2})[_\-T](\d{2})(\d{2})(\d{2})"),
        ("year", "month", "day", "hour", "minute", "second"),
    ),
    (
        re.compile(r"(\d{4})[-_./](\d{2})[-_./](\d{2})[_\-T ](\d{2})[-_.:](\d{2})[-_.:](\d{2})"),
        ("year", "month", "day", "hour", "minute", "second"),
    ),
    (
        re.compile(r"(\d{2})[.\-/](\d{2})[.\-/](\d{4})[_\-T ](\d{2})[-_.:](\d{2})[-_.:](\d{2})"),
        ("day", "month", "year", "hour", "minute", "second"),
    ),
    (
        re.compile(r"(\d{4})(\d{2})(\d{2})[_\-T](\d{2})(\d{2})"),
        ("year", "month", "day", "hour", "minute"),
    ),
    (
        re.compile(r"(\d{4})[-_./](\d{2})[-_./](\d{2})[_\-T ](\d{2})[-_.:](\d{2})"),
        ("year", "month", "day", "hour", "minute"),
    ),
    (re.compile(r"(\d{4})(\d{2})(\d{2})"), ("year", "month", "day")),
    (re.compile(r"(\d{4})[-_./](\d{2})[-_./](\d{2})"), ("year", "month", "day")),
]


def _parse_naive_timestamp(filename: str) -> datetime | None:
    """Extract a naive timestamp from a camera filename when possible."""
    stem = Path(filename).stem
    for pattern, field_names in _TIMESTAMP_PATTERNS:
        match = pattern.search(stem)
        if match is None:
            continue
        values = dict(zip(field_names, (int(value) for value in match.groups()), strict=True))
        try:
            return datetime(
                values.get("year", 0),
                values.get("month", 1),
                values.get("day", 1),
                values.get("hour", 0),
                values.get("minute", 0),
                values.get("second", 0),
            )
        except ValueError:
            continue
    try:
        return dateutil_parser.parse(stem, fuzzy=True)
    except (OverflowError, TypeError, ValueError):
        return None


def parse_captured_at(filename: str, timezone: str) -> datetime | None:
    """Return the filename timestamp interpreted in ``timezone`` and converted to UTC."""
    timestamp = _parse_naive_timestamp(filename)
    if timestamp is None:
        return None
    return timestamp.replace(tzinfo=ZoneInfo(timezone)).astimezone(UTC)


def decode_image(data: bytes) -> np.ndarray:
    """Decode image bytes into a BGR array accepted by the detector.

    Raises:
        ValueError: If OpenCV cannot decode the supplied image bytes.
    """
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Unable to decode image")
    return image


@lru_cache(maxsize=1)
def get_detector() -> YOLODetector:
    """Return the process-wide detector instance."""
    return YOLODetector()
