# server/services/datetime_parser.py
"""
Извлечение даты и времени из имени файла.

ИСПОЛЬЗОВАНИЕ:
    Парсит дату/время из имени файла с фотографией стройки.
    Формат заранее неизвестен — используется dateutil.parser с русским
    форматом (день-месяц-год).

ПОДДЕРЖИВАЕМЫЕ ФОРМАТЫ (примеры):
    2024-05-20_14-30-00.jpg
    2024.05.20_14.30.00.jpg
    IMG_20240520_143000.jpg
    photo_20.05.2024_14-30.jpg
    Снимок_20-05-2024_14-30-00.jpg
    camera_2024-05-20T14:30:00.jpg

ПРИНЦИП:
    1. Отделяем расширение файла.
    2. Заменяем типичные разделители на пробелы/двоеточия.
    3. Пытаемся распарсить через dateutil.parser с dayfirst=True (русский формат).
    4. Если не удалось — пробуем ещё несколько стратегий.
"""

import re
from datetime import datetime
from pathlib import Path

from dateutil import parser as dateutil_parser
from dateutil.parser import ParserError


# ============================================================
# Регулярные выражения
# ============================================================

# Основной шаблон: дата + время
#   YYYY-MM-DD HH:MM:SS
#   YYYY.MM.DD HH.MM.SS
#   YYYYMMDD_HHMMSS
#   DD-MM-YYYY HH-MM-SS
#   DD.MM.YYYY HH.MM.SS
DATETIME_PATTERN = re.compile(
    r"(\d{4}[-.]\d{2}[-.]\d{2})"          # YYYY-MM-DD или YYYY.MM.DD
    r"[T\s_-]*"
    r"(\d{2}[-:.]\d{2}[-:.]\d{2})?",      # HH-MM-SS (опционально)
)

# Компактный формат: YYYYMMDD_HHMMSS или YYYYMMDDHHMMSS
COMPACT_PATTERN = re.compile(
    r"(\d{4})(\d{2})(\d{2})"              # YYYY MM DD
    r"[T\s_-]*"
    r"(\d{2})(\d{2})(\d{2})?",            # HH MM SS (опционально)
)

# Формат DD-MM-YYYY или DD.MM.YYYY
DAY_FIRST_PATTERN = re.compile(
    r"(\d{2})[-.](\d{2})[-.](\d{4})"      # DD MM YYYY
    r"[T\s_-]*"
    r"(\d{2})[-:.](\d{2})[-:.](\d{2})?",  # HH MM SS (опционально)
)


# ============================================================
# Основная функция
# ============================================================

def extract_datetime(filename: str) -> datetime | None:
    """
    Извлекает дату и время из имени файла.

    Возвращает datetime или None, если не удалось распарсить.

    Примеры:
        "2024-05-20_14-30-00.jpg"       → datetime(2024, 5, 20, 14, 30, 0)
        "IMG_20240520_143000.jpg"       → datetime(2024, 5, 20, 14, 30, 0)
        "photo_20.05.2024_14-30.jpg"    → datetime(2024, 5, 20, 14, 30, 0)
        "screenshot.jpg"                 → None
    """
    stem = Path(filename).stem  # без расширения

    # --- попытка 1: компактный формат (YYYYMMDD_HHMMSS) ---
    dt = _try_compact(stem)
    if dt:
        return dt

    # --- попытка 2: день-первый (DD-MM-YYYY HH-MM-SS) ---
    dt = _try_day_first(stem)
    if dt:
        return dt

    # --- попытка 3: dateutil с dayfirst=True ---
    dt = _try_dateutil(stem, dayfirst=True)
    if dt:
        return dt

    # --- попытка 4: dateutil без указания формата ---
    dt = _try_dateutil(stem, dayfirst=False)
    if dt:
        return dt

    return None


# ============================================================
# Внутренние стратегии
# ============================================================

def _try_compact(stem: str) -> datetime | None:
    """YYYYMMDD_HHMMSS или YYYYMMDDHHMMSS."""
    match = COMPACT_PATTERN.search(stem)
    if not match:
        return None

    year, month, day, hour, minute, second = match.groups()
    try:
        return datetime(
            int(year),
            int(month),
            int(day),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
        )
    except ValueError:
        return None


def _try_day_first(stem: str) -> datetime | None:
    """DD-MM-YYYY HH-MM-SS или DD.MM.YYYY HH.MM.SS."""
    match = DAY_FIRST_PATTERN.search(stem)
    if not match:
        return None

    day, month, year, hour, minute, second = match.groups()
    try:
        return datetime(
            int(year),
            int(month),
            int(day),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
        )
    except ValueError:
        return None


def _try_dateutil(stem: str, dayfirst: bool) -> datetime | None:
    """Пробует распарсить через dateutil.parser."""
    # заменяем типичные разделители
    cleaned = stem.replace("_", " ").replace("-", " ").replace(".", " ")

    try:
        return dateutil_parser.parse(cleaned, dayfirst=dayfirst, fuzzy=True)
    except (ParserError, ValueError, OverflowError):
        return None


# ============================================================
# CLI для отладки
# ============================================================

if __name__ == "__main__":
    test_files = [
        "2024-05-20_14-30-00.jpg",
        "2024.05.20_14.30.00.jpg",
        "IMG_20240520_143000.jpg",
        "photo_20.05.2024_14-30.jpg",
        "Снимок_20-05-2024_14-30-00.jpg",
        "camera_2024-05-20T14:30:00.jpg",
        "screenshot.jpg",
        "frame_001.png",
    ]

    for name in test_files:
        dt = extract_datetime(name)
        print(f"{name:40s} → {dt}")