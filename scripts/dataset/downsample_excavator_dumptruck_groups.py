#!/usr/bin/env python3
"""Downsample exclusive excavator and dump-truck image groups safely.

The command deletes selected source images and updates affected annotations. It
requires an explicit confirmation because the operation cannot be undone.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from _common import workspace_root
from PIL import Image, ImageOps

DEFAULT_FRACTION = 0.70
DEFAULT_SEED = 20260924
IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png"})


@dataclass(frozen=True)
class DownsampleConfiguration:
    """Store settings for a destructive downsampling run.

    Attributes:
        workspace: Root directory containing the source datasets.
        fraction: Fraction of candidates deleted from every exclusive group.
        seed: Recorded reproducibility seed.
    """

    workspace: Path
    fraction: float
    seed: int


@dataclass(frozen=True)
class YoloImage:
    """Represent one YOLO image and its matching label file.

    Attributes:
        image: Source image path.
        label: YOLO label path.
    """

    image: Path
    label: Path


@dataclass(frozen=True)
class CocoImage:
    """Represent one COCO image selected from a dataset split.

    Attributes:
        split: Dataset split containing the image.
        image_id: COCO image identifier.
    """

    split: str
    image_id: int


@dataclass(frozen=True)
class YoloDataset:
    """Describe a YOLO dataset and its relevant class identifiers.

    Attributes:
        name: Dataset name recorded in the deletion manifest.
        directory: YOLO dataset root directory.
        excavator_id: Numeric excavator class identifier.
        dump_truck_id: Numeric dump-truck class identifier.
    """

    name: str
    directory: Path
    excavator_id: int
    dump_truck_id: int


def parse_arguments(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line options for destructive dataset downsampling.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.

    Returns:
        Parsed command-line namespace.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, help="Dataset workspace path.")
    parser.add_argument("--fraction", type=float, default=DEFAULT_FRACTION, help="Candidate fraction to delete.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Seed recorded in the deletion manifest.")
    parser.add_argument(
        "--apply", action="store_true", help="Confirm destructive deletion of source images and labels."
    )
    return parser.parse_args(arguments)


def build_configuration(options: argparse.Namespace) -> DownsampleConfiguration:
    """Validate CLI values and create a downsampling configuration.

    Args:
        options: Parsed command-line options.

    Returns:
        Validated downsampling configuration.

    Raises:
        ValueError: If the deletion fraction is outside the open unit interval.
    """
    if not 0 < options.fraction < 1:
        raise ValueError("--fraction must be greater than 0 and less than 1.")
    return DownsampleConfiguration(workspace_root(options.workspace), options.fraction, options.seed)


def group_for_classes(classes: set[str], excavator: str, dump_truck: str) -> str | None:
    """Classify one image into a target exclusive class group.

    Args:
        classes: Class names found in the image annotations.
        excavator: Dataset-specific excavator class name.
        dump_truck: Dataset-specific dump-truck class name.

    Returns:
        Target group identifier, or None when other classes are present.
    """
    if classes == {excavator}:
        return "only_excavator"
    if classes == {dump_truck}:
        return "only_dump_truck"
    if classes == {excavator, dump_truck}:
        return "only_excavator_and_dump_truck"
    return None


def dhash(image_path: Path) -> int:
    """Calculate a compact perceptual hash for an image.

    Args:
        image_path: Image file to hash.

    Returns:
        A 64-bit difference hash used for visual ordering.
    """
    with Image.open(image_path) as image:
        pixels = list(ImageOps.grayscale(image).resize((9, 8)).getdata())
    left_pixels = [pixels[row * 9 + column] for row in range(8) for column in range(8)]
    right_pixels = [pixels[row * 9 + column + 1] for row in range(8) for column in range(8)]
    return sum(
        1 << index for index, pair in enumerate(zip(left_pixels, right_pixels, strict=True)) if pair[0] > pair[1]
    )


def select_to_delete[Candidate](
    groups: dict[str, list[Candidate]],
    image_path_for: Callable[[Candidate], Path],
    fraction: float,
) -> dict[str, list[Candidate]]:
    """Select a fraction of candidates while retaining visual variety.

    The retained candidates are distributed over the sorted dHash spectrum,
    preventing the selection from retaining only visually similar frames.

    Args:
        groups: Candidates keyed by exclusive class group.
        image_path_for: Function returning an image path for a candidate.
        fraction: Candidate fraction to delete.

    Returns:
        Candidates selected for deletion, keyed by exclusive class group.
    """
    selected: dict[str, list[Candidate]] = {}
    for name, candidates in groups.items():
        ordered = sorted((dhash(image_path_for(candidate)), str(candidate), candidate) for candidate in candidates)
        delete_count = math.floor(len(ordered) * fraction + 0.5)
        keep_count = len(ordered) - delete_count
        if keep_count == 0:
            selected[name] = [candidate for _, _, candidate in ordered]
            continue
        keep_indices = {((index * len(ordered)) + len(ordered) // 2) // keep_count for index in range(keep_count)}
        selected[name] = [candidate for index, (_, _, candidate) in enumerate(ordered) if index not in keep_indices]
    return selected


def yolo_label_path(image_path: Path) -> Path:
    """Return the label path corresponding to a YOLO image.

    Args:
        image_path: Path located below an images directory.

    Returns:
        Expected label path with a txt suffix.
    """
    image_index = image_path.parts.index("images")
    return Path(*image_path.parts[:image_index], "labels", *image_path.parts[image_index + 1 :]).with_suffix(".txt")


def yolo_candidates(base: Path, excavator_id: int, dump_id: int) -> dict[str, list[YoloImage]]:
    """Collect YOLO images belonging to a target exclusive group.

    Args:
        base: Root directory of a YOLO dataset.
        excavator_id: Numeric excavator class identifier.
        dump_id: Numeric dump-truck class identifier.

    Returns:
        Candidate image-label pairs keyed by exclusive class group.
    """
    groups: dict[str, list[YoloImage]] = defaultdict(list)
    for image_path in base.rglob("images/*"):
        if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        label_path = yolo_label_path(image_path)
        if not label_path.exists():
            continue
        rows = [row.split() for row in label_path.read_text(encoding="utf-8").splitlines() if row.split()]
        if not rows:
            continue
        ids = {int(row[0]) for row in rows}
        names = {"excavator" if item == excavator_id else "dump" if item == dump_id else "other" for item in ids}
        group = group_for_classes(names, "excavator", "dump")
        if group is not None:
            groups[group].append(YoloImage(image_path, label_path))
    return groups


def selection_stats[Candidate](
    candidates: dict[str, list[Candidate]], selected: dict[str, list[Candidate]]
) -> dict[str, tuple[int, int]]:
    """Summarize candidate and deletion counts for every observed group.

    Args:
        candidates: All candidates keyed by group.
        selected: Selected deletion candidates keyed by group.

    Returns:
        Candidate and deleted count pairs keyed by group.
    """
    return {group: (len(items), len(selected.get(group, []))) for group, items in candidates.items()}


def delete_yolo(
    configuration: DownsampleConfiguration,
    dataset: YoloDataset,
    manifest: list[dict[str, str]],
) -> dict[str, tuple[int, int]]:
    """Downsample one YOLO dataset and append deleted files to the manifest.

    Args:
        configuration: Validated run configuration.
        dataset: YOLO dataset definition.
        manifest: Mutable deletion manifest.

    Returns:
        Candidate and deleted count pairs keyed by exclusive class group.
    """
    candidates = yolo_candidates(dataset.directory, dataset.excavator_id, dataset.dump_truck_id)
    selected = select_to_delete(candidates, lambda candidate: candidate.image, configuration.fraction)
    for group, images in selected.items():
        for candidate in images:
            manifest.append(
                {
                    "dataset": dataset.name,
                    "group": group,
                    "image": str(candidate.image.relative_to(configuration.workspace)),
                    "label": str(candidate.label.relative_to(configuration.workspace)),
                }
            )
            candidate.image.unlink()
            candidate.label.unlink()
    return selection_stats(candidates, selected)


def coco_candidates(data: dict[str, Any], excavator_name: str, dump_name: str) -> dict[str, list[int]]:
    """Collect COCO image identifiers belonging to a target exclusive group.

    Args:
        data: Parsed COCO annotation document.
        excavator_name: Dataset-specific excavator category name.
        dump_name: Dataset-specific dump-truck category name.

    Returns:
        Candidate image identifiers keyed by exclusive class group.
    """
    names = {category["id"]: category["name"] for category in data["categories"]}
    classes_by_image: dict[int, set[str]] = defaultdict(set)
    for annotation in data["annotations"]:
        classes_by_image[annotation["image_id"]].add(names[annotation["category_id"]])
    groups: dict[str, list[int]] = defaultdict(list)
    for image_id, classes in classes_by_image.items():
        group = group_for_classes(classes, excavator_name, dump_name)
        if group is not None:
            groups[group].append(image_id)
    return groups


def load_json(path: Path) -> dict[str, Any]:
    """Load a JSON object with explicit UTF-8 encoding.

    Args:
        path: JSON document path.

    Returns:
        Parsed JSON object.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: dict[str, Any]) -> None:
    """Write a formatted JSON object with explicit UTF-8 encoding.

    Args:
        path: Destination JSON document path.
        data: JSON-compatible object to serialize.
    """
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def constructionxc7c_data(workspace: Path) -> tuple[Path, dict[str, dict[str, Any]]]:
    """Load constructionxc7c COCO documents for all source splits.

    Args:
        workspace: Dataset workspace root.

    Returns:
        Dataset root and COCO documents keyed by split name.
    """
    base = workspace / "constructionxc7c" / "data"
    return base, {split: load_json(base / split / "_annotations.coco.json") for split in ("train", "valid", "test")}


