"""Stage and equipment application workflows."""

from __future__ import annotations

from functools import lru_cache

from control_point.storage import ControlPointStorage, ProjectStage, StageEquipmentHours


@lru_cache(maxsize=1)
def _storage() -> ControlPointStorage:
    """Return the process-wide storage instance."""
    return ControlPointStorage()


class StageService:
    """Provide stage and equipment persistence operations."""

    # ---------- read ----------

    @staticmethod
    def list_stages(project_id: int) -> list[ProjectStage]:
        """List every stage belonging to a project."""
        return _storage().list_stages(project_id)

    @staticmethod
    def list_equipment(stage_id: int) -> list[StageEquipmentHours]:
        """List planned equipment requirements for a stage."""
        return _storage().list_stage_equipment_hours(stage_id)

    @staticmethod
    def get_stage(stage_id: int) -> ProjectStage | None:
        """Return a stage or ``None`` when it does not exist."""
        try:
            return _storage().get_stage(stage_id)
        except KeyError:
            return None

    # ---------- write ----------

    @staticmethod
    def update_stage(
        stage_id: int,
        *,
        name: str | None = None,
        planned_start_date=None,
        planned_end_date=None,
    ) -> ProjectStage | None:
        """Update selected stage values or return ``None`` for invalid input."""
        try:
            return _storage().update_stage(
                stage_id,
                name=name,
                planned_start_date=planned_start_date,
                planned_end_date=planned_end_date,
            )
        except (KeyError, ValueError):
            return None

    @staticmethod
    def update_equipment(
        stage_id: int,
        equipment_name: str,
        *,
        machine_hours: float | None = None,
        new_equipment_name: str | None = None,
    ) -> StageEquipmentHours | None:
        """Update equipment hours and optionally rename its stored record.

        A rename replaces the old record. ``None`` indicates a missing source
        record or a collision with an existing target name.
        """
        storage = _storage()
        try:
            current = storage.get_stage_equipment_hours(stage_id, equipment_name)
        except KeyError:
            return None

        target_name = new_equipment_name or equipment_name
        target_hours = machine_hours if machine_hours is not None else current.machine_hours

        if target_name == equipment_name:
            updated = storage.set_stage_equipment_hours(stage_id, equipment_name, target_hours)
            if machine_hours is not None:
                storage.set_stage_equipment_override(stage_id, equipment_name, target_hours)
            return updated

        # Renaming replaces the existing record.
        try:
            storage.delete_stage_equipment_hours(stage_id, equipment_name)
        except KeyError:
            return None
        try:
            updated = storage.set_stage_equipment_hours(stage_id, target_name, target_hours)
        except ValueError:
            # Restore the original record when the replacement collides.
            storage.set_stage_equipment_hours(stage_id, equipment_name, current.machine_hours)
            return None
        if machine_hours is not None:
            storage.set_stage_equipment_override(stage_id, target_name, target_hours)
        return updated
