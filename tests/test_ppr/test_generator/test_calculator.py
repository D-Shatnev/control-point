"""Tests for geometry-driven normative quantity recalculation."""

import json

from control_point.ppr import PPRManager
from control_point.ppr.generator.calculator import recalculate_job
from control_point.ppr.generator.geometry import ObjectProfile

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
