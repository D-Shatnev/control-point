#!/usr/bin/env python3
"""Collapse exact duplicates with identical annotations and prepare conflict review.

Only duplicate groups whose canonical annotations are identical are collapsed.
Groups with annotation conflicts remain unchanged and receive rendered review
assets for a human decision.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml
from _common import workspace_root
from PIL import Image, ImageDraw, ImageFont

IDENTICAL_ANNOTATIONS_STATUS = "identical_annotations"
DUPLICATE_AUDIT_DIRECTORY_NAME = "duplicate_audit"
MERGED_DIRECTORY_NAME = "merged_yolo"
REVIEW_DIRECTORY_NAME = "duplicate_manual_validation"


@dataclass(frozen=True)
class RemovedDuplicate:
    """Describe one removed merged-dataset duplicate.

    Attributes:
        kept_source: Source image retained for the exact duplicate group.
        removed_source: Source image whose merged image and label were removed.
        dataset: Dataset identifier of the removed source image.
    """

    kept_source: str
    removed_source: str
    dataset: str


def parse_arguments(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line configuration for duplicate collapsing.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.

    Returns:
        Parsed command-line namespace.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, help="Dataset workspace path.")
    parser.add_argument("--merged-dir", type=Path, help="Merged dataset directory.")
    parser.add_argument("--comparison", type=Path, help="Duplicate annotation comparison report.")
    parser.add_argument("--review-dir", type=Path, help="Directory for manual conflict-review assets.")
    parser.add_argument("--overwrite-review", action="store_true", help="Replace an existing review directory.")
    return parser.parse_args(arguments)


def draw_variant(workspace: Path, record: dict[str, Any], destination: Path) -> None:
    """Render one duplicate variant with its normalized annotations.

    Args:
        workspace: Root directory used to resolve the source image.
        record: Duplicate-comparison record with image path and annotations.
        destination: Path for the rendered JPEG image.
    """
    source_path = workspace / record["path"]
    with Image.open(source_path) as raw_image:
        image = raw_image.convert("RGB")
    width, height = image.size
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    for annotation in record["annotations"]:
        draw_annotation(draw, annotation, width, height, font)
    image.save(destination, quality=95)


def draw_annotation(
    draw: ImageDraw.ImageDraw,
    annotation: dict[str, Any],
    image_width: int,
    image_height: int,
    font: ImageFont.ImageFont,
) -> None:
    """Draw one normalized annotation on an image.

    Args:
        draw: Pillow drawing context for the rendered image.
        annotation: Annotation with a class name and normalized xywh box.
        image_width: Rendered image width in pixels.
        image_height: Rendered image height in pixels.
        font: Font used for the annotation label.
    """
    x, y, box_width, box_height = annotation["xywh_norm"]
    box = (x * image_width, y * image_height, (x + box_width) * image_width, (y + box_height) * image_height)
    draw.rectangle(box, outline="#dc2626", width=3)
    draw.text(
        (box[0] + 2, max(0, box[1] - 11)),
        annotation["class"],
        fill="#dc2626",
        font=font,
        stroke_width=1,
        stroke_fill="white",
    )


def load_json(path: Path) -> dict[str, Any]:
    """Load a JSON object from a UTF-8 file.

    Args:
        path: JSON file path.

    Returns:
        Parsed JSON object.

    Raises:
        ValueError: If the top-level JSON value is not an object.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def collapse_identical_groups(
    workspace: Path,
    comparison_groups: Iterable[dict[str, Any]],
    manifest_files: Iterable[dict[str, Any]],
) -> tuple[list[RemovedDuplicate], list[str]]:
    """Remove merged entries for duplicate groups with identical annotations.

    Args:
        workspace: Root directory used to resolve merged artifact paths.
        comparison_groups: Duplicate comparison groups from the audit report.
        manifest_files: File records from the merged dataset manifest.

    Returns:
        Removed duplicate metadata and retained canonical source paths.
    """
    files_by_source = {record["source_image"]: record for record in manifest_files}
    removed_duplicates: list[RemovedDuplicate] = []
    retained_sources = []
    for group in comparison_groups:
        if group["status"] != IDENTICAL_ANNOTATIONS_STATUS:
            continue
        records = sorted(group["records"], key=lambda record: record["path"])
        canonical_record, *duplicate_records = records
        retained_sources.append(canonical_record["path"])
        for duplicate_record in duplicate_records:
            manifest_record = files_by_source[duplicate_record["path"]]
            (workspace / manifest_record["merged_image"]).unlink()
            (workspace / manifest_record["merged_label"]).unlink()
            removed_duplicates.append(
                RemovedDuplicate(
                    kept_source=canonical_record["path"],
                    removed_source=duplicate_record["path"],
                    dataset=duplicate_record["dataset"],
                )
            )
    return removed_duplicates, retained_sources


