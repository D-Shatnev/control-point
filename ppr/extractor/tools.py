"""
Инструменты для агента-парсера ППР.

Наличие таблиц определяется заранее (через tables_map в PPRDeps):
- если tables_map[page] == True — страница отдаётся КАК ИЗОБРАЖЕНИЕ,
  чтобы VLM прочитала таблицу с картинки;
- если False — страница отдаётся как ТЕКСТ.

Ключевые особенности:
- Инструменты не определяют наличие таблиц — это делает tables_map.
- В каждом ответе есть total_pages — реальное число страниц PDF.
- Невалидные страницы возвращают error с явным текстом.
- После 3 невалидных попыток — ModelRetry.
- ModelRetry на повторные вызовы и большие диапазоны.
"""

from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
import pymupdf

from pydantic_ai import RunContext, ModelRetry
from pydantic_ai.messages import BinaryContent, ToolReturn


# ---------------------------------------------------------------------------
# Конфигурация
# ---------------------------------------------------------------------------

RENDER_DPI = 150
MIN_TEXT_LENGTH = 50
PREVIEW_LENGTH = 200
MAX_PAGES_PER_CALL = 5
MAX_INVALID_ATTEMPTS = 3


# ---------------------------------------------------------------------------
# Deps
# ---------------------------------------------------------------------------

@dataclass
class PPRDeps:
    """
    Зависимости агента.

    Attributes:
        pdf_path: путь к PDF.
        tables_map: карта {номер страницы (1-indexed): есть ли таблица}.
            Заполняется заранее через detect_tables_in_pdf.
            Если страница помечена True — инструменты отдают её
            как изображение, а не как текст.
        invalid_attempts: счётчик невалидных страниц (для ModelRetry).
        call_history: множество ключей уже сделанных вызовов
            (для защиты от повторов).
    """
    pdf_path: Path
    tables_map: dict[int, bool] = field(default_factory=dict)
    invalid_attempts: int = 0
    call_history: set[str] = field(default_factory=set)


# ---------------------------------------------------------------------------
# Внутренние помощники
# ---------------------------------------------------------------------------

def _open_pdfplumber(pdf_path):
    return pdfplumber.open(pdf_path)


def _extract_text(page) -> str:
    try:
        return page.extract_text() or ""
    except Exception:
        return ""


def _render_page_image(pdf_path, page_num: int) -> bytes:
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[page_num - 1]
        zoom = RENDER_DPI / 72.0
        mat = pymupdf.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat)
        return pix.tobytes("png")
    finally:
        doc.close()


def _check_invalid(ctx, invalid_pages: list[int], total: int) -> None:
    if not invalid_pages:
        return
    ctx.deps.invalid_attempts += len(invalid_pages)
    if ctx.deps.invalid_attempts >= MAX_INVALID_ATTEMPTS:
        raise ModelRetry(
            f"STOP. Ты запросил {ctx.deps.invalid_attempts} несуществующих "
            f"страниц. В документе РОВНО {total} страниц (total_pages={total}). "
            f"Прекрати перебор по номерам. Используй describe_pages "
            f"по диапазону 1..{total}, найди нужные страницы по названию "
            f"раздела в preview, и только потом читай их."
        )


def _check_range(page_nums: list[int]) -> None:
    """Защита от слишком больших диапазонов."""
    if len(page_nums) > MAX_PAGES_PER_CALL:
        raise ModelRetry(
            f"Слишком много страниц за один вызов: {len(page_nums)}. "
            f"Максимум {MAX_PAGES_PER_CALL}. Разбей на несколько вызовов."
        )


# ---------------------------------------------------------------------------
# Инструмент 1: describe_pages
# ---------------------------------------------------------------------------

