"""Application workflow from uploaded frames to persisted facts and analytics."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from control_point.analytics import AnalyticsResult
from control_point.application.analytics import AnalyticsService
from control_point.application.media import decode_image, get_detector, parse_captured_at, parse_exif_captured_at
from control_point.application.projects import ProjectService
from control_point.application.upload_validation import UploadValidationError, validate_image
from control_point.constants import get_max_frames_per_request
from control_point.detector import YOLODetector
from control_point.fact_generator import run_pipeline
from control_point.fact_generator.pipeline_types import TimedPhoto, WorkingHours as PipelineWorkingHours
from control_point.storage import FactDetectionInput, OperationKind, OperationStatus


class FrameAnalysisError(Exception):
    """Base error for an invalid or unsuccessful frame-analysis request."""


class AnalysisProjectNotFoundError(FrameAnalysisError):
    """Raised when frames are submitted for an unknown project."""


class InvalidFrameInputError(FrameAnalysisError):
    """Raised when an uploaded frame cannot be timestamped or decoded."""


@dataclass(frozen=True, slots=True)
class UploadedFrame:
    """One uploaded media frame without an HTTP-framework dependency."""

    filename: str
    content: bytes
    media_type: str = "image/jpeg"


class FrameAnalysisService:
    """Persist working-hours detections and refresh project analytics in one use case."""

    def __init__(
        self,
        *,
        detector_factory: Callable[[], YOLODetector] = get_detector,
        project_service: type[ProjectService] = ProjectService,
        analytics_service: type[AnalyticsService] = AnalyticsService,
        timestamp_parser: Callable[[str, str], datetime | None] = parse_captured_at,
        exif_timestamp_parser: Callable[[bytes, str], datetime | None] = parse_exif_captured_at,
        image_decoder: Callable[[bytes], np.ndarray] = decode_image,
    ) -> None:
        """Accept explicit dependencies for production and offline test execution."""
        self._detector_factory = detector_factory
        self._project_service = project_service
        self._analytics_service = analytics_service
        self._timestamp_parser = timestamp_parser
        self._exif_timestamp_parser = exif_timestamp_parser
        self._image_decoder = image_decoder

    def analyze(self, project_id: int, frames: Sequence[UploadedFrame]) -> AnalyticsResult:
        """Run the canonical frame-to-facts-to-analytics pipeline.

        Frames outside the project's daily working schedule are deliberately
        skipped by [`run_pipeline`]; they do not invoke detector inference and
        do not become persisted facts.
        """
        project = self._project_service.get_project(project_id)
        if project is None:
            raise AnalysisProjectNotFoundError
        if not frames:
            raise InvalidFrameInputError("Provide at least one frame")
        if len(frames) > get_max_frames_per_request():
            raise InvalidFrameInputError("Too many frames in one request")

        operation = self._project_service.create_operation(project_id, kind=OperationKind.MEDIA_ANALYSIS)
        try:
            self._project_service.update_operation(operation.id, status=OperationStatus.RUNNING)
            timed_photos: list[TimedPhoto] = []
            sources_by_image: dict[int, UploadedFrame] = {}
            for frame in frames:
                captured_at = self._timestamp_parser(frame.filename, project.timezone)
                if captured_at is None:
                    captured_at = self._exif_timestamp_parser(frame.content, project.timezone)
                if captured_at is None:
                    raise InvalidFrameInputError(f"Unable to extract a timestamp from {frame.filename!r}")
                try:
                    media_type = validate_image(frame.content, "frames")
                except UploadValidationError as error:
                    raise InvalidFrameInputError(str(error)) from error
                try:
                    image = self._image_decoder(frame.content)
                except ValueError as error:
                    raise InvalidFrameInputError(f"Unable to decode {frame.filename!r}: {error}") from error
                timed_photos.append(TimedPhoto(timestamp=captured_at, image=image))
                sources_by_image[id(image)] = UploadedFrame(frame.filename, frame.content, media_type)

            schedule = PipelineWorkingHours(
                start=project.working_hours.start,
                end=project.working_hours.end,
            )
            detected_photos = run_pipeline(timed_photos, schedule, self._detector_factory())
            for detected_photo in detected_photos:
                source = sources_by_image[id(detected_photo.image)]
                detections = [
                    FactDetectionInput(equipment_name=detection.class_name, bbox=detection.bbox)
                    for detection in detected_photo.detections
                ]
                self._project_service.create_fact(
                    project_id,
                    detected_photo.timestamp,
                    source.content,
                    source.media_type,
                    detections,
                )
            result = self._analytics_service.analyze(project_id)
        except Exception as error:
            self._project_service.update_operation(operation.id, status=OperationStatus.FAILED, message=str(error))
            raise
        self._project_service.update_operation(
            operation.id,
            status=OperationStatus.SUCCEEDED,
            message="Media analysis completed",
        )
        return result
