"""Tests for the SQLite control point storage API."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from pathlib import Path

import pytest

from control_point.storage import (
    ControlPointStorage,
    FactDetectionInput,
    OperationKind,
    OperationStatus,
    SourceAssetKind,
    WorkingHours,
)

PROJECT_ADDRESS = "1 Construction Street"


@pytest.fixture
def storage(tmp_path: Path) -> ControlPointStorage:
    """Create isolated storage backed by a temporary SQLite file."""
    return ControlPointStorage(tmp_path / "control-point.sqlite3")


def test_project_round_trip_and_update(storage: ControlPointStorage) -> None:
    """Persist project metadata, JSON context, and working hours through the public API."""
    project = storage.create_project(
        "Construction site",
        PROJECT_ADDRESS,
        WorkingHours(time(8), time(17, 30)),
        '{"access_restriction": "Important"}',
    )

    updated = storage.update_project(
        project.id,
        name="Updated site",
        address="2 Updated Street",
        context_json='{"access_restriction": "Updated"}',
    )

    assert updated.name == "Updated site"
    assert updated.address == "2 Updated Street"
    assert updated.working_hours == WorkingHours(time(8), time(17, 30))
    assert updated.timezone == "Europe/Moscow"
    assert updated.context_json == '{"access_restriction": "Updated"}'
    assert updated.created_at == project.created_at
    assert storage.get_project(project.id) == updated


def test_project_rejects_invalid_required_metadata(storage: ControlPointStorage) -> None:
    """Reject an empty address and malformed structured context before persistence."""
    with pytest.raises(ValueError, match="address"):
        storage.create_project("Construction site", "   ")
    with pytest.raises(ValueError, match="context_json"):
        storage.create_project("Construction site", PROJECT_ADDRESS, context_json="not json")
    with pytest.raises(ValueError, match="timezone"):
        storage.create_project("Construction site", PROJECT_ADDRESS, timezone="not/a-timezone")


def test_project_persists_a_custom_iana_timezone(storage: ControlPointStorage) -> None:
    """Persist a validated IANA timezone without changing the positional API contract."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS, timezone="Asia/Kathmandu")

    assert project.timezone == "Asia/Kathmandu"
    assert project.created_at.tzinfo == UTC
    assert storage.get_project(project.id) == project


def test_context_images_store_and_return_blob_content(storage: ControlPointStorage) -> None:
    """Store context images as SQLite BLOB values."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    image = storage.add_context_image(project.id, b"image-data", "image/jpeg")

    assert storage.get_context_image(image.id) == image
    assert storage.list_context_images(project.id) == [image]


def test_stage_equipment_hours_are_upserted_and_must_be_positive(storage: ControlPointStorage) -> None:
    """Keep one positive machine-hour value per stage and equipment type."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    stage = storage.create_stage(project.id, "Excavation", date(2024, 3, 1), date(2024, 3, 20))

    storage.set_stage_equipment_hours(stage.id, "excavator", 12.5)
    updated = storage.set_stage_equipment_hours(stage.id, "excavator", 15.0)

    assert storage.list_stage_equipment_hours(stage.id) == [updated]
    with pytest.raises(ValueError, match="greater than zero"):
        storage.set_stage_equipment_hours(stage.id, "dump_truck", 0)


