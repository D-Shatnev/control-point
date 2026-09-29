# control_point/web_interface/services/captured_at_parser.py
"""Извлечение captured_at из имени файла кадра."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dateutil import parser as dateutil_parser


_PATTERNS: list[tuple[re.Pattern[str], tuple[str, ...]]] = [
    (re.compile(r"(\d{4})(\d{2})(\d{2})[_\-T](\d{2})(\d{2})(\d{2})"),
     ("year", "month", "day", "hour", "minute", "second")),
    (re.compile(r"(\d{4})[-_./](\d{2})[-_./](\d{2})[_\-T ](\d{2})[-_.:](\d{2})[-_.:](\d{2})"),
     ("year", "month", "day", "hour", "minute", "second")),
    (re.compile(r"(\d{2})[.\-/](\d{2})[.\-/](\d{4})[_\-T ](\d{2})[-_.:](\d{2})[-_.:](\d{2})"),
     ("day", "month", "year", "hour", "minute", "second")),
    (re.compile(r"(\d{4})(\d{2})(\d{2})[_\-T](\d{2})(\d{2})"),
     ("year", "month", "day", "hour", "minute")),
    (re.compile(r"(\d{4})[-_./](\d{2})[-_./](\d{2})[_\-T ](\d{2})[-_.:](\d{2})"),
     ("year", "month", "day", "hour", "minute")),
    (re.compile(r"(\d{4})(\d{2})(\d{2})"),
     ("year", "month", "day")),
    (re.compile(r"(\d{4})[-_./](\d{2})[-_./](\d{2})"),
     ("year", "month", "day")),
]


def _parse_naive(filename: str) -> datetime | None:
    stem = Path(filename).stem
    for pattern, order in _PATTERNS:
        match = pattern.search(stem)
        if not match:
            continue
        parts = dict(zip(order, (int(g) for g in match.groups())))
        try:
            return datetime(
                parts.get("year", 0),
                parts.get("month", 1),
                parts.get("day", 1),
                parts.get("hour", 0),
                parts.get("minute", 0),
                parts.get("second", 0),
            )
        except ValueError:
            continue
    try:
        return dateutil_parser.parse(stem, fuzzy=True)
    except (ValueError, OverflowError, TypeError):
        return None


def parse_captured_at(filename: str, timezone: str) -> datetime | None:
    """Имя файла → aware datetime в UTC.

    Args:
        filename: имя загруженного файла (с расширением).
        timezone: IANA-зона проекта, например "Europe/Moscow".

    Returns:
        aware datetime в UTC или None, если дату не удалось извлечь.
    """
    naive = _parse_naive(filename)
    if naive is None:
        return None
    return naive.replace(tzinfo=ZoneInfo(timezone)).astimezone(UTC)