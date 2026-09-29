"""Transport-independent project-document initialization workflows."""

from __future__ import annotations

import csv
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from control_point.application.calendar_normalization import CalendarNormalizationError, normalize_calendar
from control_point.application.projects import ProjectService
from control_point.application.upload_validation import (
    UploadValidationError,
    validate_calendar,
    validate_image,
    validate_pdf,
)
from control_point.constants import get_input_data_dir
from control_point.ppr.extractor import PPRExtractor
from control_point.ppr.generator import PPRGenerator
from control_point.storage import OperationKind, OperationStatus, ProjectDocument, SourceAssetKind
from control_point.vlm import get_client


class ProjectDocumentWorkflowError(Exception):
    """Base error for an invalid or unsuccessful document initialization."""


class ProjectNotFoundError(ProjectDocumentWorkflowError):
    """Raised when a document is requested for an unknown project."""


class ProjectDocumentExistsError(ProjectDocumentWorkflowError):
    """Raised when a project already has an initialized document."""


class InvalidDocumentInputError(ProjectDocumentWorkflowError):
    """Raised when uploaded sources do not match a supported scenario."""


class DocumentProcessingError(ProjectDocumentWorkflowError):
    """Raised when an extractor or generator cannot create a PPR."""


@dataclass(frozen=True, slots=True)
class UploadedSource:
    """One uploaded source represented without an HTTP framework dependency."""

    filename: str
    content: bytes
    media_type: str = "application/octet-stream"


def _build_generator() -> PPRGenerator:
    """Build the default calendar-to-PPR generator."""
    return PPRGenerator(get_client())