def test_profile_update_reapplies_manual_equipment_override(storage: ControlPointStorage) -> None:
    """Keep a manually entered machine-hour value when profile recalculation rebuilds stages."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    storage.create_project_document_with_stages(
        project.id,
        "Initial PPR",
        "partial",
        "[]",
        [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 8.0})],
    )
    original_stage = storage.list_stages(project.id)[0]
    storage.set_stage_equipment_hours(original_stage.id, "excavator", 15.0)
    storage.set_stage_equipment_override(original_stage.id, "excavator", 15.0)

    storage.update_project_profile(
        project.id,
        '{"building_length_m": 100}',
        lambda jobs, context_json, document_type, frozen_equipment: (
            jobs,
            [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 30.0})],
        ),
    )

    rebuilt_stage = storage.list_stages(project.id)[0]
    assert storage.list_stage_equipment_hours(rebuilt_stage.id)[0].machine_hours == 15.0


def test_profile_update_scopes_manual_hours_by_stage_key(storage: ControlPointStorage) -> None:
    """Apply a manual value only to the stage matching its stable identity."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    drafts = [
        ("earthworks-1", "Earthworks", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 8.0}),
        ("earthworks-2", "Earthworks", date(2024, 4, 1), date(2024, 4, 2), {"excavator": 9.0}),
    ]
    storage.create_project_document_with_stages(project.id, "Initial PPR", "partial", "[]", drafts)
    first_stage = next(s for s in storage.list_stages(project.id) if s.stage_key == "earthworks-1")
    storage.set_stage_equipment_hours(first_stage.id, "excavator", 15.0)
    storage.set_stage_equipment_override(first_stage.id, "excavator", 15.0)

    storage.update_project_profile(
        project.id,
        '{"building_length_m": 100}',
        lambda jobs, context_json, document_type, frozen_equipment: (
            jobs,
            [
                ("earthworks-1", "Earthworks", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 30.0}),
                ("earthworks-2", "Earthworks", date(2024, 4, 1), date(2024, 4, 2), {"excavator": 40.0}),
            ],
        ),
    )

    hours_by_key = {
        stage.stage_key: storage.list_stage_equipment_hours(stage.id)[0].machine_hours
        for stage in storage.list_stages(project.id)
    }
    assert hours_by_key == {"earthworks-1": 15.0, "earthworks-2": 40.0}


def test_profile_update_retains_edited_stage_structure_and_regenerates_untouched_equipment(
    storage: ControlPointStorage,
) -> None:
    """Keep manually edited dates while refreshing equipment that was not manually changed."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    storage.create_project_document_with_stages(
        project.id,
        "Initial PPR",
        "partial",
        "[]",
        [("earthworks-job", "Earthworks", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 8.0})],
    )
    stage = storage.list_stages(project.id)[0]
    storage.update_stage(
        stage.id,
        name="Adjusted earthworks",
        planned_start_date=date(2024, 3, 5),
        planned_end_date=date(2024, 3, 6),
    )

    storage.update_project_profile(
        project.id,
        '{"building_length_m": 100}',
        lambda jobs, context_json, document_type, frozen_equipment: (
            jobs,
            [("earthworks-job", "Earthworks", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 30.0})],
        ),
    )

    rebuilt_stage = storage.list_stages(project.id)[0]
    assert (rebuilt_stage.name, rebuilt_stage.planned_start_date, rebuilt_stage.planned_end_date) == (
        "Earthworks",
        date(2024, 3, 1),
        date(2024, 3, 2),
    )
    assert storage.list_stage_equipment_hours(rebuilt_stage.id)[0].machine_hours == 30.0


def test_profile_update_retains_manually_added_stage_and_equipment(storage: ControlPointStorage) -> None:
    """Keep user-created stages and equipment while replacing the generated baseline."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    storage.create_project_document_with_stages(
        project.id,
        "Initial PPR",
        "partial",
        "[]",
        [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 8.0})],
    )
    generated_stage = storage.list_stages(project.id)[0]
    storage.set_stage_equipment_hours(generated_stage.id, "dump truck", 10.0)
    manual_stage = storage.create_stage(project.id, "Manual stage", date(2024, 4, 1), date(2024, 4, 2))
    storage.set_stage_equipment_hours(manual_stage.id, "crane", 12.0)

    storage.update_project_profile(
        project.id,
        '{"building_length_m": 100}',
        lambda jobs, context_json, document_type, frozen_equipment: (
            jobs,
            [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 30.0})],
        ),
    )

    stages = {stage.name: stage for stage in storage.list_stages(project.id)}
    generated_equipment = {
        item.equipment_name: item.machine_hours for item in storage.list_stage_equipment_hours(stages["Excavation"].id)
    }
    assert generated_equipment == {
        "dump truck": 10.0,
        "excavator": 30.0,
    }
    assert storage.list_stage_equipment_hours(stages["Manual stage"].id)[0].machine_hours == 12.0


