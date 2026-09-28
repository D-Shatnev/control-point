"""Sqrt-inverse class balancing for the Control Point YOLO detector."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import torch
import yaml
from torch import nn
from ultralytics.models.yolo.detect import DetectionTrainer
from ultralytics.nn.tasks import DetectionModel
from ultralytics.utils import RANK
from ultralytics.utils.loss import E2ELoss, v8DetectionLoss


def load_dataset_names_and_train_labels(data_path: str | Path) -> tuple[list[str], Path]:
    """Return data.yaml class names and its resolved train-label directory."""
    yaml_path = Path(data_path).expanduser().resolve()
    if not yaml_path.is_file():
        raise FileNotFoundError(f"Dataset YAML not found: {yaml_path}")
    with yaml_path.open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)

    names = config.get("names")
    if isinstance(names, dict):
        names = [names[index] for index in range(len(names))]
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ValueError("data.yaml must contain ordered class names in 'names'")

    train_value = config.get("train")
    if not isinstance(train_value, str):
        raise ValueError("data.yaml must contain a string 'train' image directory")
    train_images = (yaml_path.parent / train_value).resolve()
    if train_images.name != "train" or train_images.parent.name != "images":
        raise ValueError(f"Expected train path ending in images/train, got: {train_images}")
    labels_dir = train_images.parent.parent / "labels" / "train"
    if not labels_dir.is_dir():
        raise FileNotFoundError(f"Train labels directory not found: {labels_dir}")
    return names, labels_dir


def count_train_objects(data_path: str | Path) -> dict[str, int]:
    """Count valid YOLO bbox annotations for every class before one train run."""
    names, labels_dir = load_dataset_names_and_train_labels(data_path)
    counts: Counter[int] = Counter()
    for label_path in sorted(labels_dir.glob("*.txt")):
        for line_number, line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            fields = line.split()
            if len(fields) != 5:
                raise ValueError(f"{label_path}:{line_number}: expected YOLO bbox with 5 fields, got {len(fields)}")
            try:
                class_id = int(fields[0])
                coordinates = [float(value) for value in fields[1:]]
            except ValueError as error:
                raise ValueError(f"{label_path}:{line_number}: invalid YOLO numeric values") from error
            if class_id < 0 or class_id >= len(names):
                raise ValueError(f"{label_path}:{line_number}: class ID {class_id} is outside valid range")
            if any(value < 0.0 or value > 1.0 for value in coordinates):
                raise ValueError(f"{label_path}:{line_number}: normalized bbox coordinates must be in [0, 1]")
            counts[class_id] += 1

    missing = [names[index] for index in range(len(names)) if counts[index] == 0]
    if missing:
        raise ValueError(f"Cannot compute class weights: train split has no objects for {missing}")
    return {name: counts[index] for index, name in enumerate(names)}


@dataclass(frozen=True)
class ClassWeightedTrainerOptions:
    """Semantic train counts and cap for sqrt-inverse positive BCE weights."""

    class_counts: Mapping[str, int]
    max_class_weight: float = 8.0

    def ordered_weights(self, names: Sequence[str]) -> torch.Tensor:
        """Validate class names and return sqrt-inverse weights in YOLO ID order."""
        if self.max_class_weight < 1.0:
            raise ValueError("max_class_weight must be at least 1.0")
        expected, supplied = set(names), set(self.class_counts)
        if expected != supplied:
            raise ValueError(
                "class_counts keys must exactly match data.yaml names; "
                f"missing={sorted(expected - supplied)}, extra={sorted(supplied - expected)}"
            )
        counts = torch.tensor([self.class_counts[name] for name in names], dtype=torch.float32)
        if torch.any(counts <= 0):
            raise ValueError("class_counts must contain only positive values")
        return torch.sqrt(counts.max() / counts).clamp(max=self.max_class_weight)


class WeightedDetectionLoss(v8DetectionLoss):
    """YOLO detection loss with class-specific positive BCE weights."""

    def __init__(self, model, tal_topk=10, tal_topk2=None) -> None:
        super().__init__(model, tal_topk=tal_topk, tal_topk2=tal_topk2)
        if not hasattr(model, "class_weights"):
            raise RuntimeError("Class-weighted model is missing its class_weights tensor")
        self.bce = nn.BCEWithLogitsLoss(pos_weight=model.class_weights.to(self.device), reduction="none")


class WeightedE2ELoss(E2ELoss):
    """End-to-end loss factory for the class-weighted detection model."""

    def __init__(self, model) -> None:
        super().__init__(model, loss_fn=WeightedDetectionLoss)


class WeightedDetectionModel(DetectionModel):
    """Importable model type so standard torch.save can serialize checkpoints."""

    def init_criterion(self) -> WeightedDetectionModel:
        return WeightedE2ELoss(self)


class ClassWeightedTrainer(DetectionTrainer):
    """Base trainer that creates an importable class-weighted detection model."""

    def get_model(self, cfg=None, weights=None, verbose=True) -> WeightedDetectionModel:
        model = WeightedDetectionModel(cfg, nc=self.data["nc"], verbose=verbose and RANK == -1)
        if weights:
            model.load(weights)
        return model


def build_class_weighted_trainer(options: ClassWeightedTrainerOptions, names: Sequence[str]) -> type[DetectionTrainer]:
    """Bind validated weights to a trainer while keeping checkpoint model types importable."""
    class_weights = options.ordered_weights(names)

    class ConfiguredClassWeightedTrainer(ClassWeightedTrainer):
        """Trainer bound to the validated class weights for this training run."""

        def get_model(self, cfg=None, weights=None, verbose=True) -> WeightedDetectionModel:
            model = super().get_model(cfg=cfg, weights=weights, verbose=verbose)
            model.class_weights = class_weights
            return model

    return ConfiguredClassWeightedTrainer
