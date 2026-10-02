"""Tests for geometry-driven normative quantity recalculation."""

import json

from control_point.ppr import PPRManager
from control_point.ppr.generator.calculator import recalculate_job
from control_point.ppr.generator.geometry import ObjectProfile
from control_point.ppr.models import Allocation, Job, ResourceKind, Task, Units

JOB_EXAMPLE = """
        {
            "name": "Устройство гидроизоляции",
            "matched_catalog_code": null,
            "start_datetime": "2024-08-01T00:00:00",
            "stop_datetime": "2024-08-20T00:00:00",
            "tasks": [
                {
                    "name": "Подготовительные работы и устройство основания под гидроизоляцию",
                    "unit": "м²",
                    "volume": null,
                    "measure_multiplier": null,
                    "sequence_order": 1,
                    "start_datetime": "2024-08-01T00:00:00",
                    "stop_datetime": "2024-08-07T00:00:00",
                    "allocations": [
                        {
                            "resource_name": "Рабочий",
                            "resource_kind": "labor",
                            "quantity": 4.0,
                            "unit": "чел.",
                            "start_datetime": "2024-08-01T00:00:00",
                            "stop_datetime": "2024-08-07T00:00:00"
                        },
                        {
                            "resource_name": "Мастер",
                            "resource_kind": "labor",
                            "quantity": 1.0,
                            "unit": "чел.",
                            "start_datetime": "2024-08-01T00:00:00",
                            "stop_datetime": "2024-08-07T00:00:00"
                        },
                        {
                            "resource_name": "Ручной инструмент",
                            "resource_kind": "machinery",
                            "quantity": 1.0,
                            "unit": "компл.",
                            "start_datetime": "2024-08-01T00:00:00",
                            "stop_datetime": "2024-08-07T00:00:00"
                        }
                    ]
                },
                {
                    "name": "Устройство гидроизоляционного слоя",
                    "unit": "м²",
                    "volume": null,
                    "measure_multiplier": null,
                    "sequence_order": 2,
                    "start_datetime": "2024-08-05T00:00:00",
                    "stop_datetime": "2024-08-15T00:00:00",
                    "allocations": [
                        {
                            "resource_name": "Монтажник гидроизоляции",
                            "resource_kind": "labor",
                            "quantity": 6.0,
                            "unit": "чел.",
                            "start_datetime": "2024-08-05T00:00:00",
                            "stop_datetime": "2024-08-15T00:00:00"
                        },
                        {
                            "resource_name": "Мастер",
                            "resource_kind": "labor",
                            "quantity": 1.0,
                            "unit": "чел.",
                            "start_datetime": "2024-08-05T00:00:00",
                            "stop_datetime": "2024-08-15T00:00:00"
                        },
                        {
                            "resource_name": "Ручной инструмент для укладки",
                            "resource_kind": "machinery",
                            "quantity": 1.0,
                            "unit": "компл.",
                            "start_datetime": "2024-08-05T00:00:00",
                            "stop_datetime": "2024-08-15T00:00:00"
                        },
                        {
                            "resource_name": "Наплавляемая гидроизоляция",
                            "resource_kind": "material",
                            "quantity": null,
                            "unit": "м²",
                            "start_datetime": "2024-08-05T00:00:00",
                            "stop_datetime": "2024-08-15T00:00:00"
                        },
                        {
                            "resource_name": "Газовая горелка",
                            "resource_kind": "machinery",
                            "quantity": 2.0,
                            "unit": "маш.",
                            "start_datetime": "2024-08-05T00:00:00",
                            "stop_datetime": "2024-08-15T00:00:00"
                        }
                    ]
                },
                {
                    "name": "Контроль качества и устранение дефектов",
                    "unit": "%",
                    "volume": null,
                    "measure_multiplier": null,
                    "sequence_order": 3,
                    "start_datetime": "2024-08-15T00:00:00",
                    "stop_datetime": "2024-08-20T00:00:00",
                    "allocations": [
                        {
                            "resource_name": "Инженер ПТО",
                            "resource_kind": "labor",
                            "quantity": 1.0,
                            "unit": "чел.",
                            "start_datetime": "2024-08-15T00:00:00",
                            "stop_datetime": "2024-08-20T00:00:00"
                        },
                        {
                            "resource_name": "Мастер",
                            "resource_kind": "labor",
                            "quantity": 1.0,
                            "unit": "чел.",
                            "start_datetime": "2024-08-15T00:00:00",
                            "stop_datetime": "2024-08-20T00:00:00"
                        },
                        {
                            "resource_name": "Измерительный инструмент",
                            "resource_kind": "machinery",
                            "quantity": 1.0,
                            "unit": "компл.",
                            "start_datetime": "2024-08-15T00:00:00",
                            "stop_datetime": "2024-08-20T00:00:00"
                        }
                    ]
                }
            ]
        }
"""