def constructionxc7c_candidates(data_by_split: dict[str, dict[str, Any]]) -> dict[str, list[CocoImage]]:
    """Collect constructionxc7c deletion candidates across all splits.

    Args:
        data_by_split: COCO documents keyed by split name.

    Returns:
        COCO image references keyed by exclusive class group.
    """
    groups: dict[str, list[CocoImage]] = defaultdict(list)
    for split, data in data_by_split.items():
        for group, image_ids in coco_candidates(data, "excavator", "dump truck").items():
            groups[group].extend(CocoImage(split, image_id) for image_id in image_ids)
    return groups


def image_paths_by_reference(base: Path, data_by_split: dict[str, dict[str, Any]]) -> dict[CocoImage, Path]:
    """Map constructionxc7c image references to source image paths.

    Args:
        base: constructionxc7c data directory.
        data_by_split: COCO documents keyed by split name.

    Returns:
        Absolute image paths keyed by split and COCO image identifier.
    """
    return {
        CocoImage(split, image["id"]): base / split / image["file_name"]
        for split, data in data_by_split.items()
        for image in data["images"]
    }


def remove_coco_images(data: dict[str, Any], image_ids: set[int]) -> dict[int, dict[str, Any]]:
    """Remove image records and dependent annotations from a COCO document.

    Args:
        data: Mutable COCO annotation document.
        image_ids: Image identifiers removed from the source filesystem.

    Returns:
        Original image records keyed by identifier.
    """
    image_by_id = {image["id"]: image for image in data["images"]}
    data["images"] = [image for image in data["images"] if image["id"] not in image_ids]
    data["annotations"] = [annotation for annotation in data["annotations"] if annotation["image_id"] not in image_ids]
    return image_by_id


