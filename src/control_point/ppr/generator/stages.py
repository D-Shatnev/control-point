"""Group normative tasks by construction stage and retain a median-hour prediction.

Tasks with the same normalized action/object key are alternatives for one
stage. Modifiers are excluded, while sequential operations remain separate.
"""

import re
from collections import defaultdict

from control_point.ppr.generator.morphology import is_noun, lemma
from control_point.ppr.models import ResourceKind, Task, Units

# A task containing these markers is a normative modifier rather than a stage.
MODIFIER_MARKERS = {
    "добавлять",
    "дополнительно",
    "добавка",
    "поправка",
    "коэффициент",
    "надбавка",
}


# Action nouns and verbs that can identify a construction stage.
STAGE_VERBS = {
    # Earthworks
    "разработка",
    "выемка",
    "рыхление",
    "планировка",
    "уплотнение",
    "засыпка",
    "отсыпка",
    "срезка",
    "корчевка",
    "корчевание",
    "перемещение",
    "транспортировка",
    # Installation and construction
    "изготовление",
    "монтаж",
    "установка",
    "возведение",
    "сооружение",
    "строительство",
    "укладка",
    "закладка",
    "настилка",
    # Concrete
    "бетонирование",
    "армирование",
    "омоноличивание",
    "заливка",
    "торкретирование",
    "набрызг",
    # Masonry and walls
    "кладка",
    "облицовка",
    "расшивка",
    "затирка",
    "штукатурка",
    "шпатлевка",
    "окраска",
    "оклейка",
    "грунтовка",
    "побелка",
    # Foundations and piles
    "забивка",
    "погружение",
    "извлечение",
    "бурение",
    # Roofing and waterproofing
    "наплавление",
    "обмазка",
    "инъектирование",
    "герметизация",
    # Utilities
    "прокладка",
    "подключение",
    "испытание",
    "промывка",
    "продувка",
    "опрессовка",
    "наладка",
    "регулировка",
    # Demolition
    "демонтаж",
    "разборка",
    "снятие",
    "снос",
    "разрушение",
    "расчистка",
    "вырубка",
    # Alteration
    "ремонт",
    "реконструкция",
    "усиление",
    "замена",
    "восстановление",
    "переустройство",
    "модернизация",
    # Supporting operations
    "подготовка",
    "уход",
    "защита",
    "крепление",
    "закрепление",
    "устройство",
    "сборка",
    # Site works (function as the operation name itself, not a separate verb+noun)
    "благоустройство",
    "озеленение",
}


def _clean(name: str) -> str:
    """Normalize a task name by removing its suffix, numbers, units, and punctuation."""
    name = name.lower()
    name = re.sub(r":.*$", "", name)
    name = re.sub(r"\d+[.,]?\d*", "", name)
    name = re.sub(r"\b(мм|см|м2|м3|м|шт|кг|т|л)\b", "", name)
    name = re.sub(r"[:;,.()«»\"'№]", " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


def _is_modifier(name: str) -> bool:
    """Return whether a task describes a normative modifier rather than a stage."""
    low = name.lower()
    if "к норме" in low:
        return True
    words = set(re.findall(r"[\u0430-\u044f\u0451]+", low))
    return bool(words & MODIFIER_MARKERS)


def extract_action_object(name: str) -> tuple[str, str] | None:
    """Extract the first configured action and following noun from a work name."""
    words = _clean(name).split()

    # First configured action.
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
    for w in words[verb_pos + 1 :]:
        if is_noun(w):
            obj_lemma = lemma(w)
            if len(obj_lemma) > 3:
                return (verb_lemma, obj_lemma)

    return None


def _stage_key(task: Task) -> tuple[str, str] | None:
    """Return an action/object key unless the task is a modifier or cannot be classified."""
    return None if _is_modifier(task.name) else extract_action_object(task.name)


def classify_tasks(tasks: list[Task]) -> dict[tuple[str, str], list[Task]]:
    """Group classified tasks by action/object key, excluding modifiers and unknown tasks."""
    stages: dict[tuple[str, str], list[Task]] = defaultdict(list)
    for task in tasks:
        key = _stage_key(task)
        if key is None:
            continue
        stages[key].append(task)
    return dict(stages)


def _predicted_machine_hours(task: Task) -> float | None:
    """Return a task's predicted machine hours when its resource units make them comparable."""
    machine_hours = 0.0
    has_machine_hours = False
    for allocation in task.allocations:
        if allocation.resource_kind != ResourceKind.MACHINERY or allocation.unit != Units.MACH_HOUR:
            continue
        value = allocation.quantity if allocation.quantity is not None else allocation.standard
        if value is not None:
            machine_hours += value
            has_machine_hours = True
    return machine_hours if has_machine_hours else None


def _median_candidate(candidates: list[Task]) -> Task:
    """Select the lower median by predicted machine hours, retaining input order for unknown ties."""
    known_hours = [
        (hours, index, task)
        for index, task in enumerate(candidates)
        if (hours := _predicted_machine_hours(task)) is not None
    ]
    if not known_hours:
        return candidates[(len(candidates) - 1) // 2]
    known_hours.sort(key=lambda item: (item[0], item[1]))
    return known_hours[(len(known_hours) - 1) // 2][2]


def collapse_tasks(tasks: list[Task]) -> list[Task]:
    """Keep one deterministic median-hour prediction per stage and discard modifiers."""
    stages = classify_tasks(tasks)
    return [_median_candidate(candidates) for candidates in stages.values()]
