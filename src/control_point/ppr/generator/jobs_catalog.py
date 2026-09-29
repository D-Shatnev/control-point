"""Load the bundled work catalog and resolve approximate name hierarchies."""

import csv
import re
from difflib import SequenceMatcher
from importlib.resources import files

_CATALOG_RESOURCE = files("control_point.ppr").joinpath("resources/jobs_catalog.csv")


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _load_catalog() -> list[tuple[str, str]]:
    """Load and cache ``(code, name)`` rows from the bundled CSV catalog."""
    if not hasattr(_load_catalog, "catalog"):
        _load_catalog.catalog = None

    if _load_catalog.catalog is not None:
        return _load_catalog.catalog

    rows: list[tuple[str, str]] = []
    with _CATALOG_RESOURCE.open(encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader)  # header
        for row in reader:
            if len(row) < 2:
                continue
            code, name = row[0].strip(), row[1].strip()
            if code and name:
                rows.append((code, name))

    _load_catalog.catalog = rows
    return rows


def _similarity(a: str, b: str) -> float:
    """Compare normalized strings with ``SequenceMatcher``."""
    return SequenceMatcher(None, _normalize(a), _normalize(b)).ratio()


def _find_best_match(job_name: str) -> tuple[str, str] | None:
    catalog = _load_catalog()
    if not catalog:
        return None

    best_row: tuple[str, str] | None = None
    best_score = 0.0

    for code, name in catalog:
        score = _similarity(job_name, name)
        if score > best_score:
            best_score = score
            best_row = (code, name)

    if best_row is None or best_score < 0.5:
        return None

    return best_row


def _build_hierarchy(code: str) -> list[tuple[str, str]]:
    """Return the catalog path from root to ``code``."""
    catalog = _load_catalog()
    code_to_name = dict(catalog)

    parts = code.split(".")
    path: list[tuple[str, str]] = []

    for i in range(1, len(parts) + 1):
        prefix = ".".join(parts[:i])
        name = code_to_name.get(prefix)
        if name is None:
            # Catalogs may omit intermediate hierarchy nodes.
            continue
        path.append((prefix, name))

    return path


def get_job_hierarchy(job_name: str) -> list[tuple[str, str]]:
    """Return the catalog hierarchy leading to the closest matching work name."""
    match = _find_best_match(job_name)
    if match is None:
        return []

    code, _ = match
    return _build_hierarchy(code)
