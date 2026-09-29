"""Scale normative task quantities from site geometry without mutating the source job.

A recognized action/object pair selects an object geometry metric. Standards
are preferred as the normative base; otherwise the existing quantity is used.
Repeated calculations retain the original normative ratio.
"""

import re

from control_point.ppr.generator.geometry import ObjectProfile, compute_all
from control_point.ppr.generator.morphology import is_noun, lemma
from control_point.ppr.generator.stages import STAGE_VERBS
from control_point.ppr.models import Allocation, Job, Task

# Normalized action/object pairs mapped to keys returned by compute_all().

METRIC_MAP: dict[tuple[str, str], str] = {
    # Earthworks
    ("разработка", "грунт"):            "pit_volume",
    ("разработка", "котлован"):         "pit_volume",
    ("разработка", "выемка"):           "pit_volume",
    ("выемка", "грунт"):                "pit_volume",
    ("выемка", "котлован"):             "pit_volume",
    ("рыхление", "грунт"):              "pit_volume",
    ("засыпка", "грунт"):               "backfill_volume",
    ("засыпка", "котлован"):            "backfill_volume",
    ("засыпка", "пазуха"):              "backfill_volume",
    ("засыпка", "конструкция"):         "backfill_volume",
    ("засыпка", "пространство"):        "backfill_volume",
    ("отсыпка", "грунт"):               "backfill_volume",
    ("уплотнение", "грунт"):            "compaction_volume",
    ("уплотнение", "основание"):        "compaction_volume",
    ("планировка", "грунт"):            "grading_area",
    ("планировка", "площадь"):          "grading_area",
    ("срезка", "грунт"):                "grading_area",

    # Foundations
    ("устройство", "фундамент"):        "foundation_slab_volume",
    ("устройство", "плита"):            "foundation_slab_volume",
    ("бетонирование", "фундамент"):     "foundation_slab_volume",
    ("бетонирование", "плита"):         "foundation_slab_volume",
    ("устройство", "подготовка"):       "concrete_prep_volume",
    ("устройство", "основание"):        "gravel_base_volume",
    ("устройство", "щебень"):           "gravel_base_volume",
    ("устройство", "песок"):            "sand_base_volume",
    ("монтаж", "фундамент"):            "foundation_slab_volume",
    ("монтаж", "плита"):                "foundation_slab_volume",

    # Cast-in-place concrete
    ("бетонирование", "перекрытие"):    "floor_slab_volume",
    ("бетонирование", "покрытие"):      "floor_slab_volume",

    # Walls
    ("кладка", "стена"):                "masonry_volume",
    ("кладка", "перегородка"):          "masonry_volume",
    ("кладка", "кирпич"):               "masonry_volume",
    ("кладка", "блок"):                 "masonry_volume",
    ("кладка", "газобетон"):            "masonry_volume",
    ("монтаж", "стена"):                "wall_area",
    ("монтаж", "панель"):               "wall_area",
    ("монтаж", "перегородка"):          "wall_area",
    ("устройство", "стена"):            "wall_area",
    ("устройство", "перегородка"):      "wall_area",
    ("облицовка", "стена"):             "wall_area",
    ("облицовка", "фасад"):             "wall_area",

    # Roofing
    ("устройство", "кровля"):           "roof_area",
    ("монтаж", "кровля"):               "roof_area",
    ("устройство", "покрытие"):         "roof_area",
    ("устройство", "пирог"):            "roof_area",
    ("монтаж", "пирог"):                "roof_area",
    ("монтаж", "стропило"):             "roof_area",
    ("устройство", "стропило"):         "roof_area",
    ("монтаж", "металлочерепица"):      "roof_area",
    ("устройство", "металлочерепица"):  "roof_area",
    ("устройство", "черепица"):         "roof_area",

    # Waterproofing
    ("устройство", "гидроизоляция"):    "building_footprint_area",
    ("монтаж", "гидроизоляция"):        "building_footprint_area",
    ("устройство", "изоляция"):         "building_footprint_area",
    ("монтаж", "изоляция"):             "building_footprint_area",
    ("устройство", "мембрана"):         "building_footprint_area",

    # Other
    ("устройство", "отмостка"):         "building_perimeter",
    ("устройство", "цоколь"):           "building_perimeter",
    ("устройство", "парапет"):          "roof_area",
    ("монтаж", "парапет"):              "roof_area",
    ("устройство", "водосток"):         "roof_area",
    ("монтаж", "водосток"):             "roof_area",
}