def test_recalculating():
    """Recalculate only tasks for which a geometry metric is known."""
    ppr_manager = PPRManager()
    site_context = ObjectProfile(
        site_length_m=100, site_width_m=80, building_length_m=60, building_width_m=40, floors=10, pit_depth_m=7
    )

    job = ppr_manager.dict_to_job(json.loads(JOB_EXAMPLE))
    r_job = recalculate_job(job, site_context)

    assert r_job.tasks[0] != job.tasks[0]  # The task has a norm and can be recalculated.
    assert r_job.tasks[1] == job.tasks[1]  # The task has no norm and remains unchanged.
    assert r_job.tasks[2] == job.tasks[2]  # The task has no norm and remains unchanged.


def test_recalculating_falls_back_to_standard_without_a_metric_match():
    """Unmatched operations report the GESN per-unit rate instead of a false zero.

    quantity=0 would falsely imply an operation needs no machinery at all.
    standard is a real per-unit norm from the source catalogue, so it is a
    truthful lower-anchor prediction even without volume scaling.
    """
    job = Job(
        name="Устройство свайного фундамента",
        tasks=[
            Task(
                name="Забивка свай железобетонных",
                unit=Units.PCS,
                allocations=[
                    Allocation(
                        resource_name="Копровая установка",
                        resource_kind=ResourceKind.MACHINERY,
                        quantity=0,
                        standard=1.2,
                        unit=Units.MACH_HOUR,
                    ),
                ],
            )
        ],
    )

    r_job = recalculate_job(job, ObjectProfile())

    assert r_job.tasks[0].allocations[0].quantity == 1.2


def test_recalculation_keeps_only_overridden_machinery_class() -> None:
    """One edited machinery class stays intact across matched and unmatched tasks."""
    job = Job(
        name="Земляные работы",
        tasks=[
            Task(
                name="Разработка грунта",
                unit=Units.M3,
                volume=10,
                allocations=[
                    Allocation(resource_name="Экскаватор", resource_kind=ResourceKind.MACHINERY,
                               quantity=999, standard=2, unit=Units.MACH_HOUR),
                    Allocation(resource_name="Экскаватор", resource_kind=ResourceKind.MACHINERY,
                               quantity=3, standard=1, unit=Units.MACH_HOUR),
                    Allocation(resource_name="Бульдозер", resource_kind=ResourceKind.MACHINERY,
                               quantity=4, standard=3, unit=Units.MACH_HOUR),
                ],
            ),
            Task(
                name="Неизвестная операция",
                unit=Units.M3,
                allocations=[
                    Allocation(resource_name="Экскаватор", resource_kind=ResourceKind.MACHINERY,
                               quantity=55, standard=5, unit=Units.MACH_HOUR),
                ],
            ),
        ],
    )

    updated = recalculate_job(job, ObjectProfile(), frozenset({"excavator"}))

    assert [a.quantity for a in updated.tasks[0].allocations[:2]] == [999, 3]
    assert updated.tasks[0].allocations[2].quantity != 4
    assert updated.tasks[1].allocations[0].quantity == 55
    assert job.tasks[0].allocations[0].quantity == 999


def test_idempotency():
    """Retain original normative ratios through repeated profile recalculation."""
    ppr_manager = PPRManager()
    site_context1 = ObjectProfile(
        site_length_m=100, site_width_m=80, building_length_m=60, building_width_m=40, floors=10, pit_depth_m=7
    )

    site_context2 = ObjectProfile(
        site_length_m=200, site_width_m=160, building_length_m=120, building_width_m=80, floors=20, pit_depth_m=14
    )

    def rough_comparison(val1: float|int|None, val2: float|int|None):
        if val1 == val2:
            return True
        return abs(val1 - val2) < 1e-3

    job = ppr_manager.dict_to_job(json.loads(JOB_EXAMPLE))
    r1_job = recalculate_job(job, site_context1)
    r2_job = recalculate_job(r1_job, site_context2)
    r3_job = recalculate_job(r2_job, site_context1)

    task_1 = r1_job.tasks[0]
    task_2 = r3_job.tasks[0]

    assert rough_comparison(task_1.volume, task_2.volume)
    assert task_1.measure_multiplier == task_2.measure_multiplier
    assert rough_comparison(task_1.allocations[0].quantity, task_2.allocations[0].quantity)
    assert rough_comparison(task_1.allocations[1].quantity, task_2.allocations[1].quantity)
    assert rough_comparison(task_1.allocations[2].quantity, task_2.allocations[2].quantity)
