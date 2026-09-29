"""Boundary tests for content-based upload validation."""

from __future__ import annotations

import pytest

from control_point.application.upload_validation import (
    UploadValidationError,
    validate_calendar,
    validate_image,
    validate_pdf,
)


def test_document_validators_reject_mismatched_file_content() -> None:
    """Extensions and media headers alone cannot bypass source validation."""
    with pytest.raises(UploadValidationError, match="must be a PDF"):
        validate_pdf(b"not a PDF", "ppr_file")
    with pytest.raises(UploadValidationError, match="XLSX"):
        validate_calendar(b"not a workbook", ".xlsx", "calendar_file")
    with pytest.raises(UploadValidationError, match="valid JPEG"):
        validate_image(b"not an image", "frames")