class ProjectDocumentWorkflow:
    """Initialize a project document from a PPR PDF or calendar source."""

    _IMAGE_EXTENSIONS = frozenset({".jpeg", ".jpg", ".png", ".webp"})

    def __init__(
        self,
        *,
        extractor_factory: Callable[[], PPRExtractor] = PPRExtractor,
        generator_factory: Callable[[], PPRGenerator] = _build_generator,
        project_service: type[ProjectService] = ProjectService,
        input_directory_factory: Callable[[], Path] = get_input_data_dir,
        calendar_normalizer: Callable[[str, bytes], bytes] = normalize_calendar,
    ) -> None:
        """Accept workflow dependencies explicitly for production and offline tests."""
        self._extractor_factory = extractor_factory
        self._generator_factory = generator_factory
        self._project_service = project_service
        self._input_directory_factory = input_directory_factory
        self._calendar_normalizer = calendar_normalizer

    async def initialize(
        self,
        project_id: int,
        *,
        ppr_file: UploadedSource | None = None,
        calendar_file: UploadedSource | None = None,
        frames: Sequence[UploadedSource] = (),
    ) -> ProjectDocument:
        """Create a document using exactly one supported source scenario.

        Accepted scenarios are a PPR PDF, a calendar CSV, or a calendar CSV
        enriched with one or more site-context images.
        """
        project = self._project_service.get_project(project_id)
        if project is None:
            raise ProjectNotFoundError
        if self._project_service.get_project_document(project_id) is not None:
            raise ProjectDocumentExistsError

        frames = tuple(frames)
        self._validate_sources(ppr_file, calendar_file, frames)
        operation = self._project_service.create_operation(project.id, kind=OperationKind.DOCUMENT_INITIALIZATION)
        asset_ids: list[int] = []
        try:
            self._project_service.update_operation(operation.id, status=OperationStatus.RUNNING)
            asset_ids = self._store_source_assets(project.id, ppr_file, calendar_file, frames)
            source_directory = self._project_directory(project.id)
            if ppr_file is not None:
                ppr_path = self._store(source_directory, ppr_file, ".pdf")
                ppr = await self._extract_ppr(ppr_path)
                document = self._project_service.create_project_document(project.id, ppr)
                self._complete_operation(project.id, operation.id, document.id, asset_ids, "PPR document extracted")
                return document

            calendar_path = self._store_normalized_calendar(source_directory, calendar_file)
            generator = self._generator_factory()
            site_context = None
            if frames:
                frame_paths = [self._store_frame(source_directory, frame) for frame in frames]
                site_context = generator.analyze_site(frame_paths)
            ppr = generator.generate(calendar_path, site_context)
        except (CalendarNormalizationError, csv.Error, UnicodeDecodeError, ValueError) as error:
            self._project_service.update_operation(operation.id, status=OperationStatus.FAILED, message=str(error))
            raise InvalidDocumentInputError(f"Unable to read the calendar: {error}") from error
        except DocumentProcessingError as error:
            self._project_service.update_operation(operation.id, status=OperationStatus.FAILED, message=str(error))
            raise
        except Exception as error:
            self._project_service.update_operation(
                operation.id, status=OperationStatus.FAILED, message="Unable to generate a project document"
            )
            raise DocumentProcessingError("Unable to generate a PPR from the calendar") from error
        if ppr is None:
            self._project_service.update_operation(
                operation.id, status=OperationStatus.FAILED, message="Unable to generate a PPR from the calendar"
            )
            raise DocumentProcessingError("Unable to generate a PPR from the calendar")

        document = self._project_service.create_project_document(project.id, ppr)
        self._project_service.add_context_info_to_project(project.id, site_context)
        self._complete_operation(project.id, operation.id, document.id, asset_ids, "PPR document generated")
        return document

    def _validate_sources(
        self,
        ppr_file: UploadedSource | None,
        calendar_file: UploadedSource | None,
        frames: Sequence[UploadedSource],
    ) -> None:
        """Validate the PPR, calendar, and optional context-frame combination."""
        if (ppr_file is None) == (calendar_file is None):
            raise InvalidDocumentInputError("Provide exactly one of ppr_file or calendar_file")
        if ppr_file is not None and frames:
            raise InvalidDocumentInputError("frames are allowed only with calendar_file")
        if ppr_file is not None:
            self._validate_pdf(ppr_file)
        if calendar_file is not None:
            self._validate_calendar(calendar_file)
        for frame in frames:
            self._validate_frame(frame)

    @staticmethod
    def _validate_pdf(source: UploadedSource) -> None:
        """Ensure the uploaded PPR source is a non-empty PDF."""
        if Path(source.filename).suffix.lower() != ".pdf":
            raise InvalidDocumentInputError("ppr_file must be a PDF")
        try:
            validate_pdf(source.content, "ppr_file")
        except UploadValidationError as error:
            raise InvalidDocumentInputError(str(error)) from error

    @staticmethod
    def _validate_calendar(source: UploadedSource) -> None:
        """Ensure calendar input uses one of the formats promised by the UI."""
        if Path(source.filename).suffix.lower() not in {".csv", ".xlsx", ".xls"}:
            raise InvalidDocumentInputError("calendar_file must be a CSV, XLSX, or XLS file")
        try:
            validate_calendar(source.content, Path(source.filename).suffix.lower(), "calendar_file")
        except UploadValidationError as error:
            raise InvalidDocumentInputError(str(error)) from error

    def _validate_frame(self, source: UploadedSource) -> None:
        """Ensure optional site-context images have a supported image extension."""
        if Path(source.filename).suffix.lower() not in self._IMAGE_EXTENSIONS:
            raise InvalidDocumentInputError("frames must be JPEG, PNG, or WEBP images")
        try:
            validate_image(source.content, "frames")
        except UploadValidationError as error:
            raise InvalidDocumentInputError(str(error)) from error

    def _project_directory(self, project_id: int) -> Path:
        """Create and return the project's server-controlled input directory."""
        directory = self._input_directory_factory() / "projects" / str(project_id)
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    @staticmethod
    def _store(directory: Path, source: UploadedSource | None, suffix: str) -> Path:
        """Store one validated source under a server-generated filename."""
        if source is None:
            raise InvalidDocumentInputError("Required source file is missing")
        path = directory / f"{uuid.uuid4()}{suffix}"
        path.write_bytes(source.content)
        return path

    def _store_frame(self, directory: Path, frame: UploadedSource) -> Path:
        """Store one validated context frame without trusting its original filename."""
        return self._store(directory, frame, Path(frame.filename).suffix.lower())

    async def _extract_ppr(self, ppr_path: Path):
        """Extract a PPR while normalizing provider failures at the use-case boundary."""
        try:
            ppr = await self._extractor_factory().parse_ppr(ppr_path)
        except Exception as error:
            raise DocumentProcessingError("Unable to extract a PPR from the PDF") from error
        if ppr is None:
            raise DocumentProcessingError("Unable to extract a PPR from the PDF")
        return ppr

    def _store_normalized_calendar(self, directory: Path, source: UploadedSource | None) -> Path:
        """Normalize a CSV, XLSX, or XLS source to the generator's CSV contract."""
        if source is None:
            raise InvalidDocumentInputError("Required source file is missing")
        content = self._calendar_normalizer(source.filename, source.content)
        return self._store(directory, UploadedSource("calendar.csv", content, "text/csv"), ".csv")

    def _store_source_assets(
        self,
        project_id: int,
        ppr_file: UploadedSource | None,
        calendar_file: UploadedSource | None,
        frames: Sequence[UploadedSource],
    ) -> list[int]:
        """Persist all accepted original uploads before calling external providers."""
        sources: list[tuple[SourceAssetKind, UploadedSource]] = []
        if ppr_file is not None:
            sources.append((SourceAssetKind.PPR, ppr_file))
        if calendar_file is not None:
            sources.append((SourceAssetKind.CALENDAR, calendar_file))
        sources.extend((SourceAssetKind.CONTEXT_FRAME, frame) for frame in frames)
        return [
            self._project_service.create_source_asset(
                project_id,
                kind=kind,
                filename=source.filename,
                media_type=source.media_type,
                content=source.content,
            ).id
            for kind, source in sources
        ]

    def _complete_operation(
        self,
        project_id: int,
        operation_id: int,
        document_id: int,
        asset_ids: list[int],
        message: str,
    ) -> None:
        """Link inputs to a document and mark the tracked workflow as successful."""
        self._project_service.attach_source_assets_to_document(project_id, document_id, asset_ids)
        self._project_service.update_operation(
            operation_id,
            status=OperationStatus.SUCCEEDED,
            message=message,
            document_id=document_id,
        )