def prepare_review_directory(review_directory: Path, overwrite: bool) -> None:
    """Create the manual-review directory.

    Args:
        review_directory: Target directory for review files.
        overwrite: Whether an existing directory may be deleted.

    Raises:
        FileExistsError: If the directory exists and overwrite is false.
    """
    if review_directory.exists():
        if not overwrite:
            raise FileExistsError(f"Review directory already exists: {review_directory}")
        shutil.rmtree(review_directory)
    review_directory.mkdir(parents=True)


def write_conflict_review(
    workspace: Path,
    review_directory: Path,
    comparison_groups: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Write rendered assets and a CSV template for conflicting duplicate groups.

    Args:
        workspace: Root directory used to resolve source images.
        review_directory: Target directory for rendered review assets.
        comparison_groups: Duplicate comparison groups from the audit report.

    Returns:
        Rows written to the manual-review CSV file.
    """
    conflicts = [group for group in comparison_groups if group["status"] != IDENTICAL_ANNOTATIONS_STATUS]
    review_rows = []
    for group_number, group in enumerate(conflicts, start=1):
        group_directory = review_directory / f"{group_number:03d}__{group['status']}"
        group_directory.mkdir()
        source_paths = []
        for variant_number, record in enumerate(group["records"], start=1):
            image_name = f"variant_{variant_number:02d}__{Path(record['path']).name}"
            draw_variant(workspace, record, group_directory / image_name)
            source_paths.append(record["path"])
        (group_directory / "group.json").write_text(
            json.dumps(group, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        review_rows.append(
            {
                "group_id": group_number,
                "status": group["status"],
                "review_directory": str(group_directory.relative_to(workspace)),
                "variant_count": len(group["records"]),
                "source_images": " | ".join(source_paths),
                "decision": "",
                "canonical_source_image": "",
                "merge_annotations": "",
                "notes": "",
            }
        )
    write_review_csv(review_directory, review_rows)
    write_review_readme(review_directory)
    return review_rows


def write_review_csv(review_directory: Path, rows: list[dict[str, Any]]) -> None:
    """Write a review CSV with a stable header even when there are no conflicts.

    Args:
        review_directory: Target directory for the CSV file.
        rows: Review rows collected from conflict groups.
    """
    field_names = (
        "group_id",
        "status",
        "review_directory",
        "variant_count",
        "source_images",
        "decision",
        "canonical_source_image",
        "merge_annotations",
        "notes",
    )
    with (review_directory / "review.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=field_names)
        writer.writeheader()
        writer.writerows(rows)


def write_review_readme(review_directory: Path) -> None:
    """Write instructions for manual annotation-conflict review.

    Args:
        review_directory: Target directory for the review README file.
    """
    content = "\n".join(
        (
            "# Manual review of duplicate annotation conflicts",
            "",
            "Each folder contains one SHA-256 group with differing annotations.",
            "Variant JPEG files render their corresponding annotations in red.",
            "Complete review.csv with a canonical source image, merge decision and notes.",
        )
    )
    (review_directory / "README.md").write_text(f"{content}\n", encoding="utf-8")


def refresh_merged_manifest(workspace: Path, merged_directory: Path, manifest: dict[str, Any]) -> None:
    """Recalculate merged dataset statistics after duplicate removal.

    Args:
        workspace: Root directory used to resolve linked images and labels.
        merged_directory: Directory containing the merged dataset manifest.
        manifest: Existing manifest updated in place.
    """
    remaining = [record for record in manifest["files"] if (workspace / record["merged_image"]).exists()]
    data_config = yaml.safe_load((merged_directory / "data.yaml").read_text(encoding="utf-8"))
    class_names = data_config["names"]
    object_counts: Counter[int] = Counter()
    for record in remaining:
        label_path = workspace / record["merged_label"]
        object_counts.update(
            int(row.split()[0]) for row in label_path.read_text(encoding="utf-8").splitlines() if row.strip()
        )
    manifest.update(
        {
            "images": len(remaining),
            "labels": len(remaining),
            "negatives": sum(record["objects"] == 0 for record in remaining),
            "objects_by_class": {name: object_counts[index] for index, name in enumerate(class_names)},
            "source_images": dict(Counter(record["source"] for record in remaining)),
            "files": remaining,
        }
    )
    (merged_directory / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def write_collapse_report(
    report_path: Path,
    comparison_groups: Iterable[dict[str, Any]],
    removed_duplicates: list[RemovedDuplicate],
    retained_sources: list[str],
    review_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Write the duplicate-collapse summary report.

    Args:
        report_path: Path for the generated JSON report.
        comparison_groups: All duplicate comparison groups.
        removed_duplicates: Merged entries removed safely.
        retained_sources: Canonical source images retained from exact groups.
        review_rows: Rows generated for manual conflict review.

    Returns:
        Summary written to the report.
    """
    groups = list(comparison_groups)
    conflicts = [group for group in groups if group["status"] != IDENTICAL_ANNOTATIONS_STATUS]
    result = {
        "exact_groups_collapsed": len(groups) - len(conflicts),
        "merged_pairs_removed": len(removed_duplicates),
        "canonical_images_retained": len(retained_sources),
        "manual_validation_groups": len(review_rows),
        "manual_groups_by_status": dict(Counter(group["status"] for group in conflicts)),
        "removed_duplicates": [asdict(duplicate) for duplicate in removed_duplicates],
    }
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main(arguments: Sequence[str] | None = None) -> None:
    """Collapse safe duplicates, generate review assets and print a summary.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.
    """
    options = parse_arguments(arguments)
    workspace = workspace_root(options.workspace)
    merged_directory = options.merged_dir.resolve() if options.merged_dir else workspace / MERGED_DIRECTORY_NAME
    comparison_path = (
        options.comparison.resolve()
        if options.comparison
        else workspace / DUPLICATE_AUDIT_DIRECTORY_NAME / "annotation_comparison.json"
    )
    review_directory = options.review_dir.resolve() if options.review_dir else workspace / REVIEW_DIRECTORY_NAME
    comparison = load_json(comparison_path)
    manifest = load_json(merged_directory / "manifest.json")
    comparison_groups = comparison["groups"]
    removed_duplicates, retained_sources = collapse_identical_groups(workspace, comparison_groups, manifest["files"])
    prepare_review_directory(review_directory, options.overwrite_review)
    review_rows = write_conflict_review(workspace, review_directory, comparison_groups)
    refresh_merged_manifest(workspace, merged_directory, manifest)
    report = write_collapse_report(
        workspace / DUPLICATE_AUDIT_DIRECTORY_NAME / "collapse_manifest.json",
        comparison_groups,
        removed_duplicates,
        retained_sources,
        review_rows,
    )
    print(
        json.dumps(
            {key: value for key, value in report.items() if key != "removed_duplicates"}, ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