METRIC_MAP_NORM: dict[tuple[str, str], str] = {
    (lemma(verb), lemma(obj)): metric
    for (verb, obj), metric in METRIC_MAP.items()
}

def extract_verb_subject(name: str) -> tuple[str, str] | None:
    """Extract the first configured action and subsequent noun from a task name."""
    words = re.findall(r"[\u0430-\u044f\u0451a-z]+", name.lower())

    verb_lemma = None
    verb_pos = -1
    for i, w in enumerate(words):
        word_lemma = lemma(w)
        if word_lemma in STAGE_VERBS and len(word_lemma) > 3:
            verb_lemma = word_lemma
            verb_pos = i
            break

    if verb_lemma is None:
        return None

    # First noun following the action.
    for w in words[verb_pos + 1:]:
        if is_noun(w):
            subject_lemma = lemma(w)
            if len(subject_lemma) > 3:
                return (verb_lemma, subject_lemma)

    return None

def find_metric(task: Task) -> str | None:
    """Find the geometry metric mapped to a task's action/object pair."""
    pair = extract_verb_subject(task.name)
    if pair is None:
        return None
    return METRIC_MAP_NORM.get(pair)


def _scaled_quantity(allocation: Allocation, coefficient: float) -> float | None:
    """Scale the normative value when present, otherwise retain an unknown quantity."""
    base_quantity = allocation.standard if allocation.standard is not None else allocation.quantity
    return base_quantity * coefficient if base_quantity is not None else None


def recalculate_job(
    job: Job,
    profile: ObjectProfile
) -> Job:
    """Return a new job with recognized normative quantities scaled to the profile."""
    metrics = compute_all(profile)

    new_tasks: list[Task] = []

    for task in job.tasks:
        metric_key = find_metric(task)

        if metric_key is None or metric_key not in metrics:
            new_tasks.append(Task(
                name=task.name,
                unit=task.unit,
                volume=None,
                measure_multiplier=task.measure_multiplier,
                sequence_order=task.sequence_order,
                start_datetime=task.start_datetime,
                stop_datetime=task.stop_datetime,
                allocations=[
                    Allocation(
                        resource_name=a.resource_name,
                        resource_kind=a.resource_kind,
                        quantity=a.quantity,
                        standard=a.standard,
                        unit=a.unit,
                        start_datetime=a.start_datetime,
                        stop_datetime=a.stop_datetime
                    )
                    for a in task.allocations
                ],
            ))
            continue

        v_new = metrics[metric_key]
        v_base = task.volume if task.volume is not None else task.measure_multiplier
        if not v_base:
            v_base = 1.0

        k = v_new / v_base

        new_allocations = [
            Allocation(
                resource_name=allocation.resource_name,
                resource_kind=allocation.resource_kind,
                quantity=_scaled_quantity(allocation, k),
                standard=allocation.standard,
                unit=allocation.unit,
                start_datetime=allocation.start_datetime,
                stop_datetime=allocation.stop_datetime,
            )
            for allocation in task.allocations
        ]

        new_tasks.append(Task(
            name=task.name,
            unit=task.unit,
            volume=v_new,
            measure_multiplier=task.measure_multiplier,
            sequence_order=task.sequence_order,
            allocations=new_allocations,
            start_datetime=task.start_datetime,
            stop_datetime=task.stop_datetime
        ))

    return Job(
        name=job.name,
        matched_catalog_code=job.matched_catalog_code,
        start_datetime=job.start_datetime,
        stop_datetime=job.stop_datetime,
        tasks=new_tasks,
    )
