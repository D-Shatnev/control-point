#!/usr/bin/env python3
"""Audit exact and near-duplicate images across source datasets.

Exact duplicates are identified by SHA-256. Near duplicates use a 64-bit
difference hash and a Hamming-distance threshold of two, which is conservative
enough to identify virtually identical frames rather than visually similar
scenes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from _common import workspace_root
from PIL import Image, ImageOps

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png"})
NEAR_DUPLICATE_DISTANCE = 2
HASH_BUCKET_COUNT = 4
HASH_BUCKET_WIDTH = 16
REPORT_DIRECTORY_NAME = "duplicate_audit"


@dataclass(frozen=True)
class ImageRecord:
    """Describe one source image and its annotation classes.

    Attributes:
        dataset: Stable identifier of the dataset that contains the image.
        path: Image path relative to the configured dataset workspace.
        classes: Sorted class identifiers present in the image annotation.
    """

    dataset: str
    path: str
    classes: tuple[str, ...]


@dataclass(frozen=True)
class ImageFingerprint:
    """Store exact and perceptual hashes calculated for one image.

    Attributes:
        path: Absolute or workspace-relative path supplied to the hash worker.
        sha256: SHA-256 digest of the source file bytes.
        difference_hash: 64-bit grayscale difference hash.
    """

    path: str
    sha256: str
    difference_hash: int


def parse_arguments(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line configuration for the duplicate audit.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.

    Returns:
        Parsed command-line namespace.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workspace",
        type=Path,
        help="Dataset workspace. Defaults to DATASET_WORKSPACE or data/input.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Hash worker processes. Uses the ProcessPoolExecutor default when omitted.",
    )
    return parser.parse_args(arguments)


def difference_hash(image: Image.Image) -> int:
    """Calculate a 64-bit difference hash for an image.

    Args:
        image: Source image opened with Pillow.

    Returns:
        Integer representation of the difference hash.
    """
    pixels = list(ImageOps.grayscale(image).resize((9, 8)).getdata())
    return sum(
        1 << index
        for index, (left, right) in enumerate(
            zip(
                (pixels[row * 9 + column] for row in range(8) for column in range(8)),
                (pixels[row * 9 + column + 1] for row in range(8) for column in range(8)),
                strict=True,
            )
        )
        if left > right
    )


def fingerprint_image(path_text: str) -> ImageFingerprint:
    """Calculate exact and perceptual hashes for one image path.

    Args:
        path_text: Image path serialised for a ProcessPoolExecutor worker.

    Returns:
        Fingerprint for the supplied image.
    """
    path = Path(path_text)
    with Image.open(path) as image:
        perceptual_hash = difference_hash(image)
    return ImageFingerprint(
        path=path_text,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        difference_hash=perceptual_hash,
    )


def label_classes(label_path: Path) -> tuple[str, ...]:
    """Read sorted YOLO class identifiers from an optional label file.

    Args:
        label_path: Expected path to the YOLO label file.

    Returns:
        Sorted unique class identifiers, or an empty tuple when no label exists.
    """
    if not label_path.exists():
        return ()
    return tuple(
        sorted({line.split()[0] for line in label_path.read_text(encoding="utf-8").splitlines() if line.strip()})
    )


def yolo_label_path(image_path: Path) -> Path:
    """Derive the matching YOLO label path from an image path.

    Args:
        image_path: Path below an images directory.

    Returns:
        Equivalent path below a sibling labels directory.

    Raises:
        ValueError: If the image does not belong to an images directory.
    """
    try:
        images_index = image_path.parts.index("images")
    except ValueError as error:
        message = f"Image path does not contain an images directory: {image_path}"
        raise ValueError(message) from error
    return Path(*image_path.parts[:images_index], "labels", *image_path.parts[images_index + 1 :]).with_suffix(".txt")


def collect_yolo_records(workspace: Path, dataset_path: Path, dataset_name: str) -> list[ImageRecord]:
    """Collect image records from a YOLO dataset directory.

    Args:
        workspace: Base directory used to create stable relative paths.
        dataset_path: Directory containing one or more images directories.
        dataset_name: Identifier assigned to each collected record.

    Returns:
        Records for supported image files, sorted by path.
    """
    records = []
    for image_path in sorted(dataset_path.rglob("images/*")):
        if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        records.append(
            ImageRecord(
                dataset=dataset_name,
                path=str(image_path.relative_to(workspace)),
                classes=label_classes(yolo_label_path(image_path)),
            )
        )
    return records


def collect_coco_records(workspace: Path) -> list[ImageRecord]:
    """Collect records from the constructionxc7c COCO source dataset.

    Args:
        workspace: Directory that contains the constructionxc7c dataset.

    Returns:
        Records for existing COCO images from train, valid and test splits.
    """
    dataset_root = workspace / "constructionxc7c" / "data"
    records = []
    for split_name in ("train", "valid", "test"):
        split_path = dataset_root / split_name
        annotation_path = split_path / "_annotations.coco.json"
        data = json.loads(annotation_path.read_text(encoding="utf-8"))
        names_by_id = {category["id"]: category["name"] for category in data["categories"]}
        classes_by_image: dict[int, set[str]] = defaultdict(set)
        for annotation in data["annotations"]:
            classes_by_image[annotation["image_id"]].add(names_by_id[annotation["category_id"]])
        for image in data["images"]:
            image_path = split_path / image["file_name"]
            if image_path.exists():
                records.append(
                    ImageRecord(
                        dataset="constructionxc7c",
                        path=str(image_path.relative_to(workspace)),
                        classes=tuple(sorted(classes_by_image[image["id"]])),
                    )
                )
    return records


def collect_mocs_records(workspace: Path) -> list[ImageRecord]:
    """Collect records from the converted MOCS validation dataset.

    Args:
        workspace: Directory that contains the converted MOCS dataset.

    Returns:
        Records with an existing JPEG image and matching YOLO label file.
    """
    dataset_root = workspace / "MOCS" / "yolo_bbox_val"
    images_path = dataset_root / "images"
    return [
        ImageRecord(
            dataset="MOCS",
            path=str((images_path / f"{label_path.stem}.jpg").relative_to(workspace)),
            classes=label_classes(label_path),
        )
        for label_path in sorted((dataset_root / "labels").glob("*.txt"))
        if (images_path / f"{label_path.stem}.jpg").exists()
    ]


def collect_records(workspace: Path) -> list[ImageRecord]:
    """Collect all image records from the configured source datasets.

    Args:
        workspace: Directory containing all expected source datasets.

    Returns:
        Sorted image records across every configured source dataset.
    """
    records = [
        *collect_yolo_records(workspace, workspace / "construction-equipment", "construction-equipment"),
        *collect_yolo_records(workspace, workspace / "Construction Vehicle Detection 8.v3i.yolo26", "CVD8"),
        *collect_coco_records(workspace),
        *collect_mocs_records(workspace),
    ]
    return sorted(records, key=lambda record: record.path)


def calculate_fingerprints(
    records: Iterable[ImageRecord], workspace: Path, workers: int | None
) -> dict[str, ImageFingerprint]:
    """Calculate fingerprints for every collected record in parallel.

    Args:
        records: Image records to fingerprint.
        workspace: Base directory used to resolve record paths.
        workers: Maximum worker processes, or None for the executor default.

    Returns:
        Mapping from workspace-relative image path to its fingerprint.
    """
    paths = [str(workspace / record.path) for record in records]
    with ProcessPoolExecutor(max_workers=workers) as executor:
        fingerprints = executor.map(fingerprint_image, paths, chunksize=32)
        return {str(Path(fingerprint.path).relative_to(workspace)): fingerprint for fingerprint in fingerprints}


def find_exact_groups(
    records: Iterable[ImageRecord], fingerprints: dict[str, ImageFingerprint]
) -> list[list[dict[str, object]]]:
    """Group records that have identical SHA-256 digests.

    Args:
        records: Records to group.
        fingerprints: Fingerprints keyed by record path.

    Returns:
        Exact duplicate groups serialised for the JSON report.
    """
    groups_by_hash: dict[str, list[ImageRecord]] = defaultdict(list)
    for record in records:
        groups_by_hash[fingerprints[record.path].sha256].append(record)
    return [[asdict(record) for record in group] for _, group in sorted(groups_by_hash.items()) if len(group) > 1]


def near_duplicate_candidates(
    records: list[ImageRecord], fingerprints: dict[str, ImageFingerprint]
) -> set[tuple[int, int]]:
    """Return candidate index pairs that share a difference-hash bucket.

    Args:
        records: Records whose position becomes part of each candidate pair.
        fingerprints: Fingerprints keyed by record path.

    Returns:
        Unique ordered record-index pairs that require distance evaluation.
    """
    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    for index, record in enumerate(records):
        hash_value = fingerprints[record.path].difference_hash
        for block in range(HASH_BUCKET_COUNT):
            bucket = (block, (hash_value >> (block * HASH_BUCKET_WIDTH)) & 0xFFFF)
            buckets[bucket].append(index)
    return {
        (left, right)
        for indices in buckets.values()
        for position, left in enumerate(indices)
        for right in indices[position + 1 :]
    }


def find_near_pairs(records: list[ImageRecord], fingerprints: dict[str, ImageFingerprint]) -> list[dict[str, object]]:
    """Find non-identical records with perceptual hashes within the threshold.

    Args:
        records: Image records in deterministic order.
        fingerprints: Fingerprints keyed by record path.

    Returns:
        Near-duplicate pairs serialised for the JSON report.
    """
    pairs = []
    for left_index, right_index in near_duplicate_candidates(records, fingerprints):
        left_record = records[left_index]
        right_record = records[right_index]
        left_fingerprint = fingerprints[left_record.path]
        right_fingerprint = fingerprints[right_record.path]
        if left_fingerprint.sha256 == right_fingerprint.sha256:
            continue
        distance = (left_fingerprint.difference_hash ^ right_fingerprint.difference_hash).bit_count()
        if distance <= NEAR_DUPLICATE_DISTANCE:
            pairs.append(
                {
                    "distance": distance,
                    "left": asdict(left_record),
                    "right": asdict(right_record),
                }
            )
    return sorted(pairs, key=lambda pair: (pair["distance"], pair["left"]["path"], pair["right"]["path"]))


def write_report(
    report_directory: Path,
    records: list[ImageRecord],
    exact_groups: list[list[dict[str, object]]],
    near_pairs: list[dict[str, object]],
) -> None:
    """Write machine-readable and human-readable duplicate-audit reports.

    Args:
        report_directory: Target directory for generated report files.
        records: All audited image records.
        exact_groups: Exact duplicate groups prepared for JSON serialisation.
        near_pairs: Near-duplicate pairs prepared for JSON serialisation.
    """
    report_directory.mkdir(parents=True, exist_ok=True)
    report = {
        "images_audited": len(records),
        "exact_duplicate_groups": exact_groups,
        "near_duplicate_pairs_dhash_lte_2": near_pairs,
    }
    (report_directory / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    summary = "\n".join(
        (
            "# Image duplicate audit",
            "",
            f"Images audited: {len(records)}.",
            f"Exact SHA-256 duplicate groups: {len(exact_groups)}.",
            f"Near-duplicate dHash pairs at distance two or less: {len(near_pairs)}.",
            "",
            "See report.json for source paths and class annotations.",
        )
    )
    (report_directory / "README.md").write_text(f"{summary}\n", encoding="utf-8")


def main(arguments: Sequence[str] | None = None) -> None:
    """Run the duplicate audit and print a compact JSON summary.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.
    """
    options = parse_arguments(arguments)
    workspace = workspace_root(options.workspace)
    records = collect_records(workspace)
    fingerprints = calculate_fingerprints(records, workspace, options.workers)
    exact_groups = find_exact_groups(records, fingerprints)
    near_pairs = find_near_pairs(records, fingerprints)
    write_report(workspace / REPORT_DIRECTORY_NAME, records, exact_groups, near_pairs)
    print(
        json.dumps(
            {
                "images_audited": len(records),
                "exact_groups": len(exact_groups),
                "near_pairs": len(near_pairs),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
