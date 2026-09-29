"""Build the deterministic Qdrant index consumed by control_point.rag.Searcher."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from control_point.constants import load_environment
from control_point.rag import RagIndexBuilder, get_rag_settings
from control_point.rag.errors import RagError

LOGGER = logging.getLogger(__name__)


def load_jobs(base_dir: Path) -> list[dict[str, Any]]:
    """Load every generated jobs JSON file in deterministic filename order."""
    jobs: list[dict[str, Any]] = []
    for json_path in sorted(base_dir.glob("jobs_*.json")):
        with json_path.open(encoding="utf-8") as source:
            document = json.load(source)
        if not isinstance(document, list) or not all(isinstance(item, dict) for item in document):
            raise ValueError(f"{json_path} must contain a JSON array of job objects")
        jobs.extend(document)
        LOGGER.info("Loaded %s jobs from %s", len(document), json_path.name)
    return jobs


def build_index(base_dir: Path, *, replace: bool) -> tuple[int, int]:
    """Load source jobs and build one collision-free index generation."""
    jobs = load_jobs(base_dir)
    builder = RagIndexBuilder(get_rag_settings())
    documents = builder.build(jobs, replace=replace)
    return len(documents.headers), len(documents.leaves)


def parse_args(arguments: Iterable[str] | None = None) -> argparse.Namespace:
    """Parse the source directory and explicit destructive-rebuild permission."""
    parser = argparse.ArgumentParser(description="Build the construction-norm Qdrant index")
    parser.add_argument(
        "base_dir",
        nargs="?",
        type=Path,
        default=Path("./storage/base"),
        help="Directory containing generated jobs_*.json files",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Explicitly delete and rebuild existing Qdrant collections",
    )
    return parser.parse_args(arguments)


def main(arguments: Iterable[str] | None = None) -> int:
    """Build the index and return a process status without hiding failure details."""
    load_environment()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    arguments = parse_args(arguments)
    if not arguments.base_dir.is_dir():
        LOGGER.error("Source directory does not exist: %s", arguments.base_dir)
        return 1

    try:
        header_count, leaf_count = build_index(arguments.base_dir, replace=arguments.replace)
    except (OSError, ValueError, RagError) as error:
        LOGGER.error("RAG index build failed: %s", error)
        return 1

    LOGGER.info("RAG index completed: %s headers, %s leaves", header_count, leaf_count)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
