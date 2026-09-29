"""Checkpoint compatibility tests for the runtime table-page classifier."""

from __future__ import annotations

import io
from pathlib import Path

import torch
from PIL import Image
from torch import nn
from torchvision import models

from control_point.ppr.extractor import tables_detector
from control_point.ppr.extractor.tables_detector import TableClassifier


def test_runtime_classifier_loads_training_checkpoint_contract(tmp_path: Path) -> None:
    """Load the model_state/classes/image_size schema emitted by the training script."""
    model = models.resnet18(weights=None)
    model.fc = nn.Linear(model.fc.in_features, 2)
    checkpoint_path = tmp_path / "table_classifier.pt"
    torch.save(
        {
            "model_state": model.state_dict(),
            "classes": ["no_table", "has_table"],
            "image_size": 32,
        },
        checkpoint_path,
    )
    image = Image.new("RGB", (16, 16), "white")
    image_bytes = io.BytesIO()
    image.save(image_bytes, format="PNG")

    has_table, confidence = TableClassifier(checkpoint_path).predict(image_bytes.getvalue())

    assert isinstance(has_table, bool)
    assert 0.0 <= confidence <= 1.0


def test_get_table_classifier_reuses_process_resource(monkeypatch) -> None:
    """Repeated PDF extraction does not reload one immutable checkpoint."""
    created: list[tuple[str, str | None]] = []

    class FakeClassifier:
        """Record model construction without invoking Torch."""

        def __init__(self, path: str, *, device: str | None = None) -> None:
            created.append((path, device))

    tables_detector.get_table_classifier.cache_clear()
    monkeypatch.setattr(tables_detector, "TableClassifier", FakeClassifier)

    first = tables_detector.get_table_classifier("/model.pt", "cpu")
    assert first is tables_detector.get_table_classifier("/model.pt", "cpu")
    assert created == [("/model.pt", "cpu")]
    tables_detector.get_table_classifier.cache_clear()