def test_profile_update_keeps_generated_stage_and_equipment_deleted(storage: ControlPointStorage) -> None:
    """Do not restore generated entities that the user deliberately removed."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    storage.create_project_document_with_stages(
        project.id,
        "Initial PPR",
        "partial",
        "[]",
        [
            (
                "excavation-job",
                "Excavation",
                date(2024, 3, 1),
                date(2024, 3, 2),
                {"excavator": 8.0, "dump truck": 10.0},
            ),
            ("foundation-job", "Foundation", date(2024, 3, 3), date(2024, 3, 4), {"crane": 4.0}),
        ],
    )
    stages = {stage.name: stage for stage in storage.list_stages(project.id)}
    storage.delete_stage_equipment_hours(stages["Excavation"].id, "dump truck")
    storage.delete_stage(stages["Foundation"].id)

    storage.update_project_profile(
        project.id,
        '{"building_length_m": 100}',
        lambda jobs, context_json, document_type, frozen_equipment: (
            jobs,
            [
                (
                    "excavation-job",
                    "Excavation",
                    date(2024, 3, 1),
                    date(2024, 3, 2),
                    {"excavator": 30.0, "dump truck": 40.0},
                ),
                ("foundation-job", "Foundation", date(2024, 3, 3), date(2024, 3, 4), {"crane": 20.0}),
            ],
        ),
    )

    rebuilt_stages = {stage.name: stage for stage in storage.list_stages(project.id)}
    assert set(rebuilt_stages) == {"Excavation"}
    assert storage.list_stage_equipment_hours(rebuilt_stages["Excavation"].id)[0].equipment_name == "excavator"


def test_project_document_rebuilds_derived_stages(storage: ControlPointStorage) -> None:
    """Keep the document and its derived stage baseline synchronized atomically."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    initial_drafts = [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 8.0})]

    document = storage.create_project_document_with_stages(
        project.id,
        "Initial PPR",
        "partial",
        "[]",
        initial_drafts,
    )
    assert storage.has_project_document(project.id)
    assert storage.get_project_document(project.id) == document

    updated = storage.update_project_document_with_stages(
        project.id,
        "[{}]",
        [("foundation-job", "Foundation", date(2024, 3, 3), date(2024, 3, 4), {"crane": 4.0})],
    )

    assert updated is not None
    assert updated.jobs == "[{}]"
    assert [stage.name for stage in storage.list_stages(project.id)] == ["Foundation"]
    assert storage.list_stage_equipment_hours(storage.list_stages(project.id)[0].id)[0].equipment_name == "crane"


def test_document_update_preserves_manually_edited_machine_hours(storage: ControlPointStorage) -> None:
    """Keep a hand-edited allocation quantity across a document save that recomputes other stages."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    storage.create_project_document_with_stages(
        project.id,
        "Initial PPR",
        "partial",
        "[]",
        [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 8.0})],
    )

    storage.update_project_document_with_stages(
        project.id,
        "[]",
        [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 25.0})],
    )

    edited_stage = storage.list_stages(project.id)[0]
    assert storage.list_stage_equipment_hours(edited_stage.id)[0].machine_hours == 25.0

    storage.update_project_profile(
        project.id,
        '{"building_length_m": 100}',
        lambda jobs, context_json, document_type, frozen_equipment: (
            jobs,
            [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 60.0})],
        ),
    )

    rebuilt_stage = storage.list_stages(project.id)[0]
    assert storage.list_stage_equipment_hours(rebuilt_stage.id)[0].machine_hours == 25.0


def test_document_update_does_not_freeze_untouched_or_new_equipment(storage: ControlPointStorage) -> None:
    """Only materially changed equipment hours become overrides on a document save."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    storage.create_project_document_with_stages(
        project.id,
        "Initial PPR",
        "partial",
        "[]",
        [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 8.0})],
    )

    storage.update_project_document_with_stages(
        project.id,
        "[]",
        [
            (
                "excavation-job",
                "Excavation",
                date(2024, 3, 1),
                date(2024, 3, 2),
                {"excavator": 8.0, "dump truck": 5.0},
            )
        ],
    )

    storage.update_project_profile(
        project.id,
        '{"building_length_m": 100}',
        lambda jobs, context_json, document_type, frozen_equipment: (
            jobs,
            [
                (
                    "excavation-job",
                    "Excavation",
                    date(2024, 3, 1),
                    date(2024, 3, 2),
                    {"excavator": 99.0, "dump truck": 77.0},
                )
            ],
        ),
    )

    rebuilt_stage = storage.list_stages(project.id)[0]
    hours = {
        item.equipment_name: item.machine_hours for item in storage.list_stage_equipment_hours(rebuilt_stage.id)
    }
    assert hours == {"excavator": 99.0, "dump truck": 77.0}


