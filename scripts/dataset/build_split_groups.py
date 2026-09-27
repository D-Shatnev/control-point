#!/usr/bin/env python3
"""Build source-aware groups for a leak-resistant dataset split.

Each group must stay wholly in either train or validation. Grouping combines
temporally adjacent construction-camera frames, matching Roboflow export names,
and consecutive MOCS numeric frames to prevent highly similar images crossing
the split boundary.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from _common import workspace_root

CAMERA_PATTERN = re.compile(r"^(camera_[0-9.]+)_(\d{4}-\d{2}-\d{2}T\d{2}_\d{2}_\d{2})")
ROBLOFLOW_FILENAME_PATTERN = re.compile(r"^(.*)\.rf\.[0-9a-f]+$", re.IGNORECASE)
MOCS_NUMBER_PATTERN = re.compile(r"^(\d+)$")
CAMERA_GAP_SECONDS = 120
MOCS_BLOCK_SIZE = 30
GROUP_MANIFEST_FILENAME = "group_manifest.json"


@dataclass(frozen=True)
class SourceRecord:
    """Store the manifest fields used when constructing split groups.

    Attributes:
        source: Identifier of the source dataset.
        source_image: Original image path relative to the workspace.
        merged_image: Image link path relative to the workspace.
        merged_label: YOLO label path relative to the workspace.
    """

    source: str
    source_image: str
    merged_image: str
    merged_label: str


@dataclass(frozen=True)
class SplitGroup:
    """Describe a group that cannot be divided between train and validation.

    Attributes:
        group_id: Stable identifier derived from source-specific grouping rules.
        size: Number of images in the group.
        negative_images: Images that have no retained YOLO annotations.
        class_object_counts: Object counts keyed by canonical numeric class ID.
        merged_images: Paths to merged images included in the group.
    """

    group_id: str
    size: int
    negative_images: int
    class_object_counts: dict[int, int]
    merged_images: list[str]


def parse_arguments(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line options for split-group generation.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.

    Returns:
        Parsed command-line namespace.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, help="Dataset workspace path.")
    parser.add_argument(
        "--merged-dir",
        type=Path,
        help="Merged dataset directory. Defaults to merged_yolo in the workspace.",
    )
    parser.add_argument(
        "--camera-gap-seconds",
        type=int,
        default=CAMERA_GAP_SECONDS,
        help="Maximum gap between frames in one construction-camera group.",
    )
    parser.add_argument(
        "--mocs-block-size",
        type=int,
        default=MOCS_BLOCK_SIZE,
        help="Number of adjacent numeric MOCS frames in one group.",
    )
    return parser.parse_args(arguments)


def source_origin_name(path: Path) -> str:
    """Return a source filename without a Roboflow export suffix.

    Args:
        path: Source image path.

    Returns:
        Filename stem preceding a Roboflow suffix, if present.
    """
    match = ROBLOFLOW_FILENAME_PATTERN.match(path.stem)
    return match.group(1) if match else path.stem


def load_source_records(manifest_path: Path) -> list[SourceRecord]:
    """Load source records from the merged dataset manifest.

    Args:
        manifest_path: Path to the merged dataset manifest.

    Returns:
        Source records in the manifest order.

    Raises:
        ValueError: If the manifest does not contain a files list.
    """
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, list):
        raise ValueError(f"Expected a files list in {manifest_path}")
    return [SourceRecord(**record) for record in files]


def group_non_camera_records(
    records: Iterable[SourceRecord], mocs_block_size: int
) -> tuple[dict[str, list[SourceRecord]], dict[str, list[tuple[datetime, SourceRecord]]]]:
    """Group records that do not need camera-timestamp processing.

    Args:
        records: Source records from the merged dataset manifest.
        mocs_block_size: Number of numeric MOCS frames per group.

    Returns:
        Directly assigned groups and construction-camera frames pending temporal
        grouping.

    Raises:
        ValueError: If mocs_block_size is not positive.
    """
    if mocs_block_size <= 0:
        raise ValueError("mocs_block_size must be positive")
    groups: dict[str, list[SourceRecord]] = defaultdict(list)
    camera_frames: dict[str, list[tuple[datetime, SourceRecord]]] = defaultdict(list)
    for record in records:
        source_path = Path(record.source_image)
        if record.source == "construction_equipment":
            camera_match = CAMERA_PATTERN.match(source_path.stem)
            if camera_match:
                timestamp = datetime.strptime(camera_match.group(2), "%Y-%m-%dT%H_%M_%S")
                camera_frames[camera_match.group(1)].append((timestamp, record))
            else:
                groups[f"ce-single__{source_origin_name(source_path)}"].append(record)
        elif record.source in {"cvd8", "constructionxc7c"}:
            groups[f"roboflow-origin__{source_origin_name(source_path)}"].append(record)
        elif record.source == "mocs":
            numeric_match = MOCS_NUMBER_PATTERN.match(source_path.stem)
            if numeric_match:
                block = int(numeric_match.group(1)) // mocs_block_size
                groups[f"mocs-block__{block:06d}"].append(record)
            else:
                groups[f"mocs-single__{source_path.stem}"].append(record)
        else:
            groups[f"single__{record.source}__{source_path.stem}"].append(record)
    return groups, camera_frames


def add_camera_groups(
    groups: dict[str, list[SourceRecord]],
    camera_frames: dict[str, list[tuple[datetime, SourceRecord]]],
    camera_gap_seconds: int,
) -> None:
    """Add consecutive construction-camera frames to groups in place.

    Args:
        groups: Existing groups that receive camera-frame records.
        camera_frames: Timestamped records keyed by camera identifier.
        camera_gap_seconds: Time gap that begins a new camera group.

    Raises:
        ValueError: If camera_gap_seconds is negative.
    """
    if camera_gap_seconds < 0:
        raise ValueError("camera_gap_seconds cannot be negative")
    for camera_name, frames in camera_frames.items():
        block = 0
        previous_timestamp: datetime | None = None
        for timestamp, record in sorted(frames, key=lambda frame: frame[0]):
            if previous_timestamp and (timestamp - previous_timestamp).total_seconds() > camera_gap_seconds:
                block += 1
            groups[f"ce-camera__{camera_name}__block_{block:05d}"].append(record)
            previous_timestamp = timestamp


def label_object_counts(label_path: Path) -> tuple[int, Counter[int]]:
    """Count YOLO objects and negative images for one label file.

    Args:
        label_path: Path to a generated YOLO label file.

    Returns:
        A negative-image flag and object counts keyed by numeric class ID.
    """
    rows = [row.split() for row in label_path.read_text(encoding="utf-8").splitlines() if row.strip()]
    return int(not rows), Counter(int(row[0]) for row in rows)


def build_split_groups(workspace: Path, groups: dict[str, list[SourceRecord]]) -> list[SplitGroup]:
    """Calculate group sizes, class counts and negative-image counts.

    Args:
        workspace: Root directory used to resolve merged label paths.
        groups: Records grouped by leak-prevention rule.

    Returns:
        Groups sorted by their stable group identifier.
    """
    split_groups = []
    for group_id, members in sorted(groups.items()):
        negative_images = 0
        object_counts: Counter[int] = Counter()
        for member in members:
            negative, counts = label_object_counts(workspace / member.merged_label)
            negative_images += negative
            object_counts.update(counts)
        split_groups.append(
            SplitGroup(
                group_id=group_id,
                size=len(members),
                negative_images=negative_images,
                class_object_counts=dict(sorted(object_counts.items())),
                merged_images=[member.merged_image for member in members],
            )
        )
    return split_groups


def build_report(
    records: list[SourceRecord], groups: list[SplitGroup], camera_gap_seconds: int, mocs_block_size: int
) -> dict[str, Any]:
    """Build the persisted group-manifest report.

    Args:
        records: All source records in the merged dataset.
        groups: Calculated split groups.
        camera_gap_seconds: Camera segmentation threshold used for this report.
        mocs_block_size: MOCS sequence block size used for this report.

    Returns:
        JSON-serialisable group-manifest report.
    """
    assignments = [asdict(group) for group in groups]
    return {
        "rules": {
            "construction_equipment_camera_gap_seconds": camera_gap_seconds,
            "mocs_numeric_block_size": mocs_block_size,
            "roboflow_origin_rule": "Filename before the .rf hash suffix is shared across CVD8 and constructionxc7c.",
        },
        "images": len(records),
        "groups": len(groups),
        "group_size_distribution": dict(sorted(Counter(group.size for group in groups).items())),
        "largest_groups": sorted(assignments, key=lambda group: group["size"], reverse=True)[:30],
        "assignments": assignments,
    }


def write_report(merged_directory: Path, report: dict[str, Any]) -> None:
    """Write the group manifest as UTF-8 JSON.

    Args:
        merged_directory: Directory containing the merged dataset.
        report: JSON-serialisable group-manifest report.
    """
    (merged_directory / GROUP_MANIFEST_FILENAME).write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main(arguments: Sequence[str] | None = None) -> None:
    """Generate grouping metadata and print its compact summary.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.
    """
    options = parse_arguments(arguments)
    workspace = workspace_root(options.workspace)
    merged_directory = options.merged_dir.resolve() if options.merged_dir else workspace / "merged_yolo"
    records = load_source_records(merged_directory / "manifest.json")
    groups, camera_frames = group_non_camera_records(records, options.mocs_block_size)
    add_camera_groups(groups, camera_frames, options.camera_gap_seconds)
    split_groups = build_split_groups(workspace, groups)
    report = build_report(records, split_groups, options.camera_gap_seconds, options.mocs_block_size)
    write_report(merged_directory, report)
    print(
        json.dumps(
            {
                "images": report["images"],
                "groups": report["groups"],
                "largest_group_size": max((group.size for group in split_groups), default=0),
                "groups_gt_1": sum(group.size > 1 for group in split_groups),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