def delete_constructionxc7c(
    configuration: DownsampleConfiguration, manifest: list[dict[str, str]]
) -> dict[str, tuple[int, int]]:
    """Downsample constructionxc7c and update all affected COCO documents.

    Args:
        configuration: Validated run configuration.
        manifest: Mutable deletion manifest.

    Returns:
        Candidate and deleted count pairs keyed by exclusive class group.
    """
    base, data_by_split = constructionxc7c_data(configuration.workspace)
    candidates = constructionxc7c_candidates(data_by_split)
    paths_by_reference = image_paths_by_reference(base, data_by_split)
    selected = select_to_delete(candidates, lambda candidate: paths_by_reference[candidate], configuration.fraction)
    selected_by_split = record_constructionxc7c_deletions(selected, manifest)
    apply_constructionxc7c_deletions(base, data_by_split, selected_by_split)
    return selection_stats(candidates, selected)


def record_constructionxc7c_deletions(
    selected: dict[str, list[CocoImage]], manifest: list[dict[str, str]]
) -> dict[str, set[int]]:
    """Append constructionxc7c removals to the manifest by dataset split.

    Args:
        selected: COCO images selected for deletion by group.
        manifest: Mutable deletion manifest.

    Returns:
        Removed COCO image IDs grouped by split.
    """
    selected_by_split: dict[str, set[int]] = defaultdict(set)
    for group, references in selected.items():
        for reference in references:
            selected_by_split[reference.split].add(reference.image_id)
            manifest.append(
                {
                    "dataset": "constructionxc7c",
                    "group": group,
                    "image_id": str(reference.image_id),
                    "split": reference.split,
                }
            )
    return selected_by_split


