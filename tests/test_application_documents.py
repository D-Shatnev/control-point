"""Tests for the transport-independent document initialization workflow."""

from __future__ import annotations

import asyncio
import io
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest
from PIL import Image

from control_point.application.documents import (
    DocumentProcessingError,
    InvalidDocumentInputError,
    ProjectDocumentWorkflow,
    UploadedSource,
)
from control_point.ppr.generator.geometry import ObjectProfile
from control_point.ppr.models import PPR, PPRType
from control_point.storage import OperationStatus, ProjectDocument, SourceAssetKind


def _jpeg() -> bytes:
    """Create a minimal valid context image without a filesystem fixture."""
    output = io.BytesIO()
    Image.new("RGB", (1, 1), "white").save(output, format="JPEG")
    return output.getvalue()


@dataclass
class FakeProject:
    """Minimal project object needed by the workflow."""

    id: int


class FakeProjectService:
    """Capture persistence calls without requiring SQLite."""

    project = FakeProject(id=7)
    document: ProjectDocument | None = None
    created_ppr: PPR | None = None
    context: ObjectProfile | None = None
    source_assets: ClassVar[list[tuple[object, str, str, bytes]]] = []
    operations: ClassVar[list[tuple[int, object, str | None, int | None]]] = []

    @classmethod
    def get_project(cls, _project_id: int) -> FakeProject:
        return cls.project

    @classmethod
    def get_project_document(cls, _project_id: int) -> ProjectDocument | None:
        return cls.document

    @classmethod
    def create_project_document(cls, project_id: int, ppr: PPR) -> ProjectDocument:
        cls.created_ppr = ppr
        return ProjectDocument(
            id=1,
            project_id=project_id,
            name=ppr.name,
            document_type=ppr.document_type.value,
            jobs="[]",
        )

    @classmethod
    def add_context_info_to_project(cls, _project_id: int, context: ObjectProfile | None) -> None:
        cls.context = context

    @classmethod
    def create_operation(cls, _project_id: int, *, kind: object) -> SimpleNamespace:
        cls.operations.append((1, kind, None, None))
        return SimpleNamespace(id=1)

    @classmethod
    def update_operation(
        cls, operation_id: int, *, status: object, message: str | None = None, document_id: int | None = None
    ) -> None:
        cls.operations.append((operation_id, status, message, document_id))

    @classmethod
    def create_source_asset(
        cls, _project_id: int, *, kind: object, filename: str, media_type: str, content: bytes
    ) -> SimpleNamespace:
        cls.source_assets.append((kind, filename, media_type, content))
        return SimpleNamespace(id=len(cls.source_assets))

    @classmethod
    def attach_source_assets_to_document(cls, _project_id: int, _document_id: int, _asset_ids: list[int]) -> None:
        return None


class FakeExtractor:
    """Return a known PPR and retain the server-controlled source path."""

    path: Path | None = None

    async def parse_ppr(self, path: Path) -> PPR:
        type(self).path = path
        return PPR(name="Extracted PPR", document_type=PPRType.FULL)


class FakeGenerator:
    """Capture calendar/context inputs and produce a deterministic PPR."""

    calendar_path: Path | None = None
    frame_paths: list[Path] | None = None
    context = ObjectProfile(site_length_m=10)

    def analyze_site(self, paths: list[Path]) -> ObjectProfile:
        type(self).frame_paths = paths
        return self.context

    def generate(self, path: Path, context: ObjectProfile | None) -> PPR:
        type(self).calendar_path = path
        assert context == self.context
        return PPR(name="Generated PPR", document_type=PPRType.PARTIAL)


class FailingExtractor:
    """Model an extraction-provider failure without calling external services."""

    async def parse_ppr(self, _path: Path) -> PPR:
        raise RuntimeError("provider unavailable")