def describe_pages(
    ctx: 'RunContext[PPRDeps]',
    page_nums: list[int],
) -> ToolReturn:
    """
    Возвращает краткое описание нескольких страниц PDF: что на каждой есть.

    Используй этот инструмент для РАЗВЕДКИ: чтобы найти страницы с нужными
    разделами по названию в preview, не читая страницы целиком.

    ВАЖНО: номера страниц в оглавлении PDF могут НЕ совпадать с реальными
    номерами страниц. Используй describe_pages по диапазону, чтобы найти
    реальную страницу по названию раздела в preview.

    Args:
        page_nums: Список номеров страниц (1-indexed). Например, [1,2,3,4,5].
            Максимум 5 страниц за один вызов.

    Returns:
        ToolReturn, внутри которого return_value — dict с полями:
            pages: list[dict] — описания страниц. Каждое содержит:
                page: int — номер страницы.
                has_text: bool — есть ли текстовый слой.
                has_table: bool — есть ли таблица (из tables_map).
                text_length: int — длина текста в символах.
                preview: str — первые 200 символов текста.
            invalid_pages: list[int] — номера страниц вне диапазона PDF.
            total_pages: int — РЕАЛЬНОЕ число страниц в PDF.
            error: str | None — пояснение, если были невалидные страницы.

    Пример:
        describe_pages([1, 2, 3]) → ToolReturn(return_value={
            "pages": [
                {"page": 1, "has_text": True, "has_table": False,
                 "text_length": 850, "preview": "ППР-2023-КР-01 ..."},
                {"page": 2, "has_text": True, "has_table": False,
                 "text_length": 1850, "preview": "СОДЕРЖАНИЕ ..."},
                {"page": 3, "has_text": True, "has_table": False,
                 "text_length": 1200, "preview": "1. ОБЛАСТЬ ПРИМЕНЕНИЯ ..."},
            ],
            "invalid_pages": [],
            "total_pages": 60,
            "error": None
        })
    """
    _check_range(page_nums)

    pdf_path = ctx.deps.pdf_path
    page_nums = list(page_nums)

    pages_info = []
    invalid_pages = []

    with _open_pdfplumber(pdf_path) as pdf:
        total = len(pdf.pages)
        for page_num in page_nums:
            if page_num < 1 or page_num > total:
                invalid_pages.append(page_num)
                continue

            page = pdf.pages[page_num - 1]
            text = _extract_text(page)
            has_text = len(text.strip()) >= MIN_TEXT_LENGTH
            has_table = ctx.deps.tables_map.get(page_num, False)

            pages_info.append({
                "page": page_num,
                "has_text": has_text,
                "has_table": has_table,
                "text_length": len(text),
                "preview": text[:PREVIEW_LENGTH] if text else "",
            })

    _check_invalid(ctx, invalid_pages, total)

    error = None
    if invalid_pages:
        error = (
            f"Страницы {invalid_pages} НЕ СУЩЕСТВУЮТ. "
            f"В документе ВСЕГО {total} страниц (total_pages={total}). "
            f"Не запрашивай страницы с номерами больше {total}."
        )

    return ToolReturn(
        return_value={
            "pages": pages_info,
            "invalid_pages": invalid_pages,
            "total_pages": total,
            "error": error,
        },
    )


# ---------------------------------------------------------------------------
# Инструмент 2: get_pages_content
# ---------------------------------------------------------------------------

def get_pages_content(
    ctx: 'RunContext[PPRDeps]',
    page_nums: list[int],
) -> ToolReturn:
    """
    Возвращает содержимое нескольких страниц PDF.

    Для каждой страницы инструмент сам выбирает формат на основе
    предварительной разметки:
    - если страница помечена как содержащая таблицу — возвращается
      ИЗОБРАЖЕНИЕ страницы (VLM прочитает таблицу с картинки);
    - иначе — возвращается ТЕКСТ страницы.

    Тебе не нужно думать о режиме — просто запрашивай страницы.

    Args:
        page_nums: Список номеров страниц (1-indexed). Например, [11, 12].
            Максимум 5 страниц за один вызов.

    Returns:
        ToolReturn. Внутри:
            return_value — dict с полями:
                pages: list[dict] — по одной записи на страницу:
                    page: int — номер страницы.
                    source: str — "text" или "image".
                    text: str | None — текст (только для source="text").
                    has_table: bool — есть ли таблица на странице.
                invalid_pages: list[int] — номера страниц вне диапазона PDF.
                total_pages: int — РЕАЛЬНОЕ число страниц в PDF.
                error: str | None — пояснение, если были невалидные страницы.
            content — список изображений для страниц со source="image".

    Пример:
        get_pages_content([11, 12, 57]) → ToolReturn(
            return_value={
                "pages": [
                    {"page": 11, "source": "text", "text": "График работ ...",
                     "has_table": False},
                    {"page": 12, "source": "text", "text": "...",
                     "has_table": False},
                    {"page": 57, "source": "image", "text": None,
                     "has_table": True},
                ],
                "invalid_pages": [],
                "total_pages": 60,
                "error": None
            },
            content=[BinaryContent(image/png)]  # только для стр. 57
        )
    """
    _check_range(page_nums)

    pdf_path = ctx.deps.pdf_path
    page_nums = list(page_nums)

    pages_meta = []
    image_contents = []
    invalid_pages = []

    with _open_pdfplumber(pdf_path) as pdf:
        total = len(pdf.pages)

        for page_num in page_nums:
            if page_num < 1 or page_num > total:
                invalid_pages.append(page_num)
                continue

            has_table = ctx.deps.tables_map.get(page_num, False)

            # --- Страница с таблицей: отдаём картинку ---
            if has_table:
                image_bytes = _render_page_image(pdf_path, page_num)
                image_contents.append(
                    BinaryContent(data=image_bytes, media_type="image/png")
                )
                pages_meta.append({
                    "page": page_num,
                    "source": "image",
                    "text": None,
                    "has_table": True,
                })
                continue

            # --- Страница без таблицы: отдаём текст ---
            page = pdf.pages[page_num - 1]
            text = _extract_text(page)
            has_text = len(text.strip()) >= MIN_TEXT_LENGTH

            pages_meta.append({
                "page": page_num,
                "source": "text",
                "text": text if has_text else None,
                "has_table": False,
            })

    _check_invalid(ctx, invalid_pages, total)

    error = None
    if invalid_pages:
        error = (
            f"Страницы {invalid_pages} НЕ СУЩЕСТВУЮТ. "
            f"В документе ВСЕГО {total} страниц (total_pages={total}). "
            f"Не запрашивай страницы с номерами больше {total}. "
            f"Номера в оглавлении могут НЕ совпадать с реальными страницами."
        )

    return ToolReturn(
        return_value={
            "pages": pages_meta,
            "invalid_pages": invalid_pages,
            "total_pages": total,
            "error": error,
        },
        content=image_contents,
    )