def test_rename_and_machine_hour_edit_in_one_save_both_survive_recalculation(
    storage: ControlPointStorage,
) -> None:
    """Simultaneously renaming a stage and editing its hours in one save must not break overrides."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    storage.create_project_document_with_stages(
        project.id,
        "Initial PPR",
        "partial",
        "[]",
        [("excavation-job", "Excavation", date(2024, 3, 1), date(2024, 3, 2), {"excavator": 8.0})],
    )

    storage.update_project_document_with_stages(
        project.id,
        "[]",
        [("excavation-job", "Earthmoving works", date(2024, 3, 10), date(2024, 3, 12), {"excavator": 42.0})],
    )

    edited_stage = storage.list_stages(project.id)[0]
    assert edited_stage.name == "Earthmoving works"
    assert edited_stage.planned_start_date == date(2024, 3, 10)
    assert storage.list_stage_equipment_hours(edited_stage.id)[0].machine_hours == 42.0

    storage.update_project_profile(
        project.id,
        '{"building_length_m": 100}',
        lambda jobs, context_json, document_type, frozen_equipment: (
            jobs,
            [("excavation-job", "Earthmoving works", date(2024, 3, 10), date(2024, 3, 12), {"excavator": 100.0})],
        ),
    )

    rebuilt_stage = storage.list_stages(project.id)[0]
    assert storage.list_stage_equipment_hours(rebuilt_stage.id)[0].machine_hours == 42.0


def test_update_stage_validates_resulting_date_interval(storage: ControlPointStorage) -> None:
    """Reject an update that would reverse a stage date interval."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    stage = storage.create_stage(project.id, "Excavation", date(2024, 3, 1), date(2024, 3, 20))

    with pytest.raises(ValueError, match="must not be later"):
        storage.update_stage(stage.id, planned_start_date=date(2024, 3, 21))


def test_fact_is_immutable_and_keeps_image_and_detections(storage: ControlPointStorage) -> None:
    """Atomically persist a fact image and its immutable detection snapshot."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    captured_at = datetime(2024, 3, 20, 12, 30, tzinfo=UTC)
    fact = storage.create_fact(
        project.id,
        captured_at,
        b"fact-image",
        "image/png",
        [FactDetectionInput("excavator", (1.0, 2.0, 30.0, 40.0))],
    )

    stored = storage.get_fact(fact.id)

    assert stored.fact == fact
    assert stored.image.content == b"fact-image"
    assert stored.image.media_type == "image/png"
    assert [(item.equipment_name, item.bbox) for item in stored.detections] == [("excavator", (1.0, 2.0, 30.0, 40.0))]


def test_fact_on_stage_end_date_is_returned_for_stage(storage: ControlPointStorage) -> None:
    """Treat both planned stage boundaries as inclusive calendar dates."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    stage = storage.create_stage(project.id, "Excavation", date(2024, 3, 1), date(2024, 3, 20))
    fact = storage.create_fact(
        project.id,
        datetime(2024, 3, 20, 23, 59, tzinfo=UTC),
        b"fact-image",
        "image/jpeg",
        [],
    )

    assert [item.fact for item in storage.list_facts_for_stage(stage.id)] == [fact]


