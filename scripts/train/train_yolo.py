"""Generic YOLO detector training runner for the Control Point project.

The CLI deliberately uses the standard Ultralytics trainer. Specialized training
strategies are implemented by separate wrappers, which call run_training
programmatically with an Ultralytics-compatible trainer class.
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Sequence
from pathlib import Path

from dotenv import find_dotenv, load_dotenv
from ultralytics import YOLO
from ultralytics.models.yolo.detect import DetectionTrainer

load_dotenv(find_dotenv())

DATASET_DIR = os.getenv("CONTROL_POINT_DATASET_DIR", "").strip()
DEFAULT_DATA_YAML = str(Path(DATASET_DIR) / "data.yaml") if DATASET_DIR else None
RUNS_DIR = os.getenv("CONTROL_POINT_RUNS_DIR", "data/output/yolo_runs")


def build_parser() -> argparse.ArgumentParser:
    """Create the shared parser used by the base runner and training wrappers."""
    parser = argparse.ArgumentParser(description="Train a YOLO construction-equipment detector")

    parser.add_argument(
        "--model",
        type=str,
        default="yolo26m.pt",
        help="Pre-trained model checkpoint (for example yolo26m.pt or yolo26l.pt)",
    )
    parser.add_argument(
        "--data",
        type=str,
        default=DEFAULT_DATA_YAML,
        required=DEFAULT_DATA_YAML is None,
        help="Path to data.yaml (defaults to CONTROL_POINT_DATASET_DIR/data.yaml when configured)",
    )

    parser.add_argument("--epochs", type=int, default=200, help="Number of training epochs")
    parser.add_argument(
        "--batch",
        type=int,
        default=6,
        help=(
            "Total batch size across all GPUs; it must be divisible by the GPU count. "
            "batch=-1 (auto) is not supported in multi-GPU mode."
        ),
    )
    parser.add_argument(
        "--optimizer",
        type=str,
        default="auto",
        help="Optimizer: auto, MuSGD, AdamW, SGD, etc.",
    )
    parser.add_argument(
        "--imgsz",
        type=int,
        default=1280,
        help="Training image size; 1280 is the baseline for HD/4K construction-camera frames.",
    )
    parser.add_argument(
        "--device",
        type=str,
        default="0",
        help="GPU device(s), for example 0 or 0,1,2,3,4,5. Do not use CUDA_VISIBLE_DEVICES with DDP.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="DataLoader workers per GPU process",
    )
    parser.add_argument("--patience", type=int, default=50, help="Early stopping after N epochs without improvement")
    parser.add_argument(
        "--amp",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Use automatic mixed precision (default: enabled)",
    )
    parser.add_argument(
        "--cos-lr",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Use cosine learning-rate schedule (default: enabled)",
    )
    parser.add_argument(
        "--degrees",
        type=float,
        default=0.0,
        help="Rotation ±degrees; default 0 preserves the physical horizon of construction cameras.",
    )
    parser.add_argument(
        "--perspective",
        type=float,
        default=0.001,
        help="Perspective distortion for small camera-angle variation.",
    )
    parser.add_argument(
        "--shear",
        type=float,
        default=0.0,
        help="Shear ±degrees; default 0 avoids implausible vehicle geometry.",
    )
    parser.add_argument("--scale", type=float, default=0.5, help="Random scale gain range (default: 0.5)")
    parser.add_argument("--mosaic", type=float, default=1.0, help="Mosaic augmentation probability (default: 1.0)")
    parser.add_argument("--mixup", type=float, default=0.0, help="Mixup augmentation probability (default: 0.0)")
    parser.add_argument(
        "--close-mosaic",
        type=int,
        default=10,
        help="Disable mosaic during the final N epochs; set 0 for a short smoke run.",
    )
    parser.add_argument(
        "--project",
        type=str,
        default=RUNS_DIR,
        help="Directory for training outputs (default from CONTROL_POINT_RUNS_DIR)",
    )
    parser.add_argument("--name", type=str, default="construction_equipment_detector", help="Experiment name")
    parser.add_argument("--resume", action="store_true", help="Resume from project/name/weights/last.pt")
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse standard, trainer-neutral training arguments."""
    return build_parser().parse_args(argv)


def run_training(args: argparse.Namespace, trainer_cls: type[DetectionTrainer] | None = None) -> None:
    """Load a model and run training with an optional programmatic trainer.

    trainer_cls is intentionally absent from the base CLI. Domain-specific
    wrappers may pass an Ultralytics DetectionTrainer subclass.
    """
    project_dir = Path(args.project)
    project_dir.mkdir(parents=True, exist_ok=True)

    if args.resume:
        last_checkpoint = project_dir / args.name / "weights" / "last.pt"
        if not last_checkpoint.exists():
            raise FileNotFoundError(f"Resume checkpoint not found: {last_checkpoint}")
        print(f"Resuming training from {last_checkpoint}")
        model = YOLO(str(last_checkpoint))
    else:
        print(f"Loading model: {args.model}")
        model = YOLO(args.model)

    print(f"Dataset: {args.data}")
    print(f"Epochs: {args.epochs}, batch: {args.batch}, imgsz: {args.imgsz}, device: {args.device}")
    print(f"Optimizer: {args.optimizer}, patience: {args.patience}, amp: {args.amp}")
    print(f"Augmentations: degrees={args.degrees}, perspective={args.perspective}, shear={args.shear}")
    print(f"Trainer: {trainer_cls.__name__ if trainer_cls else 'Ultralytics default'}")
    print(f"Results: {args.project}/{args.name}")

    train_kwargs = {
        "data": args.data,
        "epochs": args.epochs,
        "batch": args.batch,
        "imgsz": args.imgsz,
        "device": args.device,
        "workers": args.workers,
        "patience": args.patience,
        "optimizer": args.optimizer,
        "amp": args.amp,
        "cos_lr": args.cos_lr,
        "degrees": args.degrees,
        "perspective": args.perspective,
        "shear": args.shear,
        "scale": args.scale,
        "mosaic": args.mosaic,
        "mixup": args.mixup,
        "close_mosaic": args.close_mosaic,
        "project": args.project,
        "name": args.name,
        "save": True,
        "save_period": 10,
        "plots": True,
        "verbose": True,
        "exist_ok": True,
        "resume": args.resume,
    }
    if trainer_cls is not None:
        train_kwargs["trainer"] = trainer_cls
    model.train(**train_kwargs)

    print("Training complete!")
    print(f"Best model: {args.project}/{args.name}/weights/best.pt")
    print(f"Last model: {args.project}/{args.name}/weights/last.pt")


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entry point for standard, unweighted Ultralytics training."""
    run_training(parse_args(argv))


if __name__ == "__main__":
    main()
