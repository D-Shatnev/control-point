"""Tests for the canonical frame-to-facts-to-analytics application workflow."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from types import SimpleNamespace
from typing import ClassVar

import numpy as np
import pytest
from PIL import Image

from control_point.application.frame_analysis import FrameAnalysisService, InvalidFrameInputError, UploadedFrame
from control_point.detector import Detection
from control_point.storage import WorkingHours


def _jpeg() -> bytes:
    """Create a valid image payload for media-boundary validation tests."""
    output = io.BytesIO()
    Image.new("RGB", (1, 1), "white").save(output, format="JPEG")
    return output.getvalue()


@dataclass
class FakeProject:
    """Minimal project state consumed by frame analysis."""

    timezone: str = "Europe/Moscow"
    working_hours: WorkingHours = field(default_factory=lambda: WorkingHours(start=time(8), end=time(20)))


class FakeDetector:
    """Record images passed to the detector and return one known detection."""

    calls: ClassVar[list[np.ndarray]] = []

    def detect(self, image: np.ndarray) -> list[Detection]:
        type(self).calls.append(image)
        return [Detection(class_id=1, class_name="excavator", confidence=0.9, bbox=(1, 2, 3, 4))]


class FakeProjectService:
    """Retain persisted facts without a database dependency."""

    project: ClassVar[FakeProject] = FakeProject()
    created_facts: ClassVar[list[tuple]] = []
    operations: ClassVar[list[tuple[int, object, str | None]]] = []

    @classmethod
    def get_project(cls, _project_id: int) -> FakeProject:
        return cls.project

    @classmethod
    def create_fact(cls, *args) -> None:
        cls.created_facts.append(args)

    @classmethod
    def create_operation(cls, _project_id: int, *, kind: object) -> SimpleNamespace:
        cls.operations.append((1, kind, None))
        return SimpleNamespace(id=1)

    @classmethod
    def update_operation(cls, operation_id: int, *, status: object, message: str | None = None) -> None:
        cls.operations.append((operation_id, status, message))


class FakeAnalyticsService:
    """Record the project passed to analytics and return a stable sentinel."""

    project_ids: ClassVar[list[int]] = []

    @classmethod
    def analyze(cls, project_id: int) -> object:
        cls.project_ids.append(project_id)
        return "analytics-result"


def test_analysis_uses_run_pipeline_and_persists_only_working_hours_frames() -> None:
    """Off-shift frames bypass detector inference and do not become facts."""
    timestamps = {
        "inside.jpg": datetime(2026, 1, 1, 9, tzinfo=UTC),
        "outside.jpg": datetime(2026, 1, 1, 22, tzinfo=UTC),
    }
    FakeDetector.calls = []
    FakeProjectService.created_facts = []
    FakeProjectService.operations = []
    FakeAnalyticsService.project_ids = []
    service = FrameAnalysisService(
        detector_factory=FakeDetector,
        project_service=FakeProjectService,
        analytics_service=FakeAnalyticsService,
        timestamp_parser=lambda filename, _timezone: timestamps[filename],
        image_decoder=lambda content: np.array([[len(content)]], dtype=np.uint16),
    )

    result = service.analyze(
        5,
        [UploadedFrame("inside.jpg", _jpeg()), UploadedFrame("outside.jpg", _jpeg())],
    )

    assert result == "analytics-result"
    assert len(FakeDetector.calls) == 1
    assert len(FakeProjectService.created_facts) == 1
    project_id, captured_at, content, media_type, detections = FakeProjectService.created_facts[0]
    assert (project_id, captured_at, media_type) == (5, timestamps["inside.jpg"], "image/jpeg")
    assert content == _jpeg()
    assert detections[0].equipment_name == "excavator"
    assert FakeAnalyticsService.project_ids == [5]
    assert FakeProjectService.operations[-1][2] == "Media analysis completed"


def test_analysis_rejects_a_frame_without_a_timestamp() -> None:
    """Timestamp extraction errors are reported before detection starts."""
    service = FrameAnalysisService(
        detector_factory=FakeDetector,
        project_service=FakeProjectService,
        analytics_service=FakeAnalyticsService,
        timestamp_parser=lambda _filename, _timezone: None,
        image_decoder=lambda content: np.array([[len(content)]], dtype=np.uint16),
    )

    with pytest.raises(InvalidFrameInputError, match="Unable to extract a timestamp"):
        service.analyze(5, [UploadedFrame("unknown.jpg", b"image")])


def test_analysis_uses_exif_fallback_when_the_filename_has_no_timestamp() -> None:
    """Camera metadata supplies a capture time only after filename parsing fails."""
    captured_at = datetime(2026, 1, 1, 9, tzinfo=UTC)
    FakeDetector.calls = []
    FakeProjectService.created_facts = []
    FakeProjectService.operations = []
    service = FrameAnalysisService(
        detector_factory=FakeDetector,
        project_service=FakeProjectService,
        analytics_service=FakeAnalyticsService,
        timestamp_parser=lambda _filename, _timezone: None,
        exif_timestamp_parser=lambda _content, _timezone: captured_at,
        image_decoder=lambda content: np.array([[len(content)]], dtype=np.uint16),
    )

    service.analyze(5, [UploadedFrame("camera.jpg", _jpeg())])

    assert FakeProjectService.created_facts[0][1] == captured_at
