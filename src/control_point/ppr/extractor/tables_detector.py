"""Classify PDF pages as table-bearing or plain-text pages."""

import io
import logging
from functools import lru_cache
from pathlib import Path

import pymupdf
import torch
from PIL import Image
from torch import nn
from torchvision import models, transforms

from control_point.constants import get_tables_detector_device

log = logging.getLogger(__name__)

IMAGE_SIZE = 384
DEFAULT_DPI = 200


class TableClassifier:
    """Wrap the trained table-page classification model."""

    def __init__(self, model_path: str | Path, image_size: int = IMAGE_SIZE, device: str | None = None):
        self.device = torch.device(device or get_tables_detector_device())
        checkpoint = torch.load(model_path, map_location=self.device)
        self.classes = checkpoint["classes"]
        self.image_size = checkpoint.get("image_size", image_size)

        self.model = models.resnet18(weights=None)
        self.model.fc = nn.Linear(self.model.fc.in_features, len(self.classes))
        self.model.load_state_dict(checkpoint["model_state"])
        self.model.to(self.device)
        self.model.eval()

        self.transform = transforms.Compose(
            [
                transforms.Resize(
                    (self.image_size, self.image_size),
                    antialias=True,
                ),
                transforms.ToTensor(),
                transforms.Normalize(
                    mean=[0.485, 0.456, 0.406],
                    std=[0.229, 0.224, 0.225],
                ),
            ]
        )

        self.has_table_idx = self.classes.index("has_table")

    @torch.no_grad()
    def predict(self, image_bytes: bytes) -> tuple[bool, float]:
        """Return the table-presence flag and confidence of the predicted class."""
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        tensor = self.transform(img).unsqueeze(0).to(self.device)
        logits = self.model(tensor)
        probs = torch.softmax(logits, dim=1)[0]

        has_table_prob = probs[self.has_table_idx].item()
        has_table = has_table_prob > 0.5
        confidence = has_table_prob if has_table else 1.0 - has_table_prob
        return has_table, confidence


@lru_cache(maxsize=4)
def get_table_classifier(model_path: str, device: str) -> TableClassifier:
    """Return a process-reused classifier keyed by immutable runtime settings."""
    return TableClassifier(model_path, device=device)


def _render_page(doc: pymupdf.Document, page_num: int, dpi: int) -> bytes:
    """Render a zero-based PDF page as PNG bytes."""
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
    """Classify every PDF page and return one-based page numbers mapped to table flags."""
    model_path = Path(model_path)
    pdf_path = Path(pdf_path)

    if not model_path.exists():
        raise FileNotFoundError(f"Table-classifier model was not found: {model_path}")
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF document was not found: {pdf_path}")

    clf = get_table_classifier(str(model_path.resolve()), get_tables_detector_device())

    result: dict[int, bool] = {}

    doc = pymupdf.open(pdf_path)
    try:
        total = len(doc)
        for page_num in range(total):
            image_bytes = _render_page(doc, page_num, dpi)
            has_table, _ = clf.predict(image_bytes)
            result[page_num + 1] = has_table

    finally:
        doc.close()

    return result