def workflow(tmp_path: Path) -> ProjectDocumentWorkflow:
    """Build an offline workflow using temporary server-controlled storage."""
    FakeProjectService.created_ppr = None
    FakeProjectService.context = None
    FakeProjectService.source_assets = []
    FakeProjectService.operations = []
    FakeExtractor.path = None
    FakeGenerator.calendar_path = None
    FakeGenerator.frame_paths = None
    return ProjectDocumentWorkflow(
        extractor_factory=FakeExtractor,
        generator_factory=FakeGenerator,
        project_service=FakeProjectService,
        input_directory_factory=lambda: tmp_path,
    )


def test_initialize_pdf_uses_the_extractor_with_a_server_generated_path(tmp_path: Path) -> None:
    """The PDF scenario persists a source without incorporating its client filename."""
    document = asyncio.run(
        workflow(tmp_path).initialize(
            7,
            ppr_file=UploadedSource("client document.pdf", b"%PDF-1.7 content"),
        )
    )

    assert document.name == "Extracted PPR"
    assert FakeExtractor.path is not None
    assert FakeExtractor.path.suffix == ".pdf"
    assert FakeExtractor.path.name != "client document.pdf"
    assert FakeProjectService.source_assets[0][0] is SourceAssetKind.PPR
    assert FakeProjectService.operations[-1][1] is OperationStatus.SUCCEEDED


def test_initialize_calendar_with_context_frames_uses_generator(tmp_path: Path) -> None:
    """The calendar-plus-frames scenario passes stored image paths to the generator."""
    document = asyncio.run(
        workflow(tmp_path).initialize(
            7,
            calendar_file=UploadedSource("calendar.csv", b"name,start,stop\nwork,2026-01-01,2026-01-02\n"),
            frames=(UploadedSource("context image.jpg", _jpeg()),),
        )
    )

    assert document.name == "Generated PPR"
    assert FakeGenerator.calendar_path is not None
    assert FakeGenerator.calendar_path.suffix == ".csv"
    assert FakeGenerator.frame_paths is not None
    assert FakeGenerator.frame_paths[0].name != "context image.jpg"
    assert FakeProjectService.context == FakeGenerator.context
    assert [asset[0] for asset in FakeProjectService.source_assets] == [
        SourceAssetKind.CALENDAR,
        SourceAssetKind.CONTEXT_FRAME,
    ]


def test_initialize_pdf_converts_processor_failure_to_a_stable_error(tmp_path: Path) -> None:
    """Provider errors do not leak implementation details through the workflow boundary."""
    service = ProjectDocumentWorkflow(
        extractor_factory=FailingExtractor,
        generator_factory=FakeGenerator,
        project_service=FakeProjectService,
        input_directory_factory=lambda: tmp_path,
    )

    with pytest.raises(DocumentProcessingError, match="Unable to extract a PPR"):
        asyncio.run(
            service.initialize(
                7,
                ppr_file=UploadedSource("document.pdf", b"%PDF-1.7 content"),
            )
        )


@pytest.mark.parametrize(
    ("ppr_file", "calendar_file", "frames"),
    [
        (None, None, ()),
        (UploadedSource("document.pdf", b"%PDF-1.7"), UploadedSource("calendar.csv", b"data"), ()),
        (UploadedSource("document.pdf", b"not a pdf"), None, ()),
        (None, UploadedSource("calendar.xlsx", b"data"), ()),
        (UploadedSource("document.pdf", b"%PDF-1.7"), None, (UploadedSource("context.jpg", b"image"),)),
    ],
)
def test_initialize_rejects_invalid_source_combinations(
    tmp_path: Path,
    ppr_file: UploadedSource | None,
    calendar_file: UploadedSource | None,
    frames: tuple[UploadedSource, ...],
) -> None:
    """Exactly one valid source scenario must be supplied before any processing starts."""
    with pytest.raises(InvalidDocumentInputError):
        asyncio.run(
            workflow(tmp_path).initialize(
                7,
                ppr_file=ppr_file,
                calendar_file=calendar_file,
                frames=frames,
            )
        )
