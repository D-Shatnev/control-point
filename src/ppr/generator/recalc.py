# recalc.py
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
    volume             — фактический объём работы на объекте;
    allocations        — список ресурсов с quantity (норматив).

    ДО пересчёта:
        volume = None (или значение из базы знаний, если оно там было)
        measure_multiplier = 1000
        quantity = 115.36 маш.-час (норматив на 1000 м³)

    ПОСЛЕ пересчёта:
        volume = 10867.5 м³ (фактический объём объекта)
        measure_multiplier = 1000 (не трогаем)
        quantity = 1253.67 маш.-час (фактическое значение для объекта)

АЛГОРИТМ:
    1. Для каждой Task находим метрику geometry по паре
       (сказуемое, подлежащее).
    2. Если метрика найдена:
        - V_объект = metrics[metric_key];
        - k = V_объект / task.measure_multiplier;
        - quantity_факт = quantity × k;
        - task.volume = V_объект.
    3. Если метрика не найдена:
        - task.volume = None;
        - quantity не трогаем (остаётся норматив).

ИЗВЛЕЧЕНИЕ (СКАЗУЕМОЕ, ПОДЛЕЖАЩЕЕ):
    Сказуемое — первый глагол из STAGE_VERBS в названии.
    Подлежащее — первое СУЩЕСТВИТЕЛЬНОЕ после сказуемого.
    Часть речи определяется через pymorphy3.
"""

import re

import pymorphy3

from src.ppr.models import Job, Task, Allocation
from src.ppr.generator.stages import STAGE_VERBS
from src.ppr.generator.geometry import ObjectProfile, compute_all


# ============================================================
# Морфологический анализатор
# ============================================================

morph = pymorphy3.MorphAnalyzer()


def _lemma(word: str) -> str:
    """Нормальная форма слова через pymorphy."""
    return morph.parse(word)[0].normal_form


def _is_noun(word: str) -> bool:
    """Проверяет, является ли слово существительным."""
    return "NOUN" in morph.parse(word)[0].tag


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


# Нормализация ключей через pymorphy (на старте)
METRIC_MAP_NORM: dict[tuple[str, str], str] = {
    (_lemma(verb), _lemma(obj)): metric
    for (verb, obj), metric in METRIC_MAP.items()
}


# ============================================================
# Извлечение сказуемого и подлежащего
# ============================================================

def extract_verb_subject(name: str) -> tuple[str, str] | None:
    """
    Извлекает пару (сказуемое, подлежащее) из названия таски.

    СКАЗУЕМОЕ — первый глагол из STAGE_VERBS.
    ПОДЛЕЖАЩЕЕ — первое СУЩЕСТВИТЕЛЬНОЕ после сказуемого.

    Возвращает (verb_lemma, subject_lemma) или None.
    """
    words = re.findall(r"[а-яёa-z]+", name.lower())

    # --- сказуемое ---
    verb_lemma = None
    verb_pos = -1
    for i, w in enumerate(words):
        lemma = _lemma(w)
        if lemma in STAGE_VERBS and len(lemma) > 3:
            verb_lemma = lemma
            verb_pos = i
            break

    if verb_lemma is None:
        return None

    # --- подлежащее ---
    for w in words[verb_pos + 1:]:
        if _is_noun(w):
            subject_lemma = _lemma(w)
            if len(subject_lemma) > 3:
                return (verb_lemma, subject_lemma)

    return None


# ============================================================
# Поиск метрики
# ============================================================

def find_metric(task: Task) -> str | None:
    """Находит метрику geometry по паре (сказуемое, подлежащее)."""
    pair = extract_verb_subject(task.name)
    if pair is None:
        return None
    return METRIC_MAP_NORM.get(pair)


# ============================================================
# Пересчёт Job
# ============================================================

def recalc_job(
    job: Job,
    profile: ObjectProfile,
    debug: bool = False,
) -> Job:
    """
    Пересчитывает нормативы Job под конкретный объект.

    Для каждой Task:
        - если метрика найдена:
            V_объект = metrics[metric_key];
            k = V_объект / task.measure_multiplier;
            quantity = quantity × k;
            task.volume = V_объект;
        - если метрика не найдена:
            task.volume = None;
            quantity не трогаем.

    Оригинальный Job не изменяется — возвращается новый.

    Параметры:
        job     — Job из базы знаний;
        profile — ObjectProfile конкретного объекта;
        debug   — печатать отладку.

    Возвращает новый Job с пересчитанными values.
    """
    metrics = compute_all(profile)

    new_tasks: list[Task] = []

    for task in job.tasks:
        metric_key = find_metric(task)

        if metric_key is None or metric_key not in metrics:
            if debug:
                pair = extract_verb_subject(task.name)
                print(f"  [skip]  {task.name[:70]}")
                print(f"          pair={pair}")

            # Не пересчитываем — оставляем как есть
            new_allocations = [
                Allocation(
                    resource_name=a.resource_name,
                    resource_kind=a.resource_kind,
                    quantity=a.quantity,
                    unit=a.unit,
                )
                for a in task.allocations
            ]

            new_tasks.append(Task(
                name=task.name,
                unit=task.unit,
                volume=None,                       # объём объекта неизвестен
                measure_multiplier=task.measure_multiplier,
                sequence_order=task.sequence_order,
                allocations=new_allocations,
            ))
        else:
            v_object = metrics[metric_key]
            v_izmeritel = task.measure_multiplier or 1.0
            k = v_object / v_izmeritel if v_izmeritel > 0 else 0.0

            if debug:
                print(f"  [ok]    {task.name[:60]}")
                print(f"          metric={metric_key}, V={v_object:.2f}, k={k:.3f}")

            new_allocations = [
                Allocation(
                    resource_name=a.resource_name,
                    resource_kind=a.resource_kind,
                    quantity=(a.quantity * k) if a.quantity is not None else None,
                    unit=a.unit,
                )
                for a in task.allocations
            ]

            new_tasks.append(Task(
                name=task.name,
                unit=task.unit,
                volume=v_object,                    # фактический объём
                measure_multiplier=task.measure_multiplier,
                sequence_order=task.sequence_order,
                allocations=new_allocations,
            ))

    return Job(
        name=job.name,
        matched_catalog_code=job.matched_catalog_code,
        start_datetime=job.start_datetime,
        stop_datetime=job.stop_datetime,
        tasks=new_tasks,
    )