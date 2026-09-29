from datetime import date
from sqlite3 import IntegrityError

from control_point.storage.database import Database
from control_point.storage.models import (
    ProjectStage,
    StageEquipmentHours,
    StageWithEquipmentHours,
)


def _row_to_stage(row) -> ProjectStage:
    return ProjectStage(
        id=row["id"],
        project_id=row["project_id"],
        name=row["name"],
        planned_start_date=date.fromisoformat(row["planned_start_date"]),
        planned_end_date=date.fromisoformat(row["planned_end_date"]),
    )


def _row_to_equipment(row) -> StageEquipmentHours:
    return StageEquipmentHours(
        stage_id=row["stage_id"],
        equipment_name=row["equipment_name"],
        machine_hours=row["machine_hours"],
    )


class StageService:

    @staticmethod
    def list_stages(db: Database, project_id: int) -> list[ProjectStage]:
        with db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM project_stages WHERE project_id = ? ORDER BY planned_start_date",
                (project_id,),
            ).fetchall()
        return [_row_to_stage(r) for r in rows]

    @staticmethod
    def get_stage_with_equipment(
        db: Database, stage_id: int
    ) -> StageWithEquipmentHours | None:
        with db.connection() as conn:
            stage_row = conn.execute(
                "SELECT * FROM project_stages WHERE id = ?", (stage_id,)
            ).fetchone()
            if not stage_row:
                return None
            equipment_rows = conn.execute(
                "SELECT * FROM stage_equipment_hours WHERE stage_id = ?",
                (stage_id,),
            ).fetchall()
        return StageWithEquipmentHours(
            stage=_row_to_stage(stage_row),
            equipment_hours=[_row_to_equipment(r) for r in equipment_rows],
        )

    @staticmethod
    def list_equipment(db: Database, stage_id: int) -> list[StageEquipmentHours]:
        with db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM stage_equipment_hours WHERE stage_id = ?",
                (stage_id,),
            ).fetchall()
        return [_row_to_equipment(r) for r in rows]


    @staticmethod
    def replace_stages_for_project(
        conn,
        project_id: int,
        drafts: list[tuple[str, date, date, dict[str, float]]],
    ) -> None:
        conn.execute(
            "DELETE FROM project_stages WHERE project_id = ?",
            (project_id,),
        )
        for name, start, end, equipment_hours in drafts:
            cursor = conn.execute(
                """
                INSERT INTO project_stages
                    (project_id, name, planned_start_date, planned_end_date)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, name, start.isoformat(), end.isoformat()),
            )
            stage_id = cursor.lastrowid
            for eq_name, hours in equipment_hours.items():
                conn.execute(
                    """
                    INSERT INTO stage_equipment_hours
                        (stage_id, equipment_name, machine_hours)
                    VALUES (?, ?, ?)
                    """,
                    (stage_id, eq_name, hours),
                )

    @staticmethod
    def update_stage(
        db: Database,
        stage_id: int,
        *,
        name: str | None = None,
        planned_start_date: date | None = None,
        planned_end_date: date | None = None,
    ) -> ProjectStage | None:
        sets, values = [], []
        if name is not None:
            sets.append("name = ?")
            values.append(name)
        if planned_start_date is not None:
            sets.append("planned_start_date = ?")
            values.append(planned_start_date.isoformat())
        if planned_end_date is not None:
            sets.append("planned_end_date = ?")
            values.append(planned_end_date.isoformat())

        with db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM project_stages WHERE id = ?", (stage_id,)
            ).fetchone()
            if not row:
                return None

            if sets:
                values.append(stage_id)
                sql = f"UPDATE project_stages SET {', '.join(sets)} WHERE id = ?"
                try:
                    conn.execute(sql, values)
                except IntegrityError:
                    return None

                row = conn.execute(
                    "SELECT * FROM project_stages WHERE id = ?", (stage_id,)
                ).fetchone()

            return _row_to_stage(row)

    @staticmethod
    def update_equipment(
        db: Database,
        stage_id: int,
        equipment_name: str,
        *,
        machine_hours: float | None = None,
        new_equipment_name: str | None = None,
    ) -> StageEquipmentHours | None:
        sets, values = [], []
        if machine_hours is not None:
            sets.append("machine_hours = ?")
            values.append(machine_hours)
        if new_equipment_name is not None:
            sets.append("equipment_name = ?")
            values.append(new_equipment_name)

        with db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM stage_equipment_hours WHERE stage_id = ? AND equipment_name = ?",
                (stage_id, equipment_name),
            ).fetchone()
            if not row:
                return None

            if sets:
                values.extend([stage_id, equipment_name])
                sql = (
                    "UPDATE stage_equipment_hours SET "
                    + ", ".join(sets)
                    + " WHERE stage_id = ? AND equipment_name = ?"
                )
                try:
                    conn.execute(sql, values)
                except IntegrityError:
                    return None

                target_name = new_equipment_name or equipment_name
                row = conn.execute(
                    "SELECT * FROM stage_equipment_hours WHERE stage_id = ? AND equipment_name = ?",
                    (stage_id, target_name),
                ).fetchone()

            return _row_to_equipment(row)