"""Allocation of normative equipment hours to active baseline stages."""

from __future__ import annotations

from collections import defaultdict

from control_point.analytics.models import (
    ActiveStagesPatch,
    AllocationConflict,
    AllocationPatch,
    AnalyticsTimeline,
    UnplannedResource,
)
from control_point.equipment import EquipmentClass


class ResourceAllocation:
    """Allocate an hour's resource only when exactly one active stage needs it."""

    def calculate(
        self,
        timeline: AnalyticsTimeline,
        active_stages: ActiveStagesPatch,
    ) -> AllocationPatch:
        """Return allocations and preserve ambiguous or unplanned resources explicitly."""
        stages_by_id = {stage.id: stage for stage in timeline.baseline_stages}
        allocated: defaultdict[int | str, dict[EquipmentClass, float]] = defaultdict(dict)
        unplanned_resources: list[UnplannedResource] = []
        conflicts: list[AllocationConflict] = []

        for hour in timeline.hours:
            active_stage_ids = active_stages.active_stage_ids_by_hour[hour.starts_at]
            for equipment_class, machine_hours in hour.confirmed_machine_hours.items():
                candidates = tuple(
                    stage_id
                    for stage_id in active_stage_ids
                    if self._requires_equipment(stages_by_id[stage_id], equipment_class)
                )
                if len(candidates) == 1:
                    stage_id = candidates[0]
                    allocated[stage_id][equipment_class] = allocated[stage_id].get(equipment_class, 0.0) + machine_hours
                elif not candidates:
                    unplanned_resources.append(UnplannedResource(hour.starts_at, equipment_class, machine_hours))
                else:
                    conflicts.append(AllocationConflict(hour.starts_at, equipment_class, machine_hours, candidates))

        return AllocationPatch(
            allocated_machine_hours_by_stage=allocated,
            unplanned_resources=tuple(unplanned_resources),
            conflicts=tuple(conflicts),
        )

    @staticmethod
    def _requires_equipment(stage: object, equipment_class: EquipmentClass) -> bool:
        """Return whether a baseline stage has a requirement for an equipment class."""
        return any(requirement.equipment_class is equipment_class for requirement in stage.resource_requirements)
