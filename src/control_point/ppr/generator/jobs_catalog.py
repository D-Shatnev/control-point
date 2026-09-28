import csv
import re
from difflib import SequenceMatcher

from control_point.constants import JOBS_CATALOG_PATH


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _load_catalog() -> list[tuple[str, str]]:
    """Читает csv, возвращает список (code, name)."""
    if not hasattr(_load_catalog, "catalog"):
        _load_catalog.catalog = None
        
    if _load_catalog.catalog is not None:
        return _load_catalog.catalog

    rows: list[tuple[str, str]] = []
    with open(JOBS_CATALOG_PATH, "r", encoding="utf-8") as f:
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
    """SequenceMatcher по нормализованным строкам."""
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
    """
    Возвращает путь от корня до указанного кода.
    12.3.4.2 -> [(12, ...), (12.3, ...), (12.3.4, ...), (12.3.4.2, ...)]
    """
    catalog = _load_catalog()
    code_to_name = dict(catalog)

    parts = code.split(".")
    path: list[tuple[str, str]] = []

    for i in range(1, len(parts) + 1):
        prefix = ".".join(parts[:i])
        name = code_to_name.get(prefix)
        if name is None:
            # промежуточного кода нет в каталоге — пропускаем
            continue
        path.append((prefix, name))

    return path


def get_job_hierarchy(job_name: str) -> list[tuple[str, str]]:
    """
    Возвращает иерархию работы по её названию.
    [('12', 'Выполнение СМР'), ('12.3', 'Устройство подземной части'),
     ('12.3.4', 'Устройство фундамента'), ('12.3.4.2', 'Устройство песчаной подготовки')]
    """
    match = _find_best_match(job_name)
    if match is None:
        return []

    code, _ = match
    return _build_hierarchy(code)
