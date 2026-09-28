"""
Инструменты для агента-парсера ППР.

Агент извлекает из PDF структуру PPR: Job → Task → Allocation.
Инструменты дают контролируемый доступ к страницам:
сначала разведка (describe_pages), потом чтение (get_pages_content).

Формат страницы (текст/картинка) определяется заранее через
PPRDeps.tables_map — инструменты сами его не детектируют.
"""

from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
import pymupdf

from pydantic_ai import RunContext, ModelRetry
from pydantic_ai.messages import BinaryContent, ToolReturn


RENDER_DPI = 150
MIN_TEXT_LENGTH = 50
PREVIEW_LENGTH = 200
MAX_PAGES_PER_CALL = 5
MAX_INVALID_ATTEMPTS = 3


@dataclass
class PPRDeps:
    """
    Зависимости агента.

    Attributes:
        pdf_path: путь к PDF.
        tables_map: карта {номер_страницы: есть_ли_таблица}.
            True  -> страница отдаётся как картинка.
            False -> страница отдаётся как текст.
            Заполняется заранее, до запуска агента.
        invalid_attempts: счётчик невалидных страниц.
        call_history: ключи уже сделанных вызовов.
    """

    pdf_path: Path
    tables_map: dict[int, bool] = field(default_factory=dict)
    invalid_attempts: int = 0
    call_history: set[str] = field(default_factory=set)


def _extract_text(page) -> str:
    """Безопасно извлекает текст страницы pdfplumber."""
    try:
        return page.extract_text() or ""
    except Exception:
        return ""


def _render_page_image(pdf_path: Path, page_num: int) -> bytes:
    """Рендерит страницу PDF в PNG. page_num — 1-indexed."""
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
    """Проверяет лимит страниц за вызов. Иначе — ModelRetry."""
    if len(page_nums) > MAX_PAGES_PER_CALL:
        raise ModelRetry(f"Слишком много страниц за один вызов: {len(page_nums)}. Максимум {MAX_PAGES_PER_CALL}.")


def _check_invalid(
    ctx: RunContext[PPRDeps],
    invalid_pages: list[int],
    total: int,
) -> None:
    """Учитывает невалидные страницы; при переполнении — ModelRetry."""
    if not invalid_pages:
        return
    ctx.deps.invalid_attempts += len(invalid_pages)
    if ctx.deps.invalid_attempts >= MAX_INVALID_ATTEMPTS:
        raise ModelRetry(
            f"STOP. Запрошено {ctx.deps.invalid_attempts} несуществующих "
            f"страниц. В документе РОВНО {total} страниц. "
            f"Используй describe_pages по диапазону 1..{total}, "
            f"найди нужные страницы по preview, и только потом читай."
        )


def _build_error(invalid_pages: list[int], total: int) -> str | None:
    """Текст ошибки для невалидных страниц. None, если их нет."""
    if not invalid_pages:
        return None
    return (
        f"Страницы {invalid_pages} НЕ СУЩЕСТВУЮТ. "
        f"В документе {total} страниц (total_pages={total}). "
        f"Номера в оглавлении могут не совпадать с реальными."
    )


def describe_pages(
    ctx: "RunContext[PPRDeps]",
    page_nums: list[int],
) -> ToolReturn:
    """
    Разведка страниц: preview и флаги, без чтения содержимого.

    Используется для поиска нужных страниц по названию раздела
    в preview. Картинок не возвращает.

    Args:
        page_nums: номера страниц (1-indexed), максимум 5.

    Returns:
        ToolReturn. return_value:
            pages (list[dict]): по одной записи на валидную страницу.
                page (int): номер страницы.
                has_text (bool): есть ли текстовый слой.
                has_table (bool): помечена ли страница как табличная.
                text_length (int): длина текста в символах.
                preview (str): первые 200 символов текста.
                    Для табличных страниц — пустой.
            invalid_pages (list[int]): номера вне диапазона.
            total_pages (int): реальное число страниц PDF.
            error (str | None): пояснение, если были невалидные.

    Notes:
        preview пустой при has_table=true — это нормально,
        текст таблицы не извлекается как обычный текст.
        Что внутри таблицы — узнаешь через get_pages_content.
    """
    #print("CALL: describe_pages", page_nums)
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
    """
    Чтение страниц: текст или картинка (для табличных).

    Формат выбирается автоматически по tables_map:
        has_table=true -> картинка (text=null).
        has_table=false -> текст в поле text.

    Args:
        page_nums: номера страниц (1-indexed), максимум 5.

    Returns:
        ToolReturn. return_value:
            pages (list[dict]): по одной записи на валидную страницу.
                page (int): номер страницы.
                source (str): "text" или "image".
                text (str | None): текст, только если source="text".
                has_table (bool): совпадает с tables_map.
            invalid_pages (list[int]): номера вне диапазона.
            total_pages (int): реальное число страниц PDF.
            error (str | None): пояснение, если были невалидные.
        Дополнительно: content — список BinaryContent (PNG).
            Количество картинок = число страниц с source="image".

    Notes:
        Для source="image" читай картинку из content.
        В поле text там null — искать текст бесполезно.
    """
    #print("CALL: pages_content", page_nums)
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
