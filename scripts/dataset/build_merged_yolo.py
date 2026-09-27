#!/usr/bin/env python3
"""Build one canonical YOLO dataset from cleaned source datasets.

The builder creates symbolic links to source images and writes remapped YOLO
labels into a new output directory. Source datasets remain unchanged. All
classes are mapped to the approved 16-class canonical taxonomy.
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml
from _common import workspace_root

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png"})
CANONICAL_NAMES = (
    "excavator",
    "dump_truck",
    "bulldozer",
    "mobile_crane",
    "roller",
    "grader",
    "mixer_truck",
    "forklift",
    "loader",
    "backhoe_loader",
    "compact_loader",
    "cargo_truck_trailer",
    "static_crane",
    "crane_manipulator",
    "drilling_pile_rig",
    "concrete_pump_truck",
)
CANONICAL_IDS = {name: index for index, name in enumerate(CANONICAL_NAMES)}
CONSTRUCTION_EQUIPMENT_NAMES = (
    "Dump truck",
    "Excavator",
    "Motor grader",
    "Roller",
    "Crane manipulator",
    "Gazelle",
    "Forklift Standart",
    "Bucket loader Big",
    "Mixer",
    "Tanker",
    "Bulldozer",
    "Cleaning equipment",
    "Truck",
    "Trailer",
    "Forklift Giraffe",
    "Bucket loader Standart",
    "Autocran",
)
CONSTRUCTION_VEHICLE_NAMES = (
    "Boringmachine",
    "Bulldozer",
    "Dump Truck",
    "Excavator",
    "ForkLift",
    "Grader",
    "Loader",
    "Mixer Truck",
    "Mobile Crane",
    "Roller",
)
SOURCE_TO_CANONICAL = {
    "Dump truck": "dump_truck",
    "Dump Truck": "dump_truck",
    "dump truck": "dump_truck",
    "Excavator": "excavator",
    "excavator": "excavator",
    "Bulldozer": "bulldozer",
    "bulldozer": "bulldozer",
    "Roller": "roller",
    "roller": "roller",
    "Mobile Crane": "mobile_crane",
    "mobile crane": "mobile_crane",
    "Autocran": "mobile_crane",
    "Crane": "mobile_crane",
    "Grader": "grader",
    "grader": "grader",
    "Mixer": "mixer_truck",
    "Mixer Truck": "mixer_truck",
    "mixer truck": "mixer_truck",
    "Concrete mixer": "mixer_truck",
    "ForkLift": "forklift",
    "Forklift Standart": "forklift",
    "Forklift Giraffe": "forklift",
    "Loader": "loader",
    "loader": "loader",
    "Motor grader": "loader",
    "Bucket loader Big": "backhoe_loader",
    "Bucket loader Standart": "compact_loader",
    "Truck": "cargo_truck_trailer",
    "Trailer": "cargo_truck_trailer",
    "Static crane": "static_crane",
    "Crane manipulator": "crane_manipulator",
    "Boringmachine": "drilling_pile_rig",
    "Pile driving": "drilling_pile_rig",
    "Pump truck": "concrete_pump_truck",
}
EXCLUDED_SOURCE_CLASSES = (
    "Gazelle",
    "Tanker",
    "Cleaning equipment",
    "Worker",
    "Other vehicle",
    "Hanging head",
    "Truck (MOCS)",
)


@dataclass(frozen=True)
class ManifestRecord:
    """Describe a linked image and its generated YOLO label.

    Attributes:
        source: Source dataset identifier.
        source_image: Image path relative to the workspace.
        merged_image: Linked image path relative to the workspace.
        merged_label: Generated label path relative to the workspace.
        objects: Number of retained bounding boxes.
    """

    source: str
    source_image: str
    merged_image: str
    merged_label: str
    objects: int


@dataclass
class MergeWriter:
    """Write linked images, remapped labels and manifest records.

    Attributes:
        workspace: Root that contains source datasets and output artifacts.
        output: Target directory for the merged dataset.
        records: Manifest entries accumulated during the build.
        class_counts: Number of retained objects per canonical class ID.
    """

    workspace: Path
    output: Path
    records: list[ManifestRecord] = field(default_factory=list)
    class_counts: Counter[int] = field(default_factory=Counter)

    @property
    def images_directory(self) -> Path:
        """Return the directory that stores image symbolic links."""
        return self.output / "images"

    @property
    def labels_directory(self) -> Path:
        """Return the directory that stores generated YOLO labels."""
        return self.output / "labels"

    def prepare(self, overwrite: bool) -> None:
        """Create empty output directories.

        Args:
            overwrite: Whether an existing output directory may be deleted.

        Raises:
            FileExistsError: If output exists and overwrite is false.
        """
        if self.output.exists():
            if not overwrite:
                raise FileExistsError(f"Output already exists: {self.output}. Use --overwrite to replace it.")
            shutil.rmtree(self.output)
        self.images_directory.mkdir(parents=True)
        self.labels_directory.mkdir()

    def add(self, source: str, image_path: Path, relative_path: Path, labels: list[str]) -> None:
        """Link one image, write its labels and update build metadata.

        Args:
            source: Identifier of the source dataset.
            image_path: Existing source image path.
            relative_path: Image path relative to the source dataset root.
            labels: Remapped YOLO label rows to write.

        Raises:
            FileNotFoundError: If the requested source image does not exist.
        """
        if not image_path.is_file():
            raise FileNotFoundError(f"Source image does not exist: {image_path}")
        stem = output_stem(source, relative_path)
        image_link = self.images_directory / f"{stem}{image_path.suffix.lower()}"
        label_path = self.labels_directory / f"{stem}.txt"
        image_link.symlink_to(image_path.resolve())
        label_path.write_text("\n".join(labels) + ("\n" if labels else ""), encoding="utf-8")
        self.records.append(
            ManifestRecord(
                source=source,
                source_image=str(image_path.relative_to(self.workspace)),
                merged_image=str(image_link.relative_to(self.workspace)),
                merged_label=str(label_path.relative_to(self.workspace)),
                objects=len(labels),
            )
        )
        self.class_counts.update(int(label.split()[0]) for label in labels)


def parse_arguments(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line configuration for the merged dataset builder.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.

    Returns:
        Parsed command-line namespace.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, help="Dataset workspace path.")
    parser.add_argument("--output", type=Path, help="Output directory. Defaults to merged_yolo in the workspace.")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing output directory.")
    return parser.parse_args(arguments)


def output_stem(source: str, relative_path: Path) -> str:
    """Build a deterministic, collision-resistant output filename stem.

    Args:
        source: Source dataset identifier.
        relative_path: Original image path relative to the source root.

    Returns:
        Output filename stem composed from source and path segments.
    """
    return "__".join((source, *relative_path.with_suffix("").parts))


def read_yolo_names(data_path: Path) -> tuple[str, ...]:
    """Read YOLO class names from a data YAML file.

    Args:
        data_path: YOLO dataset configuration path.

    Returns:
        Class names in numerical-ID order.

    Raises:
        ValueError: If the YAML names field is missing or not a list.
    """
    data = yaml.safe_load(data_path.read_text(encoding="utf-8"))
    names = data.get("names") if isinstance(data, dict) else None
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ValueError(f"Expected a names list in {data_path}")
    return tuple(names)


def remap_yolo_rows(rows: Sequence[str], source_names: Sequence[str]) -> list[str]:
    """Map YOLO rows from a source taxonomy to the canonical taxonomy.

    Args:
        rows: Raw, non-empty YOLO annotation rows.
        source_names: Source class names indexed by the YOLO class ID.

    Returns:
        Valid rows for mapped canonical classes. Unmapped source classes are
        intentionally excluded while retaining negative images.

    Raises:
        ValueError: If a row has no class ID or references an unknown ID.
    """
    mapped_rows = []
    for row in rows:
        values = row.split()
        if not values:
            continue
        try:
            source_name = source_names[int(values[0])]
        except (IndexError, ValueError) as error:
            raise ValueError(f"Invalid YOLO class ID in row: {row}") from error
        canonical_name = SOURCE_TO_CANONICAL.get(source_name)
        if canonical_name:
            mapped_rows.append(" ".join((str(CANONICAL_IDS[canonical_name]), *values[1:])))
    return mapped_rows


def collect_yolo_source(writer: MergeWriter, dataset_path: Path, source: str, names: Sequence[str]) -> None:
    """Add all supported YOLO images from one source dataset.

    Args:
        writer: Merge writer that receives images and remapped labels.
        dataset_path: Source dataset directory.
        source: Identifier written to each manifest record.
        names: Source class names indexed by YOLO ID.
    """
    for image_path in sorted(dataset_path.rglob("images/*")):
        if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        label_path = label_path_for_image(image_path)
        if not label_path.exists():
            continue
        rows = label_path.read_text(encoding="utf-8").splitlines()
        writer.add(source, image_path, image_path.relative_to(dataset_path), remap_yolo_rows(rows, names))


def label_path_for_image(image_path: Path) -> Path:
    """Return the expected YOLO label path for an image path.

    Args:
        image_path: Path below an images directory.

    Returns:
        Matching path below a sibling labels directory.

    Raises:
        ValueError: If image_path is not below an images directory.
    """
    try:
        images_index = image_path.parts.index("images")
    except ValueError as error:
        raise ValueError(f"Image path does not contain an images directory: {image_path}") from error
    return Path(*image_path.parts[:images_index], "labels", *image_path.parts[images_index + 1 :]).with_suffix(".txt")


def coco_to_yolo_row(annotation: dict[str, Any], image: dict[str, Any], category_names: dict[int, str]) -> str | None:
    """Convert one mapped COCO bounding box to a canonical YOLO row.

    Args:
        annotation: COCO annotation with category_id and bbox.
        image: COCO image metadata with width and height.
        category_names: COCO category names keyed by category ID.

    Returns:
        Canonical YOLO row, or None when the source class is excluded.
    """
    canonical_name = SOURCE_TO_CANONICAL.get(category_names[annotation["category_id"]])
    if canonical_name is None:
        return None
    x, y, width, height = annotation["bbox"]
    image_width, image_height = image["width"], image["height"]
    return (
        f"{CANONICAL_IDS[canonical_name]} {(x + width / 2) / image_width:.8f} "
        f"{(y + height / 2) / image_height:.8f} {width / image_width:.8f} {height / image_height:.8f}"
    )


def collect_coco_source(writer: MergeWriter) -> None:
    """Add all images from the constructionxc7c COCO source dataset.

    Args:
        writer: Merge writer that receives images and converted labels.
    """
    dataset_path = writer.workspace / "constructionxc7c" / "data"
    for split_name in ("train", "valid", "test"):
        split_path = dataset_path / split_name
        data = json.loads((split_path / "_annotations.coco.json").read_text(encoding="utf-8"))
        category_names = {category["id"]: category["name"] for category in data["categories"]}
        annotations_by_image: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for annotation in data["annotations"]:
            annotations_by_image[annotation["image_id"]].append(annotation)
        for image in data["images"]:
            rows = [
                row
                for annotation in annotations_by_image[image["id"]]
                if (row := coco_to_yolo_row(annotation, image, category_names)) is not None
            ]
            image_path = split_path / image["file_name"]
            writer.add("constructionxc7c", image_path, Path(split_name) / image["file_name"], rows)


def collect_mocs_source(writer: MergeWriter) -> None:
    """Add all converted MOCS validation images.

    Args:
        writer: Merge writer that receives images and remapped labels.
    """
    dataset_path = writer.workspace / "MOCS" / "yolo_bbox_val"
    source_names = read_yolo_names(dataset_path / "data.yaml")
    for label_path in sorted((dataset_path / "labels").glob("*.txt")):
        image_path = dataset_path / "images" / f"{label_path.stem}.jpg"
        rows = label_path.read_text(encoding="utf-8").splitlines()
        writer.add("mocs", image_path, Path("val") / image_path.name, remap_yolo_rows(rows, source_names))


def write_metadata(writer: MergeWriter) -> dict[str, object]:
    """Write YOLO configuration, mapping and build manifest.

    Args:
        writer: Completed merge writer containing output metadata.

    Returns:
        Summary written to the merged dataset manifest.
    """
    data_config = {
        "path": ".",
        "train": "images",
        "val": "images",
        "nc": len(CANONICAL_NAMES),
        "names": list(CANONICAL_NAMES),
    }
    (writer.output / "data.yaml").write_text(yaml.safe_dump(data_config, sort_keys=False), encoding="utf-8")
    mapping = {
        "canonical_names": list(CANONICAL_NAMES),
        "source_to_canonical": SOURCE_TO_CANONICAL,
        "excluded_source_classes": list(EXCLUDED_SOURCE_CLASSES),
    }
    (writer.output / "class_mapping.json").write_text(
        json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    summary: dict[str, object] = {
        "images": len(writer.records),
        "labels": len(writer.records),
        "negatives": sum(record.objects == 0 for record in writer.records),
        "objects_by_class": {name: writer.class_counts[index] for index, name in enumerate(CANONICAL_NAMES)},
        "source_images": dict(Counter(record.source for record in writer.records)),
        "files": [asdict(record) for record in writer.records],
    }
    (writer.output / "manifest.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main(arguments: Sequence[str] | None = None) -> None:
    """Build the merged YOLO dataset and print its summary.

    Args:
        arguments: Arguments to parse. Uses process arguments when omitted.
    """
    options = parse_arguments(arguments)
    workspace = workspace_root(options.workspace)
    output = options.output.resolve() if options.output else workspace / "merged_yolo"
    writer = MergeWriter(workspace=workspace, output=output)
    writer.prepare(options.overwrite)
    collect_yolo_source(
        writer, workspace / "construction-equipment", "construction_equipment", CONSTRUCTION_EQUIPMENT_NAMES
    )
    collect_yolo_source(
        writer, workspace / "Construction Vehicle Detection 8.v3i.yolo26", "cvd8", CONSTRUCTION_VEHICLE_NAMES
    )
    collect_coco_source(writer)
    collect_mocs_source(writer)
    summary = write_metadata(writer)
    print(
        json.dumps(
            {key: summary[key] for key in ("images", "labels", "negatives", "objects_by_class", "source_images")},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
