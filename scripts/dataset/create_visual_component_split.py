#!/usr/bin/env python3
"""Create a leakage-safe split from source groups and visual duplicate links."""

from __future__ import annotations

import argparse
import json
import random
import shutil
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from _common import workspace_root

DEFAULT_SEED = 20260925
DEFAULT_VALIDATION_RATIO = 0.10


@dataclass(frozen=True)
class SplitConfiguration:
    """Store configuration for a visual-component split.

    Attributes:
        workspace: Dataset workspace root.
        merged_directory: Merged YOLO dataset directory.
        links_path: High-confidence visual link report.
        output: Destination split directory.
        validation_ratio: Fraction of images targeted for validation.
        seed: Deterministic ordering seed.
        overwrite: Whether an existing output directory may be replaced.
    """

    workspace: Path
    merged_directory: Path
    links_path: Path
    output: Path
    validation_ratio: float
    seed: int
    overwrite: bool


@dataclass(frozen=True)
class SourceGroup:
    """Describe an atomic source group from the grouping manifest.

    Attributes:
        group_id: Stable source group identifier.
        images: Merged image paths belonging to the group.
    """

    group_id: str
    images: tuple[str, ...]


@dataclass(frozen=True)
class VisualComponent:
    """Describe source groups inseparable through visual duplicate links.

    Attributes:
        component_id: Stable visual component identifier.
        source_group_ids: Source groups merged into this component.
        images: Merged image paths belonging to the component.
        object_counts: Annotation counts keyed by numeric class ID.
        negative_images: Number of images with no labels.
    """

    component_id: str
    source_group_ids: tuple[str, ...]
    images: tuple[str, ...]
    object_counts: Counter[int]
    negative_images: int

    @property
    def size(self) -> int:
        """Return the number of images in the component."""
        return len(self.images)


@dataclass(frozen=True)
class ComponentAssignment:
    """Store all inputs needed to write a split result.

    Attributes:
        names: Canonical output class names.
        components: All visual components.
        visual_links: Count of links merging source components.
        train: Components assigned to training.
        validation: Components assigned to validation.
    """

    names: list[str]
    components: list[VisualComponent]
    visual_links: int
    train: list[VisualComponent]
    validation: list[VisualComponent]


class DisjointSet:
    """Maintain connected components using union-find with path compression."""

    def __init__(self, values: Iterable[str]) -> None:
        """Initialize singleton components for values.

        Args:
            values: Values initially assigned to separate components.
        """
        self.parent = {value: value for value in values}

    def find(self, value: str) -> str:
        """Return the representative component for a value.

        Args:
            value: Value previously provided at initialization.

        Returns:
            Representative component value.
        """
        parent = self.parent[value]
        if parent != value:
            self.parent[value] = self.find(parent)
        return self.parent[value]

    def union(self, left: str, right: str) -> bool:
        """Merge two components when they are currently separate.

        Args:
            left: First component value.
            right: Second component value.

        Returns:
            True if two components were merged, otherwise False.
        """
        left_root, right_root = self.find(left), self.find(right)
        if left_root == right_root:
            return False
        self.parent[right_root] = left_root
        return True


def parse_arguments(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse visual-component split options.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.

    Returns:
        Parsed command-line options.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, help="Dataset workspace path.")
    parser.add_argument("--merged-dir", type=Path, help="Merged YOLO directory relative to the workspace.")
    parser.add_argument("--links", type=Path, help="High-confidence visual links JSON path.")
    parser.add_argument("--output", type=Path, help="Split output directory relative to the merged directory.")
    parser.add_argument("--validation-ratio", type=float, default=DEFAULT_VALIDATION_RATIO)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing output directory.")
    return parser.parse_args(arguments)


