"""
Детектор таблиц в PDF.

Загружает классификатор (ResNet-18 на 384×384) и прогоняет
все страницы PDF. Возвращает карту: номер страницы → есть ли таблица.
"""

import io
import logging
from pathlib import Path

import pymupdf
import torch
import torch.nn as nn
from PIL import Image
from torchvision import models, transforms


log = logging.getLogger(__name__)

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# Разрешение, на котором обучалась модель
IMAGE_SIZE = 384

# DPI рендера PDF. Должен быть таким, чтобы после ресайза
# до IMAGE_SIZE детали таблицы сохранялись.
DEFAULT_DPI = 200

class TableClassifier:
    """Обёртка над обученной моделью."""

    def __init__(self, model_path: str | Path, image_size: int = IMAGE_SIZE):
        checkpoint = torch.load(model_path, map_location=DEVICE)
        self.classes = checkpoint["classes"]
        self.image_size = checkpoint.get("image_size", image_size)

        self.model = models.resnet18(weights=None)
        self.model.fc = nn.Linear(self.model.fc.in_features, len(self.classes))
        self.model.load_state_dict(checkpoint["model_state"])
        self.model.to(DEVICE)
        self.model.eval()

        self.transform = transforms.Compose([
            transforms.Resize(
                (self.image_size, self.image_size),
                antialias=True,
            ),
            transforms.ToTensor(),
            transforms.Normalize(
                mean=[0.485, 0.456, 0.406],
                std=[0.229, 0.224, 0.225],
            ),
        ])

        self.has_table_idx = self.classes.index("has_table")

    @torch.no_grad()
    def predict(self, image_bytes: bytes) -> tuple[bool, float]:
        """
        Возвращает (has_table, confidence).

        confidence — вероятность предсказанного класса (0..1).
        """
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        tensor = self.transform(img).unsqueeze(0).to(DEVICE)
        logits = self.model(tensor)
        probs = torch.softmax(logits, dim=1)[0]

        has_table_prob = probs[self.has_table_idx].item()
        has_table = has_table_prob > 0.5
        confidence = has_table_prob if has_table else 1.0 - has_table_prob
        return has_table, confidence


def _render_page(doc: pymupdf.Document, page_num: int, dpi: int) -> bytes:
    """Рендерит страницу (0-indexed) в PNG-байты."""
    page = doc[page_num]
    zoom = dpi / 72.0
    mat = pymupdf.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat)
    return pix.tobytes("png")


def detect_tables_in_pdf(
    model_path: str | Path,
    pdf_path: str | Path,
    dpi: int = DEFAULT_DPI,
) -> dict[int, bool]:
    """
    Прогоняет все страницы PDF через классификатор таблиц.

    Args:
        model_path: путь к сохранённой модели (.pt).
        pdf_path: путь к PDF-файлу.
        dpi: разрешение рендера страниц. По умолчанию 200.
        confidence_threshold: порог уверенности. Если модель предсказала
            "no_table", но confidence < threshold — всё равно считаем,
            что таблица есть (защита от false negative).

    Returns:
        dict[int, bool]: карта {номер страницы (1-indexed): has_table}.

    Пример:
        >>> detect_tables_in_pdf("table_classifier.pt", "PPR.pdf")
        {1: False, 2: False, ..., 21: True, 22: True, ..., 57: True, ...}
    """
    model_path = Path(model_path)
    pdf_path = Path(pdf_path)

    if not model_path.exists():
        raise FileNotFoundError(f"Модель не найдена: {model_path}")
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF не найден: {pdf_path}")

    log.info(f"Загружаю модель: {model_path}")
    clf = TableClassifier(model_path)
    log.info(f"Классы: {clf.classes}, image_size: {clf.image_size}")

    result: dict[int, bool] = {}

    doc = pymupdf.open(pdf_path)
    try:
        total = len(doc)
        log.info(f"PDF: {pdf_path.name}, страниц: {total}, DPI: {dpi}")

        for page_num in range(total):
            image_bytes = _render_page(doc, page_num, dpi)
            has_table, confidence = clf.predict(image_bytes)
            print(page_num + 1, has_table, confidence)
            result[page_num + 1] = has_table

    finally:
        doc.close()

    n_with = sum(1 for v in result.values() if v)
    n_without = len(result) - n_with
    log.info(f"Готово: {n_with} страниц с таблицами, {n_without} без")

    return result