"""Content-based validation for untrusted document and image uploads."""

from __future__ import annotations

import io

from PIL import Image, UnidentifiedImageError

from control_point.constants import get_max_image_pixels, get_max_upload_bytes


class UploadValidationError(ValueError):
    """Raised when an upload is too large or does not match its declared role."""


_IMAGE_MEDIA_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


def validate_upload_size(content: bytes, field_name: str) -> None:
    """Reject empty and oversized uploads before costly provider processing."""
    if not content:
        raise UploadValidationError(f"{field_name} must not be empty")
    if len(content) > get_max_upload_bytes():
        raise UploadValidationError(f"{field_name} exceeds the configured upload size limit")


def validate_image(content: bytes, field_name: str) -> str:
    """Verify image bytes and return their media type derived from the content."""
    validate_upload_size(content, field_name)
    try:
        with Image.open(io.BytesIO(content)) as image:
            image.verify()
        with Image.open(io.BytesIO(content)) as image:
            media_type = _IMAGE_MEDIA_TYPES.get(image.format or "")
            pixels = image.width * image.height
    except (OSError, UnidentifiedImageError) as error:
        raise UploadValidationError(f"{field_name} must contain a valid JPEG, PNG, or WEBP image") from error
    if media_type is None:
        raise UploadValidationError(f"{field_name} must contain a JPEG, PNG, or WEBP image")
    if pixels > get_max_image_pixels():
        raise UploadValidationError(f"{field_name} exceeds the configured image pixel limit")
    return media_type


def validate_pdf(content: bytes, field_name: str) -> None:
    """Check the mandatory PDF signature and common upload-size constraints."""
    validate_upload_size(content, field_name)
    if not content.startswith(b"%PDF-"):
        raise UploadValidationError(f"{field_name} must be a PDF")


def validate_calendar(content: bytes, suffix: str, field_name: str) -> None:
    """Validate calendar content enough to reject mismatched binary uploads early."""
    validate_upload_size(content, field_name)
    if suffix == ".csv":
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise UploadValidationError(f"{field_name} CSV must be UTF-8 encoded") from error
    elif suffix == ".xlsx" and not content.startswith(b"PK"):
        raise UploadValidationError(f"{field_name} must contain an XLSX workbook")
    elif suffix == ".xls" and not content.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
        raise UploadValidationError(f"{field_name} must contain an XLS workbook")
