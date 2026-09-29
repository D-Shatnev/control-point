"""Tests for timestamp extraction and cached detector lifecycle helpers."""

from __future__ import annotations

import io
from datetime import UTC, datetime

from PIL import Image

from control_point.application import media


def _jpeg_with_exif(timestamp: str, offset: str | None = None) -> bytes:
    """Build one in-memory JPEG carrying standard camera capture metadata."""
    exif = Image.Exif()
    exif[36867] = timestamp
    if offset is not None:
        exif[36881] = offset
    output = io.BytesIO()
    Image.new("RGB", (1, 1), "white").save(output, format="JPEG", exif=exif)
    return output.getvalue()


def test_parse_exif_captured_at_uses_camera_offset_before_project_timezone() -> None:
    """The absolute EXIF offset wins over a project timezone fallback."""
    captured_at = media.parse_exif_captured_at(
        _jpeg_with_exif("2026:01:02 03:04:05", "+05:00"),
        "Europe/Moscow",
    )

    assert captured_at == datetime(2026, 1, 1, 22, 4, 5, tzinfo=UTC)


def test_parse_exif_captured_at_uses_project_timezone_without_offset() -> None:
    """Naive camera EXIF values retain the established project-timezone policy."""
    captured_at = media.parse_exif_captured_at(_jpeg_with_exif("2026:01:02 03:04:05"), "Europe/Moscow")

    assert captured_at == datetime(2026, 1, 2, 0, 4, 5, tzinfo=UTC)


def test_get_detector_reuses_one_process_instance(monkeypatch) -> None:
    """The existing detector accessor remains the single process-level lifecycle owner."""
    created: list[object] = []

    class FakeDetector:
        """Avoid loading an inference checkpoint in the lifecycle assertion."""

        def __init__(self) -> None:
            created.append(self)

    media.get_detector.cache_clear()
    monkeypatch.setattr(media, "YOLODetector", FakeDetector)

    assert media.get_detector() is media.get_detector()
    assert len(created) == 1
    media.get_detector.cache_clear()
