#!/usr/bin/env python3
"""Resolve exact-image duplicate groups with differing annotations by approved rules."""

from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml
from _common import workspace_root

IDENTICAL_ANNOTATIONS_STATUS = "identical_annotations"
SAME_CLASSES_BBOX_DIFFERENCE_STATUS = "same_classes_bbox_difference"
MERGED_DIRECTORY_NAME = "merged_yolo"
DUPLICATE_AUDIT_DIRECTORY_NAME = "duplicate_audit"

NORMALIZED_TO_CANONICAL = {
    "Экскаватор": "excavator",
    "Самосвал": "dump_truck",
    "Бульдозер": "bulldozer",
    "Автокран / колёсный кран": "mobile_crane",
    "Дорожный каток": "roller",
    "Автогрейдер": "grader",
    "Автобетоносмеситель": "mixer_truck",
    "Вилочный погрузчик": "forklift",
    "Погрузчик": "loader",
    "Экскаватор-погрузчик": "backhoe_loader",
    "Компактный погрузчик": "compact_loader",
    "Грузовой автомобиль / прицеп": "cargo_truck_trailer",
    "Стационарный / башенный кран": "static_crane",
    "Кран-манипулятор": "crane_manipulator",
    "Буровая / свайная установка": "drilling_pile_rig",
    "Бетононасос": "concrete_pump_truck",
}


@dataclass(frozen=True)
class RemovedDuplicate:
    """Describe a removed duplicate image and its retained canonical source.

    Attributes:
        kept_source: Source image retained for the resolved group.
        removed_source: Source image removed from the merged dataset.
        status: Duplicate-comparison status resolved by the script.
    """

    kept_source: str
    removed_source: str
    status: str


@dataclass(frozen=True)
class ResolutionContext:
    """Store filesystem paths and canonical class IDs for conflict resolution.

    Attributes:
        workspace: Root directory containing data artifacts.
        merged_directory: Directory containing the merged YOLO dataset.
        class_ids: Canonical numeric IDs keyed by class name.
    """

    workspace: Path
    merged_directory: Path
    class_ids: dict[str, int]


@dataclass(frozen=True)
class DuplicateRemovalRequest:
    """Describe duplicate artifacts to remove after resolving one group.

    Attributes:
        duplicates: Duplicate comparison records to remove.
        canonical_path: Retained canonical source image path.
        status: Status of the resolved duplicate group.
    """

    duplicates: list[dict]
    canonical_path: str
    status: str


def parse_arguments(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line options for duplicate annotation resolution.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.

    Returns:
        Parsed command-line namespace.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, help="Dataset workspace path.")
    parser.add_argument("--merged-dir", type=Path, help="Merged dataset directory.")
    parser.add_argument("--comparison", type=Path, help="Duplicate annotation comparison report.")
    return parser.parse_args(arguments)


def area(annotation: dict) -> float:
    """Calculate the normalized area of one annotation box.

    Args:
        annotation: Annotation containing a normalized xywh bounding box.

    Returns:
        Bounding-box area in normalized image coordinates.
    """
    return annotation["xywh_norm"][2] * annotation["xywh_norm"][3]


def corners(annotation: dict) -> tuple[float, float, float, float]:
    """Convert a normalized xywh box to corner coordinates.

    Args:
        annotation: Annotation containing a normalized xywh bounding box.

    Returns:
        Left, top, right and bottom coordinates.
    """
    x, y, width, height = annotation["xywh_norm"]
    return x, y, x + width, y + height


def iou(left: dict, right: dict) -> float:
    """Calculate intersection over union for two normalized bounding boxes.

    Args:
        left: First annotation containing a normalized xywh bounding box.
        right: Second annotation containing a normalized xywh bounding box.

    Returns:
        Intersection over union in the range from zero to one.
    """
    left_x1, left_y1, left_x2, left_y2 = corners(left)
    right_x1, right_y1, right_x2, right_y2 = corners(right)
    intersection = max(0, min(left_x2, right_x2) - max(left_x1, right_x1)) * max(
        0,
        min(left_y2, right_y2) - max(left_y1, right_y1),
    )
    union = area(left) + area(right) - intersection
    return intersection / union if union else 0.0


