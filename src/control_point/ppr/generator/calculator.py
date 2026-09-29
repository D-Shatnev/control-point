"""
Пересчёт нормативов ФСНБ под конкретный объект.

НАЗНАЧЕНИЕ:
    База знаний ФСНБ содержит НОРМАТИВЫ — сколько маш.-часов,
    материалов и труда тратится на ЕДИНИЦУ работы.

    Для конкретного объекта нужно пересчитать эти нормативы
    в фактические значения.

МОДЕЛЬ ДАННЫХ Task:
    name               — название работы;
    unit               — единица измерения (м³, м², м);
    measure_multiplier — на сколько единиц дана норма (1000, 100, 1);
    volume             — ТЕКУЩИЙ объём работы на объекте;
    allocations        — список ресурсов с quantity.

    ДВА СОСТОЯНИЯ Task:

    A. НЕ пересчитана (volume = None):
        measure_multiplier = 1000
        quantity = 115.36 маш.-час          ← норматив на 1000 м³
        volume = None

    B. Пересчитана (volume задан):
        measure_multiplier = 1000
        quantity = 1253.67 маш.-час         ← фактическое для объекта
        volume = 10867.5                    ← фактический объём

    Норматив восстанавливается формулой:
        норматив = quantity × measure_multiplier / volume
    (только для состояния B).

АЛГОРИТМ (идемпотентный):

    Для каждой Task:

    1. Находим метрику geometry по паре (сказуемое, подлежащее).

    2. Если метрика не найдена:
        - volume = None;
        - quantity не трогаем.

    3. Если метрика найдена:
        V_new = metrics[metric_key]

        База для коэффициента:
        - если volume уже задан → берём ТЕКУЩИЙ volume
          (так мы сначала нормализуем quantity, а потом пересчитываем);
        - если volume = None → берём measure_multiplier
          (первый пересчёт от норматива).

        k = V_new / V_base

        quantity = quantity × k
        volume   = V_new

    Проверка идемпотентности:
        Пересчёт с V_new = 20000 (при volume = 10867.5, quantity = 1253.67):
            k = 20000 / 10867.5 = 1.841
            quantity = 1253.67 × 1.841 = 2308.0
        Норматив сохраняется:
            2308.0 × 1000 / 20000 = 115.4 ✅

ИЗВЛЕЧЕНИЕ (СКАЗУЕМОЕ, ПОДЛЕЖАЩЕЕ):
    Сказуемое — первый глагол из STAGE_VERBS в названии.
    Подлежащее — первое СУЩЕСТВИТЕЛЬНОЕ после сказуемого.
    Часть речи определяется через pymorphy3.
"""

import re

import pymorphy3

from control_point.ppr.models import Job, Task, Allocation
from control_point.ppr.generator.stages import STAGE_VERBS
from control_point.ppr.generator.geometry import ObjectProfile, compute_all
from control_point.ppr.generator.morphology import lemma, is_noun


# ============================================================
# Маппинг (сказуемое, подлежащее) → метрика geometry
# ============================================================
#
# Ключ — пара лемм (глагол, существительное).
# Значение — имя метрики из compute_all(profile).
# Пары, которых нет в словаре, НЕ пересчитываются.

METRIC_MAP: dict[tuple[str, str], str] = {
    # --- ЗЕМЛЯНЫЕ ---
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

    # --- ФУНДАМЕНТ ---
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

    # --- МОНОЛИТ ---
    ("бетонирование", "перекрытие"):    "floor_slab_volume",
    ("бетонирование", "покрытие"):      "floor_slab_volume",

    # --- СТЕНЫ ---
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

    # --- КРОВЛЯ ---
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

    # --- ГИДРОИЗОЛЯЦИЯ ---
    ("устройство", "гидроизоляция"):    "building_footprint_area",
    ("монтаж", "гидроизоляция"):        "building_footprint_area",
    ("устройство", "изоляция"):         "building_footprint_area",
    ("монтаж", "изоляция"):             "building_footprint_area",
    ("устройство", "мембрана"):         "building_footprint_area",

    # --- РАЗНОЕ ---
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
    """
    Извлекает пару (сказуемое, подлежащее) из названия таски.

    СКАЗУЕМОЕ — первый глагол из STAGE_VERBS.
    ПОДЛЕЖАЩЕЕ — первое СУЩЕСТВИТЕЛЬНОЕ после сказуемого.

    Возвращает (verb_lemma, subject_lemma) или None.
    """
    words = re.findall(r"[а-яёa-z]+", name.lower())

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

    # --- подлежащее ---
    for w in words[verb_pos + 1:]:
        if is_noun(w):
            subject_lemma = lemma(w)
            if len(subject_lemma) > 3:
                return (verb_lemma, subject_lemma)

    return None

def find_metric(task: Task) -> str | None:
    """Находит метрику geometry по паре (сказуемое, подлежащее)."""
    pair = extract_verb_subject(task.name)
    if pair is None:
        return None
    return METRIC_MAP_NORM.get(pair)

def recalculate_job(
    job: Job,
    profile: ObjectProfile
) -> Job:
    """
    Пересчитывает нормативы Job под конкретный объект.

    ИДЕМПОТЕНТНО: можно вызывать повторно, норматив не теряется.
    Оригинальный Job не изменяется — возвращается новый.

    Args:
        job (Job) — Job из базы знаний;
        profile (ObjectProfile) — ObjectProfile конкретного объекта;

    Returns:
        Job: новый Job с пересчитанными values.
    """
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
                resource_name=a.resource_name,
                resource_kind=a.resource_kind,
                quantity=(a.standard * k) if a.standard is not None else None,
                standard=a.standard,
                unit=a.unit,
                start_datetime=a.start_datetime,
                stop_datetime=a.stop_datetime
            )
            for a in task.allocations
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