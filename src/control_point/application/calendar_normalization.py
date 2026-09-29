"""Calendar upload normalization for the PPR generator's CSV input contract."""

from __future__ import annotations

import csv
from datetime import date, datetime
from io import BytesIO, StringIO
from pathlib import Path

from python_calamine import CalamineError, load_workbook


class CalendarNormalizationError(ValueError):
    """Raised when a submitted calendar cannot become a valid CSV stream."""


_SPREADSHEET_EXTENSIONS = frozenset({".xlsx", ".xls"})


def normalize_calendar(filename: str, content: bytes) -> bytes:
    """Return UTF-8 CSV bytes for a CSV, XLSX, or XLS project calendar.

    The downstream generator owns the CSV schema; this adapter only converts
    the first non-empty spreadsheet sheet without changing row order.
    """
    suffix = Path(filename).suffix.lower()
    if not content:
        raise CalendarNormalizationError("calendar_file must not be empty")
    if suffix == ".csv":
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise CalendarNormalizationError("calendar_file must be UTF-8 encoded") from error
        return content
    if suffix not in _SPREADSHEET_EXTENSIONS:
        raise CalendarNormalizationError("calendar_file must be a CSV, XLSX, or XLS file")

    try:
        workbook = load_workbook(BytesIO(content))
        if not workbook.sheet_names:
            raise CalendarNormalizationError("calendar_file has no worksheets")
        rows = workbook.get_sheet_by_index(0).to_python()
    except (CalamineError, OSError, ValueError, IndexError) as error:
        raise CalendarNormalizationError("Unable to read the spreadsheet calendar") from error

    if not rows or not any(any(value is not None and str(value).strip() for value in row) for row in rows):
        raise CalendarNormalizationError("calendar_file has no rows")
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    for row in rows:
        writer.writerow([_csv_value(value) for value in row])
    return buffer.getvalue().encode("utf-8")


def _csv_value(value: object) -> object:
    """Serialize spreadsheet values without locale-dependent formatting."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return "" if value is None else value