def resolve_bbox_difference(records: list[dict]) -> list[dict]:
    """For each same-class object choose the largest matching bbox across copies."""
    resolved = []
    by_class: dict[str, list[dict]] = defaultdict(list)
    expected: Counter = Counter()
    for record in records:
        per_record = Counter(annotation["class"] for annotation in record["annotations"])
        for class_name, count in per_record.items():
            expected[class_name] = max(expected[class_name], count)
        for annotation in record["annotations"]:
            by_class[annotation["class"]].append(annotation)
    for class_name, class_annotations in by_class.items():
        clusters: list[list[dict]] = []
        for annotation in class_annotations:
            candidates = [(max(iou(annotation, member) for member in cluster), cluster) for cluster in clusters]
            if candidates and max(candidates, key=lambda item: item[0])[0] >= 0.30:
                max(candidates, key=lambda item: item[0])[1].append(annotation)
            else:
                clusters.append([annotation])
        # Annotation geometry may be so different that IoU grouping over-splits.
        # In that case preserve one source's highest-area boxes for this class.
        if len(clusters) != expected[class_name]:
            source_options = []
            for record in records:
                boxes = [annotation for annotation in record["annotations"] if annotation["class"] == class_name]
                if len(boxes) == expected[class_name]:
                    source_options.append(boxes)
            resolved.extend(max(source_options, key=lambda boxes: sum(area(box) for box in boxes)))
        else:
            resolved.extend(max(cluster, key=area) for cluster in clusters)
    return sorted(resolved, key=lambda annotation: (annotation["class"], annotation["xywh_norm"]))


def resolve_class_conflict(records: list[dict]) -> list[dict]:
    """Approved rule: select the variant with the greatest number of distinct classes."""
    selected = max(
        records,
        key=lambda record: (
            len({annotation["class"] for annotation in record["annotations"]}),
            len(record["annotations"]),
            record["path"],
        ),
    )
    return selected["annotations"]


def resolve_groups(
    context: ResolutionContext,
    comparison_groups: list[dict],
    files_by_source: dict[str, dict],
) -> tuple[list[dict], list[RemovedDuplicate]]:
    """Resolve all non-identical duplicate groups.

    Args:
        context: Filesystem paths and canonical class IDs for resolution.
        comparison_groups: Groups from the annotation comparison report.
        files_by_source: Merged manifest records keyed by source image path.

    Returns:
        Resolution records and removed duplicate records.
    """
    resolutions: list[dict] = []
    removed: list[RemovedDuplicate] = []
    for group in comparison_groups:
        if group["status"] == IDENTICAL_ANNOTATIONS_STATUS:
            continue
        records = sorted(group["records"], key=lambda record: record["path"])
        canonical, *duplicates = records
        annotations = (
            resolve_bbox_difference(records)
            if group["status"] == SAME_CLASSES_BBOX_DIFFERENCE_STATUS
            else resolve_class_conflict(records)
        )
        write_resolved_label(context, files_by_source[canonical["path"]], annotations)
        removal_request = DuplicateRemovalRequest(duplicates, canonical["path"], group["status"])
        remove_duplicate_artifacts(context, removal_request, files_by_source, removed)
        resolutions.append(
            {
                "status": group["status"],
                "canonical_source": canonical["path"],
                "variants": [record["path"] for record in records],
                "resolved_annotations": annotations,
            }
        )
    return resolutions, removed


def write_resolved_label(context: ResolutionContext, manifest_record: dict, annotations: list[dict]) -> None:
    """Write canonical YOLO annotations for a resolved duplicate group."""
    rows = []
    for annotation in annotations:
        x, y, width, height = annotation["xywh_norm"]
        rows.append(
            f"{context.class_ids[NORMALIZED_TO_CANONICAL[annotation['class']]]} "
            f"{x + width / 2:.8f} {y + height / 2:.8f} {width:.8f} {height:.8f}"
        )
    (context.workspace / manifest_record["merged_label"]).write_text(
        "\n".join(rows) + ("\n" if rows else ""), encoding="utf-8"
    )
    manifest_record["objects"] = len(rows)