def apply_constructionxc7c_deletions(
    base: Path, data_by_split: dict[str, dict[str, Any]], selected_by_split: dict[str, set[int]]
) -> None:
    """Delete constructionxc7c files and update their COCO documents.

    Args:
        base: constructionxc7c data directory.
        data_by_split: COCO documents keyed by split.
        selected_by_split: Removed COCO image IDs keyed by split.
    """
    for split, data in data_by_split.items():
        image_ids = selected_by_split[split]
        image_by_id = remove_coco_images(data, image_ids)
        for image_id in image_ids:
            (base / split / image_by_id[image_id]["file_name"]).unlink()
        write_json(base / split / "_annotations.coco.json", data)


def mocs_paths(workspace: Path) -> tuple[Path, Path, Path, Path]:
    """Resolve MOCS source, annotation and export paths.

    Args:
        workspace: Dataset workspace root.

    Returns:
        MOCS root, annotation document, image directory and YOLO export path.
    """
    mocs = workspace / "MOCS"
    return mocs, mocs / "instances_val.json", mocs / "instances_val" / "instances_val", mocs / "yolo_bbox_val"


def annotation_points(annotation: dict[str, Any]) -> list[tuple[float, float]]:
    """Extract all polygon points from one COCO segmentation annotation.

    Args:
        annotation: COCO annotation containing polygon segmentations.

    Returns:
        Polygon points in image coordinates.
    """
    return [
        (x_value, y_value)
        for polygon in annotation["segmentation"]
        for x_value, y_value in zip(polygon[::2], polygon[1::2], strict=True)
    ]


def yolo_row(annotation: dict[str, Any], image: dict[str, Any], category_ids: dict[int, int]) -> str:
    """Convert one polygon COCO annotation to a normalized YOLO box row.

    Args:
        annotation: COCO annotation to convert.
        image: COCO image record containing dimensions.
        category_ids: Mapping from COCO category IDs to YOLO class IDs.

    Returns:
        One YOLO bounding-box label row.
    """
    points = annotation_points(annotation)
    x_values, y_values = zip(*points, strict=True)
    left, right = min(x_values), max(x_values)
    top, bottom = min(y_values), max(y_values)
    width, height = image["width"], image["height"]
    return (
        f"{category_ids[annotation['category_id']]} {(left + right) / 2 / width:.8f} "
        f"{(top + bottom) / 2 / height:.8f} {(right - left) / width:.8f} {(bottom - top) / height:.8f}"
    )


def rebuild_mocs_labels(data: dict[str, Any], output: Path) -> Counter[str]:
    """Rebuild the MOCS YOLO labels from the edited COCO document.

    Args:
        data: Edited MOCS COCO annotation document.
        output: Existing MOCS YOLO export directory.

    Returns:
        Counts required to refresh the conversion manifest.
    """
    labels = output / "labels"
    for label_path in labels.glob("*.txt"):
        label_path.unlink()
    categories = sorted(data["categories"], key=lambda category: category["id"])
    category_ids = {category["id"]: index for index, category in enumerate(categories)}
    annotations_by_image: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for annotation in data["annotations"]:
        annotations_by_image[annotation["image_id"]].append(annotation)
    negatives = 0
    for image in data["images"]:
        annotations = annotations_by_image[image["id"]]
        rows = [yolo_row(annotation, image, category_ids) for annotation in annotations]
        if not rows:
            negatives += 1
        (labels / f"{Path(image['file_name']).stem}.txt").write_text(
            "\n".join(rows) + ("\n" if rows else ""), encoding="utf-8"
        )
    return Counter(images=len(data["images"]), annotations=len(data["annotations"]), negatives=negatives)