def test_deleting_fact_cascades_to_detections(storage: ControlPointStorage) -> None:
    """Remove detection rows together with their immutable parent fact."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    fact = storage.create_fact(
        project.id,
        datetime(2024, 3, 20, 12, tzinfo=UTC),
        b"fact-image",
        "image/jpeg",
        [FactDetectionInput("excavator", (1.0, 2.0, 30.0, 40.0))],
    )

    storage.delete_fact(fact.id)

    with pytest.raises(KeyError, match="fact"):
        storage.get_fact(fact.id)
    with pytest.raises(KeyError, match="fact"):
        storage.list_fact_detections(fact.id)


def test_deleting_project_cascades_to_all_dependent_data(storage: ControlPointStorage) -> None:
    """Remove stages, BLOB content, facts, and detections with a project."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)
    image = storage.add_context_image(project.id, b"context-image", "image/jpeg")
    stage = storage.create_stage(project.id, "Excavation", date(2024, 3, 1), date(2024, 3, 20))
    storage.set_stage_equipment_hours(stage.id, "excavator", 8.0)
    fact = storage.create_fact(
        project.id,
        datetime(2024, 3, 20, 12, tzinfo=UTC),
        b"fact-image",
        "image/jpeg",
        [],
    )

    storage.delete_project(project.id)

    callbacks = (
        lambda: storage.get_context_image(image.id),
        lambda: storage.get_stage(stage.id),
        lambda: storage.get_fact(fact.id),
    )
    for callback in callbacks:
        with pytest.raises(KeyError):
            callback()


def test_fact_creation_rejects_naive_timestamp_and_invalid_bbox(storage: ControlPointStorage) -> None:
    """Reject invalid fact data before any partial storage occurs."""
    project = storage.create_project("Construction site", PROJECT_ADDRESS)

    with pytest.raises(ValueError, match="timezone-aware"):
        storage.create_fact(project.id, datetime(2024, 3, 20, 12), b"image", "image/jpeg", [])
    with pytest.raises(ValueError, match="minimum coordinates"):
        storage.create_fact(
            project.id,
            datetime(2024, 3, 20, 12, tzinfo=UTC),
            b"image",
            "image/jpeg",
            [FactDetectionInput("excavator", (2.0, 2.0, 1.0, 3.0))],
        )


def test_source_assets_link_to_documents_and_operations_are_durable(storage: ControlPointStorage) -> None:
    """Original inputs and workflow statuses survive independently of generated PPR data."""
    project = storage.create_project("Asset project", "Address")
    document = storage.create_project_document_with_stages(
        project.id,
        "PPR",
        "partial",
        "[]",
        [],
    )
    asset = storage.create_source_asset(
        project.id,
        kind=SourceAssetKind.CALENDAR,
        filename="calendar.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        content=b"calendar",
    )
    linked = storage.attach_source_assets_to_document(project.id, document.id, [asset.id])
    operation = storage.create_project_operation(project.id, kind=OperationKind.DOCUMENT_INITIALIZATION)
    completed = storage.update_project_operation(
        operation.id,
        status=OperationStatus.SUCCEEDED,
        message="Generated",
        document_id=document.id,
    )

    assert linked[0].document_id == document.id
    stored = storage.get_source_asset(asset.id)
    assert stored.asset.filename == "calendar.xlsx"
    assert stored.content == b"calendar"
    assert completed.status is OperationStatus.SUCCEEDED
    assert completed.document_id == document.id
    assert completed.started_at is None
    assert completed.finished_at is not None
    assert storage.list_project_operations(project.id) == [completed]
    assert storage.list_facts(project.id) == []
