"""Convert GESN XML source files into JSON job catalogues for RAG indexing."""

from __future__ import annotations

import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from control_point.ppr import PPRManager
from control_point.ppr.models import Allocation, Job, ResourceKind, Task, Unit, Units

STORAGE = Path(__file__).resolve().parent
OUT_DIR = STORAGE / "base"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _safe_float(value: str | None) -> float | None:
    """Parse an optional decimal value used in the source XML."""
    if not value:
        return None
    try:
        return float(value.replace(",", "."))
    except ValueError:
        return None


def load_resource_catalog(path: Path, kind: ResourceKind) -> dict[str, dict]:
    """Load one XML resource catalogue keyed by its source code."""
    tree = ET.parse(path)
    root = tree.getroot()
    catalog: dict[str, dict] = {}
    for res in root.iter("Resource"):
        code = res.get("Code")
        if not code:
            continue
        catalog[code] = {
            "name": res.get("Name") or "",
            "unit": res.get("MeasureUnit") or "?",
            "kind": kind,
        }
    return catalog


def load_all_resources() -> dict[str, dict]:
    """Load machinery and material catalogues used by the GESN sources."""
    res: dict[str, dict] = {}
    res.update(load_resource_catalog(STORAGE / "ФСБЦ_Мат&Оборуд.xml", ResourceKind.MATERIAL))
    res.update(load_resource_catalog(STORAGE / "ФСБЦ_Маш.xml", ResourceKind.MACHINERY))
    return res


_UNIT_RE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)?\s*(.+?)\s*$")

_UNIT_ALIASES = {
    "м3": Units.M3, "м³": Units.M3, "m3": Units.M3,
    "м2": Units.M2, "м²": Units.M2, "m2": Units.M2,
    "м": Units.M, "m": Units.M,
    "м.п.": Units.MP, "м.п": Units.MP,
    "мм": Units.MM,
    "л": Units.L,
    "т": Units.T, "кг": Units.KG,
    "шт.": Units.PCS, "шт": Units.PCS2,
    "компл.": Units.SET,
    "элемент": Units.ELEMENT,
    "чел.-ч": Units.MAN_HOUR,
    "чел.-смен": Units.MAN_SHIFT,
    "маш.-ч": Units.MACH_HOUR,
    "маш.-смен": Units.MACH_SHIFT,
    "чел.": Units.HUMAN,
    "маш.": Units.MACHINE,
    "%": Units.PERCENT,
}


def parse_measure_unit(raw: str | None) -> tuple[Unit, float]:
    """Map a source unit label and multiplier to the canonical PPR unit."""
    if not raw:
        return Units.UNKNOWN, 1.0
    m = _UNIT_RE.match(raw)
    if not m:
        return Units.UNKNOWN, 1.0
    num_str, unit_str = m.group(1), m.group(2)
    try:
        volume = float(num_str.replace(",", ".")) if num_str else 1.0
    except ValueError:
        volume = 1.0
    unit = _UNIT_ALIASES.get(unit_str.strip().lower())
    if unit is None:
        unit = Units.get_unit_by_label(unit_str.strip())
    return unit, volume


def build_allocations(
    work_el: ET.Element,
    resources: dict[str, dict],
) -> list[Allocation]:
    """Build resource allocations for one normative work XML element."""
    allocations: list[Allocation] = []

    for r in work_el.findall("./Resources/Resource"):
        code = r.get("Code")
        if not code:
            continue

        # 1-* — Labor of construction workers: we skip
        # 2 — Labor of machinists: we skip
        if code.startswith("1-") or code == "2":
            continue

        qty = _safe_float(r.get("Quantity"))

        info = resources.get(code)

        if code.startswith("91."):
            kind = ResourceKind.MACHINERY
        else:
            kind = ResourceKind.MATERIAL

        allocations.append(Allocation(
            resource_name=info["name"] if info else (r.get("EndName") or code),
            resource_kind=kind,
            quantity=0,
            standard=qty,
            unit=parse_measure_unit(info["unit"] if info else None)[0],
        ))

    return allocations

def walk_sections(
    section: ET.Element,
    path: list[str],
    source: str,
    resources: dict[str, dict],
    out: list[Job],
) -> None:  # pylint: disable=too-many-locals
    """Recursively convert a GESN section tree into catalogue jobs."""
    name = section.get("Name")
    sec_type = section.get("Type")

    if sec_type == "Таблица":
        job_name = " / ".join([*path, name]) if name else " / ".join(path)
        job_name = f"[{source}] {job_name}"
        tasks: list[Task] = []

        for name_group in section.findall("NameGroup"):
            begin = name_group.get("BeginName") or ""
            for work in name_group.findall("Work"):
                end = work.get("EndName") or ""
                task_name = (begin + " " + end).strip() or begin or end

                unit, volume = parse_measure_unit(work.get("MeasureUnit"))
                allocs = build_allocations(work, resources)

                tasks.append(
                    Task(
                        name=task_name,
                        unit=unit,
                        volume=None,
                        measure_multiplier=volume,
                        allocations=allocs,
                    )
                )

        if tasks:
            out.append(
                Job(
                    name=job_name,
                    matched_catalog_code=section.get("Code"),
                    tasks=tasks,
                )
            )
        return

    new_path = [*path, name] if name else path
    for child in section.findall("Section"):
        walk_sections(child, new_path, source, resources, out)


def parse_gesn_file(path: Path, source: str, resources: dict[str, dict]) -> list[Job]:
    """Parse all resource categories from a GESN XML file."""
    tree = ET.parse(path)
    root = tree.getroot()
    jobs: list[Job] = []
    for category in root.iter("ResourceCategory"):
        for section in category.findall("Section"):
            walk_sections(section, [], source, resources, jobs)
    return jobs


GESN_FILES = [
    ("ГЭСН.xml", "ГЭСН"),
#    ("ГЭСНм.xml", "ГЭСНм"),
#    ("ГЭСНмр.xml", "ГЭСНмр"),
#    ("ГЭСНп.xml", "ГЭСНп"),
#    ("ГЭСНр.xml", "ГЭСНр"),
]


def main() -> None:
    """Build JSON catalogues for every configured GESN source file."""
    resources = load_all_resources()
    print(f"Resources: {len(resources)}")

    for filename, source in GESN_FILES:
        path = STORAGE / filename
        if not path.exists():
            print(f"Not found: {filename}")
            continue
        jobs = parse_gesn_file(path, source, resources)
        out_path = OUT_DIR / f"jobs_{source}.json"
        data = [PPRManager.job_to_dict(j) for j in jobs]
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"{source}: {len(jobs)} jobs → {out_path}")


if __name__ == "__main__":
    main()
