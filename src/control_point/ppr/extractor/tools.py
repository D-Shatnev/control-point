"""Bounded PDF-reading tools used by the PPR extraction agent.

The agent first explores pages with ``describe_pages`` and then reads the
needed content through ``get_pages_content``. ``PPRDeps.tables_map`` decides
whether a page is returned as text or a PNG image.
"""

from pathlib import Path

import pdfplumber
import pymupdf
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.messages import BinaryContent, ToolReturn

from control_point.ppr.extractor.dependencies import PPRDeps

RENDER_DPI = 150
MIN_TEXT_LENGTH = 50
PREVIEW_LENGTH = 200
MAX_PAGES_PER_CALL = 5
MAX_INVALID_ATTEMPTS = 3


def _extract_text(page) -> str:
    """Extract a PDF page's text while treating parser failures as blank text."""
    try:
        return page.extract_text() or ""
    except Exception:
        return ""


def _render_page_image(pdf_path: Path, page_num: int) -> bytes:
    """Render a one-indexed PDF page as PNG bytes."""
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[page_num - 1]
        zoom = RENDER_DPI / 72.0
        mat = pymupdf.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat)
        return pix.tobytes("png")
    finally:
        doc.close()


def _check_range(page_nums: list[int]) -> None:
    """Enforce the maximum requested pages per tool call."""
    if len(page_nums) > MAX_PAGES_PER_CALL:
        raise ModelRetry(f"Too many pages requested: {len(page_nums)}. Maximum is {MAX_PAGES_PER_CALL}.")


def _check_invalid(
    ctx: RunContext[PPRDeps],
    invalid_pages: list[int],
    total: int,
) -> None:
    """Count invalid page requests and stop repeated invalid access."""
    if not invalid_pages:
        return
    ctx.deps.invalid_attempts += len(invalid_pages)
    if ctx.deps.invalid_attempts >= MAX_INVALID_ATTEMPTS:
        raise ModelRetry(
            f"STOP. {ctx.deps.invalid_attempts} unavailable pages were requested. "
            f"The document has exactly {total} pages. "
            f"Use describe_pages in range 1..{total}, find pages through previews, and only then read them."
        )


def _build_error(invalid_pages: list[int], total: int) -> str | None:
    """Build a model-visible error for unavailable pages, when present."""
    if not invalid_pages:
        return None
    return (
        f"Pages {invalid_pages} DO NOT EXIST. "
        f"The document has {total} pages (total_pages={total}). "
        "Table-of-contents page numbers may not match PDF page numbers."
    )


def describe_pages(
    ctx: "RunContext[PPRDeps]",
    page_nums: list[int],
) -> ToolReturn:
    """Return metadata and text previews for up to five one-indexed pages."""
    _check_range(page_nums)

    pdf_path = ctx.deps.pdf_path
    page_nums = list(page_nums)

    pages_info = []
    invalid_pages = []
    total = 0

    with pdfplumber.open(pdf_path) as pdf:
        total = len(pdf.pages)

        for page_num in page_nums:
            if page_num < 1 or page_num > total:
                invalid_pages.append(page_num)
                continue

            page = pdf.pages[page_num - 1]
            text = _extract_text(page)
            has_text = len(text.strip()) >= MIN_TEXT_LENGTH
            has_table = ctx.deps.tables_map.get(page_num, False)

            pages_info.append(
                {
                    "page": page_num,
                    "has_text": has_text,
                    "has_table": has_table,
                    "text_length": len(text),
                    "preview": text[:PREVIEW_LENGTH] if text else "",
                }
            )

    _check_invalid(ctx, invalid_pages, total)

    return ToolReturn(
        return_value={
            "pages": pages_info,
            "invalid_pages": invalid_pages,
            "total_pages": total,
            "error": _build_error(invalid_pages, total),
        },
    )


def get_pages_content(
    ctx: "RunContext[PPRDeps]",
    page_nums: list[int],
) -> ToolReturn:
    """Return text or PNG content for up to five one-indexed PDF pages."""
    _check_range(page_nums)

    pdf_path = ctx.deps.pdf_path
    page_nums = list(page_nums)

    pages_meta = []
    image_contents = []
    invalid_pages = []
    total = 0

    with pdfplumber.open(pdf_path) as pdf:
        total = len(pdf.pages)

        for page_num in page_nums:
            if page_num < 1 or page_num > total:
                invalid_pages.append(page_num)
                continue

            has_table = ctx.deps.tables_map.get(page_num, False)

            if has_table:
                image_bytes = _render_page_image(pdf_path, page_num)
                image_contents.append(BinaryContent(data=image_bytes, media_type="image/png"))
                pages_meta.append(
                    {
                        "page": page_num,
                        "source": "image",
                        "text": None,
                        "has_table": True,
                    }
                )
                continue

            page = pdf.pages[page_num - 1]
            text = _extract_text(page)
            has_text = len(text.strip()) >= MIN_TEXT_LENGTH

            pages_meta.append(
                {
                    "page": page_num,
                    "source": "text",
                    "text": text if has_text else None,
                    "has_table": False,
                }
            )

    _check_invalid(ctx, invalid_pages, total)

    return ToolReturn(
        return_value={
            "pages": pages_meta,
            "invalid_pages": invalid_pages,
            "total_pages": total,
            "error": _build_error(invalid_pages, total),
        },
        content=image_contents,
    )
