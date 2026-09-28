"""CLI wrapper for sqrt-inverse class-balanced YOLO detector training."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from train_yolo import build_parser, run_training

from control_point.detector.class_balancing import (
    ClassWeightedTrainerOptions,
    build_class_weighted_trainer,
    count_train_objects,
    load_dataset_names_and_train_labels,
)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse generic training arguments plus sqrt-inverse balancing controls."""
    parser = build_parser()
    group = parser.add_argument_group("sqrt-inverse class balancing")
    group.add_argument(
        "--max-class-weight",
        type=float,
        default=8.0,
        help="Upper bound for sqrt-inverse BCE positive-class weights (default: 8.0)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Recount train labels, configure weights and launch the weighted trainer."""
    args = parse_args(argv)
    names, _ = load_dataset_names_and_train_labels(args.data)
    options = ClassWeightedTrainerOptions(
        class_counts=count_train_objects(args.data),
        max_class_weight=args.max_class_weight,
    )
    weights = options.ordered_weights(names)
    print("Train object counts:", dict(options.class_counts))
    print("Sqrt-inverse class weights:", dict(zip(names, weights.tolist(), strict=True)))
    run_training(args, trainer_cls=build_class_weighted_trainer(options, names))


if __name__ == "__main__":
    main()
