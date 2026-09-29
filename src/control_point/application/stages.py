"""Сервис этапов: обёртка над ControlPointStorage."""

from __future__ import annotations

from functools import lru_cache

from control_point.storage import ControlPointStorage, ProjectStage, StageEquipmentHours


@lru_cache(maxsize=1)
def _storage() -> ControlPointStorage:
    """Единственный экземпляр ControlPointStorage на процесс."""
    return ControlPointStorage()


class StageService:
    """Обёртка над ControlPointStorage для этапов и оборудования."""

    # ---------- чтение ----------

    @staticmethod
    def list_stages(project_id: int) -> list[ProjectStage]:
        return _storage().list_stages(project_id)

    @staticmethod
    def list_equipment(stage_id: int) -> list[StageEquipmentHours]:
        return _storage().list_stage_equipment_hours(stage_id)

    @staticmethod
    def get_stage(stage_id: int) -> ProjectStage | None:
        try:
            return _storage().get_stage(stage_id)
        except KeyError:
            return None

    # ---------- изменение ----------

    @staticmethod
    def update_stage(
        stage_id: int,
        *,
        name: str | None = None,
        planned_start_date=None,
        planned_end_date=None,
    ) -> ProjectStage | None:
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
        """Обновить machine_hours и/или переименовать оборудование.

        При переименовании: удаляет старую запись и создаёт новую.
        Возвращает None, если старая запись не найдена или коллизия имён.
        """
        storage = _storage()
        try:
            current = storage.get_stage_equipment_hours(stage_id, equipment_name)
        except KeyError:
            return None

        target_name = new_equipment_name or equipment_name
        target_hours = machine_hours if machine_hours is not None else current.machine_hours

        if target_name == equipment_name:
            return storage.set_stage_equipment_hours(stage_id, equipment_name, target_hours)

        # Переименование: удалить старую, создать новую.
        try:
            storage.delete_stage_equipment_hours(stage_id, equipment_name)
        except KeyError:
            return None
        try:
            return storage.set_stage_equipment_hours(stage_id, target_name, target_hours)
        except ValueError:
            # Откатить: вернуть старую запись
            storage.set_stage_equipment_hours(stage_id, equipment_name, current.machine_hours)
            return None