def refresh_mocs_conversion_manifest(output: Path, counts: Counter[str]) -> None:
    """Refresh aggregate counts in the existing MOCS conversion manifest.

    Args:
        output: MOCS YOLO export directory.
        counts: Rebuilt image, annotation and negative-image counts.
    """
    manifest_path = output / "conversion_manifest.json"
    conversion_manifest = load_json(manifest_path)
    conversion_manifest.update(
        {
            "images": counts["images"],
            "labels_written": counts["images"],
            "annotations_converted": counts["annotations"],
            "negative_empty_label_files": counts["negatives"],
        }
    )
    write_json(manifest_path, conversion_manifest)


def delete_mocs_and_rebuild_yolo(
    configuration: DownsampleConfiguration, manifest: list[dict[str, str]]
) -> dict[str, tuple[int, int]]:
    """Downsample MOCS, update COCO data and rebuild its YOLO labels.

    Args:
        configuration: Validated run configuration.
        manifest: Mutable deletion manifest.

    Returns:
        Candidate and deleted count pairs keyed by exclusive class group.
    """
    _, annotation_path, source_directory, output = mocs_paths(configuration.workspace)
    data = load_json(annotation_path)
    candidates = coco_candidates(data, "Excavator", "Truck")
    image_by_id = {image["id"]: image for image in data["images"]}
    selected = select_to_delete(
        candidates,
        lambda image_id: source_directory / image_by_id[image_id]["file_name"],
        configuration.fraction,
    )
    image_ids = {image_id for group in selected.values() for image_id in group}
    for group, selected_ids in selected.items():
        for image_id in selected_ids:
            image_path = source_directory / image_by_id[image_id]["file_name"]
            manifest.append(
                {
                    "dataset": "MOCS",
                    "group": group,
                    "image": str(image_path.relative_to(configuration.workspace)),
                }
            )
            image_path.unlink()
    remove_coco_images(data, image_ids)
    write_json(annotation_path, data)
    refresh_mocs_conversion_manifest(output, rebuild_mocs_labels(data, output))
    return selection_stats(candidates, selected)


def run_downsampling(
    configuration: DownsampleConfiguration,
) -> tuple[dict[str, dict[str, tuple[int, int]]], list[dict[str, str]]]:
    """Apply downsampling to every supported source dataset.

    Args:
        configuration: Validated run configuration.

    Returns:
        Per-dataset statistics and the complete deletion manifest.
    """
    manifest: list[dict[str, str]] = []
    yolo_datasets = (
        YoloDataset("construction-equipment", configuration.workspace / "construction-equipment", 1, 0),
        YoloDataset(
            "Construction Vehicle Detection 8",
            configuration.workspace / "Construction Vehicle Detection 8.v3i.yolo26",
            3,
            2,
        ),
    )
    stats = {
        **{dataset.name: delete_yolo(configuration, dataset, manifest) for dataset in yolo_datasets},
        "constructionxc7c": delete_constructionxc7c(configuration, manifest),
        "MOCS": delete_mocs_and_rebuild_yolo(configuration, manifest),
    }
    return stats, manifest


def main(arguments: Sequence[str] | None = None) -> None:
    """Run destructive downsampling after explicit user confirmation.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.

    Raises:
        SystemExit: If destructive execution was not confirmed with --apply.
        ValueError: If the requested deletion fraction is invalid.
    """
    options = parse_arguments(arguments)
    if not options.apply:
        raise SystemExit("Refusing destructive operation without --apply.")
    configuration = build_configuration(options)
    stats, deleted_images = run_downsampling(configuration)
    report = {
        "seed": configuration.seed,
        "fraction": configuration.fraction,
        "rounding": "floor(n * fraction + 0.5)",
        "stats": stats,
        "deleted_images": deleted_images,
    }
    write_json(configuration.workspace / "downsample_excavator_dumptruck_manifest.json", report)
    print(json.dumps({"stats": stats, "deleted_total": len(deleted_images)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
