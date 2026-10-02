"""Media ingestion helpers used by application workflows."""

from __future__ import annotations

import io
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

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
        ("month", "day", "year", "hour", "minute", "second"),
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

_FILENAME_DATETIME_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (
        re.compile(
            r"(?<!\d)(\d{4})[._/-]?(\d{2})[._/-]?(\d{2})[Tt _-]?(\d{2})[.:_-]?(\d{2})"
            r"(?:[.:_-]?(\d{2}))?(?:[,.](\d{1,6}))?(Z|[+-]\d{2}:?\d{2})?(?!\d)"
        ),
        ("year", "month", "day", "hour", "minute", "second", "microsecond", "offset"),
    ),
    (
        re.compile(
            r"(?<!\d)(\d{2})[._/-](\d{2})[._/-](\d{4})[Tt _-]?(\d{2})[.:_-]?(\d{2})"
            r"(?:[.:_-]?(\d{2}))?(?:[,.](\d{1,6}))?(Z|[+-]\d{2}:?\d{2})?(?!\d)"
        ),
        ("month", "day", "year", "hour", "minute", "second", "microsecond", "offset"),
    ),
    (
        re.compile(
            r"(?<!\d)(\d{2})[._/-](\d{2})[._/-](\d{4})[Tt _-]?(\d{2})[.:_-]?(\d{2})"
            r"(?:[.:_-]?(\d{2}))?(?:[,.](\d{1,6}))?(Z|[+-]\d{2}:?\d{2})?(?!\d)"
        ),
        ("day", "month", "year", "hour", "minute", "second", "microsecond", "offset"),
    ),
)

_MIN_CAPTURE_YEAR = 1970
_MAX_CAPTURE_YEAR = 2100


def _datetime_from_filename_match(match: re.Match[str], field_names: tuple[str, ...]) -> datetime | None:
    """Build a datetime from one common camera-name pattern, including offsets."""
    values = dict(zip(field_names, match.groups(), strict=True))
    try:
        timestamp = datetime(
            int(values.get("year", 0)),
            int(values.get("month", 0)),
            int(values.get("day", 0)),
            int(values.get("hour", 0)),
            int(values.get("minute", 0)),
            int(values["second"] or 0),
            int((values["microsecond"] or "").ljust(6, "0") or 0),
        )
    except ValueError:
        return None

    if not _MIN_CAPTURE_YEAR <= timestamp.year <= _MAX_CAPTURE_YEAR:
        return None

    offset = values.get("offset")
    if offset is None:
        return timestamp

    try:
        return datetime.fromisoformat(f"{timestamp.isoformat()}{'+00:00' if offset == 'Z' else offset}")
    except ValueError:
        return None


def _parse_naive_timestamp(filename: str) -> datetime | None:
    """Extract a timestamp explicitly from allowed camera filename patterns."""
    stem = Path(filename).stem

    for pattern, field_names in _FILENAME_DATETIME_PATTERNS:
        match = pattern.search(stem)
        if match is not None:
            timestamp = _datetime_from_filename_match(match, field_names)
            if timestamp is not None:
                return timestamp
    for pattern, field_names in _TIMESTAMP_PATTERNS:
        match = pattern.search(stem)
        if match is None:
            continue
        values = dict(zip(field_names, (int(value) for value in match.groups()), strict=True))
        try:
            timestamp = datetime(
                values.get("year", 0),
                values.get("month", 1),
                values.get("day", 1),
                values.get("hour", 0),
                values.get("minute", 0),
                values.get("second", 0),
            )
        except ValueError:
            continue
        if _MIN_CAPTURE_YEAR <= timestamp.year <= _MAX_CAPTURE_YEAR:
            return timestamp
    return None


def parse_captured_at(filename: str, timezone: str) -> datetime | None:
    """Return a filename timestamp in UTC, bounded to safe timezone execution."""
    timestamp = _parse_naive_timestamp(filename)
    if timestamp is None:
        return None

    try:
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=ZoneInfo(timezone))
        return timestamp.astimezone(UTC)
    except (ValueError, ZoneInfoNotFoundError):
        return None


def parse_exif_captured_at(content: bytes, timezone: str) -> datetime | None:
    """Read a photo's EXIF capture time and safely normalize it to UTC."""
    try:
        with Image.open(io.BytesIO(content)) as image:
            exif = image.getexif()
    except (OSError, UnidentifiedImageError):
        return None
    raw_timestamp = next((exif.get(tag) for tag in (36867, 36868, 306) if exif.get(tag)), None)
    if not isinstance(raw_timestamp, str):
        return None
    try:
        captured_at = datetime.strptime(raw_timestamp, "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    offset = next((exif.get(tag) for tag in (36881, 36882) if exif.get(tag)), None)
    if isinstance(offset, str) and re.fullmatch(r"[+-]\d{2}:\d{2}", offset):
        try:
            return datetime.fromisoformat(f"{captured_at.isoformat()}{offset}").astimezone(UTC)
        except ValueError:
            pass
    try:
        return captured_at.replace(tzinfo=ZoneInfo(timezone)).astimezone(UTC)
    except (ValueError, ZoneInfoNotFoundError):
        return None


def decode_image(data: bytes) -> np.ndarray:
    """Decode image bytes into a BGR array accepted by the detector."""
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Unable to decode image")
    return image


@lru_cache(maxsize=1)
def get_detector() -> YOLODetector:
    """Return the process-wide detector instance."""
    return YOLODetector()
