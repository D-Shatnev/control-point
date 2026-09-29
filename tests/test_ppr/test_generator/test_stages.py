"""Tests for PPR stage classification and deterministic candidate selection."""

from control_point.ppr.generator.stages import classify_tasks, collapse_tasks
from control_point.ppr.models import Allocation, ResourceKind, Task, Units

_DRAGLINE_TASK_TEMPLATE = (
    'Разработка грунта в отвал экскаваторами "драглайн" одноковшовыми электрическими шагающими '
    "при работе на гидроэнергетическом строительстве с ковшом вместимостью: {bucket} м3, группа грунтов {group}"
)
_NORMATIVE_MODIFIER = "К норме добавлять 1000 М3 воды на каждые 6 м3 грунта"

ONE_STAGE_TASKS = [
    _DRAGLINE_TASK_TEMPLATE.format(bucket=bucket, group=group)
    for bucket in ("15", "10", "6,3-6,5", "5-6")
    for group in range(1, 7)
] + [_NORMATIVE_MODIFIER]

DIFFERENT_STAGES_TASKS = [
    "Подготовительные работы и установка опалубки",
    "Армирование плиты",
    "Бетонирование плиты",
    "Уход за бетоном и распалубка",
    _NORMATIVE_MODIFIER,
]


def test_classify_tasks_one_stage():
    """Group all non-modifier variants of one excavation operation together."""
    tasks = [Task(name=name, unit=Units.M2) for name in ONE_STAGE_TASKS]
    stages = classify_tasks(tasks)
    assert len(stages) == 1
    assert stages == {("разработка", "грунт"): tasks[:-1]}


def test_classify_tasks_different_stages():
    """Keep sequential operations in distinct construction-stage groups."""
    tasks = [Task(name=name, unit=Units.M2) for name in DIFFERENT_STAGES_TASKS]
    stages = classify_tasks(tasks)
    assert len(stages) == 4
    assert stages == {
        ("установка", "опалубка"): [tasks[0]],
        ("армирование", "плита"): [tasks[1]],
        ("бетонирование", "плита"): [tasks[2]],
        ("уход", "бетон"): [tasks[3]],
    }


def test_classify_tasks_different_stages_with_variants():
    """Keep variants together while retaining groups for distinct operations."""
    tasks = [Task(name=name, unit=Units.M2) for name in DIFFERENT_STAGES_TASKS]
    tasks.extend([Task(name=name, unit=Units.M2) for name in ONE_STAGE_TASKS])
    stages = classify_tasks(tasks)
    assert len(stages) == 5
    tasks.pop()
    tasks.pop(4)
    assert stages == {
        ("установка", "опалубка"): [tasks[0]],
        ("армирование", "плита"): [tasks[1]],
        ("бетонирование", "плита"): [tasks[2]],
        ("уход", "бетон"): [tasks[3]],
        ("разработка", "грунт"): tasks[4:],
    }


def test_collapse_tasks() -> None:
    """Reduce one stage's alternatives to one deterministic draft candidate."""
    tasks = [Task(name=name, unit=Units.M2) for name in ONE_STAGE_TASKS]
    collapsed_tasks = collapse_tasks(tasks)
    assert len(collapsed_tasks) == 1
    assert collapsed_tasks[0] in tasks


def test_collapse_tasks_selects_lower_median_machine_hour_candidate() -> None:
    """A draft keeps a stable central estimate instead of randomly choosing a normative variant."""
    tasks = [
        Task(
            name="Разработка грунта вариант 1",
            unit=Units.M3,
            allocations=[
                Allocation(
                    resource_name="Excavator",
                    resource_kind=ResourceKind.MACHINERY,
                    quantity=120,
                    unit=Units.MACH_HOUR,
                )
            ],
        ),
        Task(
            name="Разработка грунта вариант 2",
            unit=Units.M3,
            allocations=[
                Allocation(
                    resource_name="Excavator",
                    resource_kind=ResourceKind.MACHINERY,
                    quantity=155,
                    unit=Units.MACH_HOUR,
                )
            ],
        ),
        Task(
            name="Разработка грунта вариант 3",
            unit=Units.M3,
            allocations=[
                Allocation(
                    resource_name="Excavator",
                    resource_kind=ResourceKind.MACHINERY,
                    quantity=195,
                    unit=Units.MACH_HOUR,
                )
            ],
        ),
    ]

    collapsed_tasks = collapse_tasks(tasks)

    assert collapsed_tasks == [tasks[1]]
