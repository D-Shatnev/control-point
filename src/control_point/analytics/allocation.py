"""Allocation of confirmed machine hours to active baseline stages."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from math import isclose

from control_point.analytics.calendar import WorkingCalendarCalculation
from control_point.analytics.models import (
    ActiveStagesPatch,
    AllocationPatch,
    AnalyticsTimeline,
    BaselineStage,
    UnplannedResource,
    UnplannedResourceReason,
    WorkingCalendarPatch,
)
from control_point.equipment import EquipmentClass


class ResourceAllocation:
    """Allocate each resource chronologically by remaining class-specific demand."""

    def calculate(
        self,
        timeline: AnalyticsTimeline,
        active_stages: ActiveStagesPatch,
        calendar: WorkingCalendarPatch,
    ) -> AllocationPatch:
        """Return allocations, resolving ties equally and capping by remaining demand."""
        stages_by_id = {stage.id: stage for stage in timeline.baseline_stages}
        allocated: defaultdict[int | str, dict[EquipmentClass, float]] = defaultdict(dict)
        unplanned_resources: list[UnplannedResource] = []

        for hour in timeline.hours:
            active_stage_ids = active_stages.active_stage_ids_by_hour[hour.starts_at]
            for equipment_class, machine_hours in hour.confirmed_machine_hours.items():
                if calendar.working_hours_by_hour[hour.starts_at] <= 0:
                    unplanned_resources.append(
                        UnplannedResource(
                            hour.starts_at,
                            equipment_class,
                            machine_hours,
                            UnplannedResourceReason.OFF_SHIFT_ACTIVITY,
                        )
                    )
                    continue
                candidates = [
                    stage_id
                    for stage_id in active_stage_ids
                    if self._remaining_hours(stages_by_id[stage_id], allocated, equipment_class) > 0
                ]
                if not candidates:
                    unplanned_resources.append(
                        UnplannedResource(hour.starts_at, equipment_class, machine_hours)
                    )
                else:
                    remaining_resource = self._allocate_by_risk(
                        timeline,
                        hour.starts_at,
                        hour.ends_at,
                        equipment_class,
                        machine_hours,
                        candidates,
                        stages_by_id,
                        allocated,
                    )
                    if remaining_resource > 0:
                        unplanned_resources.append(
                            UnplannedResource(hour.starts_at, equipment_class, remaining_resource)
                        )

        return AllocationPatch(
            allocated_machine_hours_by_stage=allocated,
            unplanned_resources=tuple(unplanned_resources),
        )

    @staticmethod
    def _remaining_hours(
        stage: BaselineStage,
        allocated: dict[int | str, dict[EquipmentClass, float]],
        equipment_class: EquipmentClass,
    ) -> float:
        """Return uncapped demand for an equipment class in a stage."""
        planned_hours = next(
            (
                requirement.planned_hours
                for requirement in stage.resource_requirements
                if requirement.equipment_class is equipment_class
            ),
            0.0,
        )
        return max(planned_hours - allocated[stage.id].get(equipment_class, 0.0), 0.0)

    def _allocate_by_risk(
        self,
        timeline: AnalyticsTimeline,
        window_start: datetime,
        window_end: datetime,
        equipment_class: EquipmentClass,
        machine_hours: float,
        candidates: list[int | str],
        stages_by_id: dict[int | str, BaselineStage],
        allocated: defaultdict[int | str, dict[EquipmentClass, float]],
    ) -> float:
        """Allocate available hours to highest class-specific Nreq, sharing exact ties."""
        remaining_resource = machine_hours
        allocated_in_window: defaultdict[int | str, float] = defaultdict(float)
        eligible = candidates
        while remaining_resource > 0 and eligible:
            risks = {
                stage_id: self._resource_risk(
                    timeline,
                    window_start,
                    stages_by_id[stage_id],
                    allocated,
                    equipment_class,
                )
                for stage_id in eligible
            }
            highest_risk = max(risks.values())
            leaders = [
                stage_id for stage_id, risk in risks.items() if isclose(risk, highest_risk, rel_tol=1e-9, abs_tol=1e-12)
            ]
            share = remaining_resource / len(leaders)
            distributed = 0.0
            for stage_id in leaders:
                stage = stages_by_id[stage_id]
                allocation = min(
                    share,
                    self._remaining_hours(stage, allocated, equipment_class),
                    self._remaining_overlap_capacity(
                        stage,
                        timeline,
                        window_start,
                        window_end,
                        machine_hours,
                        allocated_in_window[stage_id],
                    ),
                )
                allocated[stage_id][equipment_class] = allocated[stage_id].get(equipment_class, 0.0) + allocation
                allocated_in_window[stage_id] += allocation
                distributed += allocation
            remaining_resource -= distributed
            eligible = [
                stage_id
                for stage_id in eligible
                if self._remaining_hours(stages_by_id[stage_id], allocated, equipment_class) > 0
                and self._remaining_overlap_capacity(
                    stages_by_id[stage_id],
                    timeline,
                    window_start,
                    window_end,
                    machine_hours,
                    allocated_in_window[stage_id],
                )
                > 0
            ]
        return remaining_resource

    @staticmethod
    def _remaining_overlap_capacity(
        stage: BaselineStage,
        timeline: AnalyticsTimeline,
        window_start: datetime,
        window_end: datetime,
        machine_hours: float,
        allocated_in_window: float,
    ) -> float:
        """Limit one stage to its physical share of the current hour bucket."""
        overlap_start = max(stage.starts_at, window_start)
        overlap_end = min(stage.deadline_at, window_end)
        working_overlap = WorkingCalendarCalculation.available_hours_between(
            timeline,
            overlap_start,
            overlap_end,
        )
        return max(machine_hours * working_overlap - allocated_in_window, 0.0)

    def _resource_risk(
        self,
        timeline: AnalyticsTimeline,
        window_start: datetime,
        stage: BaselineStage,
        allocated: defaultdict[int | str, dict[EquipmentClass, float]],
        equipment_class: EquipmentClass,
    ) -> float:
        """Return class-specific required speed at the beginning of a timeline hour."""
        remaining_hours = self._remaining_hours(stage, allocated, equipment_class)
        available_hours = WorkingCalendarCalculation.available_hours_between(
            timeline,
            max(window_start, stage.starts_at),
            stage.deadline_at,
        )
        return remaining_hours / available_hours if available_hours > 0 else 0.0