def remove_duplicate_artifacts(
    context: ResolutionContext,
    request: DuplicateRemovalRequest,
    files_by_source: dict[str, dict],
    removed: list[RemovedDuplicate],
) -> None:
    """Delete redundant merged artifacts and record their removal."""
    for duplicate in request.duplicates:
        manifest_record = files_by_source[duplicate["path"]]
        (context.workspace / manifest_record["merged_image"]).unlink()
        (context.workspace / manifest_record["merged_label"]).unlink()
        removed.append(RemovedDuplicate(request.canonical_path, duplicate["path"], request.status))


def resolve_paths(options: argparse.Namespace) -> tuple[Path, Path, Path]:
    """Resolve workspace, merged dataset and comparison-report paths."""
    workspace = workspace_root(options.workspace)
    merged_directory = options.merged_dir.resolve() if options.merged_dir else workspace / MERGED_DIRECTORY_NAME
    comparison_path = (
        options.comparison.resolve()
        if options.comparison
        else workspace / DUPLICATE_AUDIT_DIRECTORY_NAME / "annotation_comparison.json"
    )
    return workspace, merged_directory, comparison_path


def refresh_manifest(workspace: Path, merged_directory: Path, manifest: dict, names: list[str]) -> int:
    """Refresh merged manifest statistics after duplicate artifact removal.

    Args:
        workspace: Workspace containing merged image and label artifacts.
        merged_directory: Directory containing the merged manifest.
        manifest: Merged manifest updated in place.
        names: Canonical class names ordered by numeric ID.

    Returns:
        Number of remaining merged images.
    """
    remaining = [item for item in manifest["files"] if (workspace / item["merged_image"]).exists()]
    counts: Counter = Counter()
    for item in remaining:
        counts.update(
            int(line.split()[0])
            for line in (workspace / item["merged_label"]).read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    manifest.update(
        {
            "images": len(remaining),
            "labels": len(remaining),
            "negatives": sum(item["objects"] == 0 for item in remaining),
            "objects_by_class": {name: counts[index] for index, name in enumerate(names)},
            "source_images": dict(Counter(item["source"] for item in remaining)),
            "files": remaining,
        }
    )
    (merged_directory / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return len(remaining)


def write_resolution_report(
    workspace: Path,
    resolutions: list[dict],
    removed: list[RemovedDuplicate],
) -> dict:
    """Write the duplicate-resolution report.

    Args:
        workspace: Workspace where the duplicate audit report is stored.
        resolutions: Per-group resolution records.
        removed: Duplicate artifacts removed from the merged dataset.

    Returns:
        Persisted resolution report.
    """
    report = {
        "resolved_groups": len(resolutions),
        "by_status": dict(Counter(item["status"] for item in resolutions)),
        "merged_pairs_removed": len(removed),
        "resolutions": resolutions,
        "removed": [asdict(item) for item in removed],
    }
    (workspace / DUPLICATE_AUDIT_DIRECTORY_NAME / "resolution_manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main(arguments: Sequence[str] | None = None) -> None:
    """Resolve annotation conflicts and write updated dataset metadata.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.
    """
    options = parse_arguments(arguments)
    workspace, merged_directory, comparison_path = resolve_paths(options)
    comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
    manifest = json.loads((merged_directory / "manifest.json").read_text(encoding="utf-8"))
    by_source = {item["source_image"]: item for item in manifest["files"]}
    names = yaml.safe_load((merged_directory / "data.yaml").read_text(encoding="utf-8"))["names"]
    class_id = {name: index for index, name in enumerate(names)}
    context = ResolutionContext(workspace, merged_directory, class_id)
    resolutions, removed = resolve_groups(context, comparison["groups"], by_source)
    remaining_images = refresh_manifest(workspace, merged_directory, manifest, names)
    report = write_resolution_report(workspace, resolutions, removed)
    shutil.rmtree(workspace / "duplicate_manual_validation", ignore_errors=True)
    print(
        json.dumps(
            {
                "resolved_groups": len(resolutions),
                "by_status": report["by_status"],
                "removed_pairs": len(removed),
                "remaining_images": remaining_images,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