def build_configuration(options: argparse.Namespace) -> SplitConfiguration:
    """Build and validate the split configuration.

    Args:
        options: Parsed command-line options.

    Returns:
        Validated split configuration.

    Raises:
        ValueError: If validation ratio is outside the open unit interval.
    """
    if not 0 < options.validation_ratio < 1:
        raise ValueError("--validation-ratio must be greater than 0 and less than 1.")
    workspace = workspace_root(options.workspace)
    merged_directory = options.merged_dir or workspace / "merged_yolo"
    if not merged_directory.is_absolute():
        merged_directory = workspace / merged_directory
    links_path = options.links or workspace / "duplicate_audit" / "high_confidence_near_duplicates.json"
    if not links_path.is_absolute():
        links_path = workspace / links_path
    output = options.output or merged_directory / "split_90_10"
    if not output.is_absolute():
        output = merged_directory / output
    return SplitConfiguration(
        workspace, merged_directory, links_path, output, options.validation_ratio, options.seed, options.overwrite
    )


def load_json(path: Path) -> Any:
    """Load UTF-8 encoded JSON.

    Args:
        path: JSON document path.

    Returns:
        Parsed JSON value.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def load_source_groups(path: Path) -> list[SourceGroup]:
    """Load atomic source groups from a grouping manifest.

    Args:
        path: Group manifest path.

    Returns:
        Source groups ordered as they appear in the manifest.
    """
    assignments = load_json(path)["assignments"]
    return [SourceGroup(item["group_id"], tuple(item["merged_images"])) for item in assignments]


def source_to_merged_image(manifest: dict[str, Any]) -> dict[str, str]:
    """Map original source image paths to their merged image paths.

    Args:
        manifest: Merged dataset manifest.

    Returns:
        Source-to-merged image path mapping.
    """
    return {item["source_image"]: item["merged_image"] for item in manifest["files"]}


def component_links(
    links: list[dict[str, Any]], source_images: dict[str, str], group_by_image: dict[str, str], groups: DisjointSet
) -> int:
    """Merge source groups connected by valid high-confidence visual links.

    Args:
        links: Near-duplicate records.
        source_images: Source-to-merged image mapping.
        group_by_image: Merged-image-to-source-group mapping.
        groups: Disjoint-set initialized with all source group identifiers.

    Returns:
        Number of component merges performed.
    """
    merged_count = 0
    for link in links:
        left_image = source_images.get(link["left"]["path"])
        right_image = source_images.get(link["right"]["path"])
        if left_image is None or right_image is None:
            continue
        if groups.union(group_by_image[left_image], group_by_image[right_image]):
            merged_count += 1
    return merged_count


def label_path(workspace: Path, image_relative: str) -> Path:
    """Return the YOLO label path for a merged image path.

    Args:
        workspace: Dataset workspace root.
        image_relative: Merged image path relative to workspace.

    Returns:
        Matching YOLO label path.
    """
    image_path = Path(image_relative)
    return workspace / image_relative.replace("images/", "labels/").replace(image_path.suffix, ".txt")


def image_statistics(workspace: Path, images: Iterable[str]) -> tuple[Counter[int], int]:
    """Calculate annotation and negative-image counts for merged images.

    Args:
        workspace: Dataset workspace root.
        images: Merged image paths relative to workspace.

    Returns:
        Class annotation counts and negative image count.
    """
    counts: Counter[int] = Counter()
    negatives = 0
    for image_relative in images:
        rows = [
            row.split() for row in label_path(workspace, image_relative).read_text(encoding="utf-8").splitlines() if row
        ]
        if not rows:
            negatives += 1
        counts.update(int(row[0]) for row in rows)
    return counts, negatives


def build_components(
    workspace: Path, source_groups: list[SourceGroup], disjoint_set: DisjointSet
) -> list[VisualComponent]:
    """Build visual components and calculate their label statistics.

    Args:
        workspace: Dataset workspace root.
        source_groups: Atomic source groups.
        disjoint_set: Source group connectivity after visual link processing.

    Returns:
        Visual components sorted by their representative source group.
    """
    grouped: dict[str, list[SourceGroup]] = defaultdict(list)
    for source_group in source_groups:
        grouped[disjoint_set.find(source_group.group_id)].append(source_group)
    components = []
    for index, grouped_sources in enumerate(sorted(grouped.values(), key=lambda items: items[0].group_id), start=1):
        images = tuple(image for group in grouped_sources for image in group.images)
        counts, negatives = image_statistics(workspace, images)
        components.append(
            VisualComponent(
                f"visual_component_{index:05d}",
                tuple(group.group_id for group in grouped_sources),
                images,
                counts,
                negatives,
            )
        )
    return components


def assignment_loss(counts: Counter[int], target: Counter[int], image_count: int, target_images: float) -> float:
    """Measure the quality of a validation split assignment.

    Args:
        counts: Validation annotation counts.
        target: Target validation annotation counts.
        image_count: Number of validation images.
        target_images: Target number of validation images.

    Returns:
        Lower-is-better class and image distribution loss.
    """
    class_loss = sum(((counts[class_id] - target[class_id]) / max(target[class_id], 1)) ** 2 for class_id in target)
    return class_loss + 2 * ((image_count - target_images) / max(target_images, 1)) ** 2


def choose_validation_components(
    components: list[VisualComponent], class_count: int, ratio: float, seed: int
) -> tuple[list[VisualComponent], list[VisualComponent]]:
    """Assign whole visual components to train and validation splits.

    Args:
        components: Inseparable visual components.
        class_count: Number of output classes.
        ratio: Validation image target ratio.
        seed: Deterministic tie-breaker seed.

    Returns:
        Train and validation component lists.
    """
    totals: Counter[int] = Counter()
    for component in components:
        totals.update(component.object_counts)
    target = Counter({class_id: totals[class_id] * ratio for class_id in range(class_count)})
    target_images = sum(component.size for component in components) * ratio
    randomizer = random.Random(seed)
    ordered = sorted(
        components,
        key=lambda component: (
            -sum(count / max(totals[class_id], 1) for class_id, count in component.object_counts.items()),
            -component.size,
            randomizer.random(),
        ),
    )
    validation: list[VisualComponent] = []
    train: list[VisualComponent] = []
    validation_counts: Counter[int] = Counter()
    validation_images = 0
    for component in ordered:
        if validation_images < target_images * 1.02 and assignment_loss(
            validation_counts + component.object_counts, target, validation_images + component.size, target_images
        ) < assignment_loss(validation_counts, target, validation_images, target_images):
            validation.append(component)
            validation_counts.update(component.object_counts)
            validation_images += component.size
        else:
            train.append(component)
    while validation_images < target_images * 0.995 and train:
        best = min(
            train,
            key=lambda component: assignment_loss(
                validation_counts + component.object_counts, target, validation_images + component.size, target_images
            ),
        )
        train.remove(best)
        validation.append(best)
        validation_counts.update(best.object_counts)
        validation_images += best.size
    return train, validation


def prepare_output(output: Path, overwrite: bool) -> None:
    """Create an empty output directory without silent replacement.

    Args:
        output: Split output directory.
        overwrite: Whether an existing output may be replaced.

    Raises:
        FileExistsError: If output exists and overwrite is disabled.
    """
    if output.exists():
        if not overwrite:
            raise FileExistsError(f"Output already exists: {output}. Use --overwrite to replace it.")
        shutil.rmtree(output)
    output.mkdir(parents=True)


def link_components(workspace: Path, output: Path, split: str, components: Iterable[VisualComponent]) -> None:
    """Create image and label symlinks for one output split.

    Args:
        workspace: Dataset workspace root.
        output: Split output directory.
        split: Output split name.
        components: Components assigned to the split.
    """
    image_directory = output / split / "images"
    label_directory = output / split / "labels"
    image_directory.mkdir(parents=True)
    label_directory.mkdir(parents=True)
    for component in components:
        for image_relative in component.images:
            image_path = workspace / image_relative
            label = label_path(workspace, image_relative)
            (image_directory / image_path.name).symlink_to(image_path.resolve())
            (label_directory / label.name).symlink_to(label.resolve())


def components_report(components: Iterable[VisualComponent]) -> list[dict[str, Any]]:
    """Serialize visual components for an audit manifest.

    Args:
        components: Visual components to serialize.

    Returns:
        JSON-compatible component records.
    """
    return [
        {
            "group_id": component.component_id,
            "size": component.size,
            "negative_images": component.negative_images,
            "class_object_counts": dict(component.object_counts),
            "merged_images": list(component.images),
            "source_group_ids": list(component.source_group_ids),
        }
        for component in components
    ]


def split_report(components: Iterable[VisualComponent], names: list[str]) -> dict[str, Any]:
    """Build aggregate statistics for one assigned split.

    Args:
        components: Components assigned to the split.
        names: Canonical class names.

    Returns:
        Split image, component and class statistics.
    """
    assigned = list(components)
    counts: Counter[int] = Counter()
    for component in assigned:
        counts.update(component.object_counts)
    return {
        "groups": len(assigned),
        "images": sum(component.size for component in assigned),
        "objects_by_class": {name: counts[index] for index, name in enumerate(names)},
    }


def write_outputs(configuration: SplitConfiguration, assignment: ComponentAssignment) -> dict[str, Any]:
    """Write linked split data, configuration and audit manifests.

    Args:
        configuration: Validated split configuration.
        assignment: Components, class names and final split assignment.

    Returns:
        Split report written to the output directory.
    """
    prepare_output(configuration.output, configuration.overwrite)
    link_components(configuration.workspace, configuration.output, "train", assignment.train)
    link_components(configuration.workspace, configuration.output, "val", assignment.validation)
    data = {
        "path": ".",
        "train": "train/images",
        "val": "val/images",
        "nc": len(assignment.names),
        "names": assignment.names,
    }
    (configuration.output / "data.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    report = {
        "seed": configuration.seed,
        "target_val_ratio": configuration.validation_ratio,
        "visual_links_merged": assignment.visual_links,
        "visual_components": len(assignment.components),
        "largest_component_images": max((component.size for component in assignment.components), default=0),
        "train": split_report(assignment.train, assignment.names),
        "val": split_report(assignment.validation, assignment.names),
        "assignments": {
            "train": [item.component_id for item in assignment.train],
            "val": [item.component_id for item in assignment.validation],
        },
    }
    (configuration.merged_directory / "visual_component_group_manifest.json").write_text(
        json.dumps(
            {"components": components_report(assignment.components), "links": assignment.visual_links},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (configuration.output / "split_manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main(arguments: Sequence[str] | None = None) -> None:
    """Create a leakage-safe visual-component dataset split.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.
    """
    configuration = build_configuration(parse_arguments(arguments))
    source_groups = load_source_groups(configuration.merged_directory / "group_manifest.json")
    merged_manifest = load_json(configuration.merged_directory / "manifest.json")
    names = yaml.safe_load((configuration.merged_directory / "data.yaml").read_text(encoding="utf-8"))["names"]
    image_by_source = source_to_merged_image(merged_manifest)
    group_by_image = {image: group.group_id for group in source_groups for image in group.images}
    disjoint_set = DisjointSet(group.group_id for group in source_groups)
    visual_links = component_links(load_json(configuration.links_path), image_by_source, group_by_image, disjoint_set)
    components = build_components(configuration.workspace, source_groups, disjoint_set)
    train, validation = choose_validation_components(
        components, len(names), configuration.validation_ratio, configuration.seed
    )
    print(
        json.dumps(
            write_outputs(configuration, ComponentAssignment(names, components, visual_links, train, validation)),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
