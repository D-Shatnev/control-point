"""Public API composition and route-contract smoke tests."""

from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from control_point.analytics import AnalyticsDashboard
from control_point.analytics.presentation import ProjectStatusDTO
from control_point.api import create_app
from control_point.api.routers import project as project_router_module
from control_point.application.documents import InvalidDocumentInputError
from control_point.main import app
from control_point.storage import (
    Fact,
    FactDetection,
    FactWithDetections,
    OperationKind,
    OperationStatus,
    ProjectOperation,
    SourceAsset,
    SourceAssetKind,
    StoredImage,
    StoredSourceAsset,
)


def test_api_factory_exposes_project_routes() -> None:
    """The standalone API runtime exposes the documented project collection."""
    client = TestClient(create_app())

    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/api/projects/" in response.json()["paths"]
    assert "/api/projects/{project_id}/analytics" in response.json()["paths"]


def test_operational_health_and_readiness_endpoints(monkeypatch) -> None:
    """Orchestrators can distinguish a live process from ready persistence."""
    monkeypatch.setattr("control_point.api.app.ProjectService.list_projects", lambda: [])
    client = TestClient(create_app())

    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}


def test_readiness_reports_unavailable_persistence(monkeypatch) -> None:
    """Readiness is negative when the mandatory database cannot be reached."""
    def unavailable() -> list[object]:
        raise OSError("database unavailable")

    monkeypatch.setattr("control_point.api.app.ProjectService.list_projects", unavailable)

    response = TestClient(create_app()).get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Persistence is unavailable"}


def test_composed_runtime_serves_the_browser_entry_page() -> None:
    """The optional web interface is mounted by the top-level runtime only."""
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_composed_runtime_serves_a_project_page() -> None:
    """A path project identifier binds to the UI project page route."""
    response = TestClient(app).get("/site/1")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_analytics_endpoint_returns_a_dashboard(monkeypatch) -> None:
    """The dashboard can be read without submitting another analysis upload."""
    dashboard = AnalyticsDashboard(
        project_status=ProjectStatusDTO(
            total_progress_percent=None,
            global_health="untracked",
            current_stage_ids=(),
            last_observed_at=None,
            analytics_as_of=None,
        ),
        stages=(),
        project_alerts=(),
        unplanned_resources_log=(),
    )
    monkeypatch.setattr(project_router_module.ProjectService, "get_project", lambda _project_id: object())
    monkeypatch.setattr(project_router_module.AnalyticsService, "analyze", lambda _project_id: object())
    monkeypatch.setattr(project_router_module.AnalyticsPresenter, "present", lambda _self, _result: dashboard)

    response = TestClient(create_app()).get("/api/projects/123/analytics")

    assert response.status_code == 200
    assert response.json() == dashboard.to_dict()


def test_project_page_uses_live_dashboard_endpoint() -> None:
    """The browser client no longer carries a hard-coded analytics dashboard."""
    static_dir = Path(__file__).parents[1] / "src/control_point/web_interface/static/js"
    api_client = (static_dir / "api.js").read_text(encoding="utf-8")
    site_client = (static_dir / "site.js").read_text(encoding="utf-8")

    assert "getAnalytics(siteId)" in api_client
    assert "DEMO_DASHBOARD" not in site_client
    assert "await API.getAnalytics(siteId)" in site_client


def test_document_endpoint_returns_a_validation_error_from_the_application_workflow(monkeypatch) -> None:
    """Multipart validation errors retain their client-actionable HTTP status."""
    class RejectingWorkflow:
        """Emulate a rejected transport-independent document request."""

        async def initialize(self, *_args, **_kwargs):
            raise InvalidDocumentInputError("calendar_file must be a CSV file")

    monkeypatch.setattr(project_router_module, "ProjectDocumentWorkflow", RejectingWorkflow)

    response = TestClient(create_app()).post(
        "/api/projects/123/document",
        files={"calendar_file": ("calendar.xlsx", b"content", "application/vnd.ms-excel")},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "calendar_file must be a CSV file"}


def test_project_facts_endpoint_exposes_detections_and_media_trace(monkeypatch) -> None:
    """Stored facts are available to explain the dashboard's source observations."""
    captured_at = datetime(2026, 1, 1, 9, tzinfo=UTC)
    fact = FactWithDetections(
        fact=Fact(id=11, project_id=123, captured_at=captured_at),
        image=StoredImage(media_type="image/jpeg", content=b"image"),
        detections=[
            FactDetection(
                id=12,
                fact_id=11,
                equipment_name="excavator",
                bbox=(1.0, 2.0, 3.0, 4.0),
            )
        ],
    )
    monkeypatch.setattr(project_router_module.ProjectService, "get_project", lambda _project_id: object())
    monkeypatch.setattr(project_router_module.ProjectService, "list_facts", lambda _project_id: [fact.fact])
    monkeypatch.setattr(project_router_module.ProjectService, "get_project_fact", lambda *_ids: fact)
    monkeypatch.setattr(project_router_module.ProjectService, "get_project_fact_image", lambda *_ids: fact.image)
    client = TestClient(create_app())

    facts_response = client.get("/api/projects/123/facts")
    image_response = client.get("/api/projects/123/facts/11/image")

    assert facts_response.status_code == 200
    assert facts_response.json() == [
        {
            "id": 11,
            "project_id": 123,
            "captured_at": "2026-01-01T09:00:00Z",
            "detections": [
                {"id": 12, "equipment_name": "excavator", "bbox": [1.0, 2.0, 3.0, 4.0]},
            ],
            "image_url": "/api/projects/123/facts/11/image",
        }
    ]
    assert image_response.status_code == 200
    assert image_response.headers["content-type"] == "image/jpeg"
    assert image_response.content == b"image"


def test_source_assets_and_operations_are_available_for_document_traceability(monkeypatch) -> None:
    """A client can list, download, delete, and monitor durable workflow inputs."""
    created_at = datetime(2026, 1, 1, 9, tzinfo=UTC)
    asset = SourceAsset(
        id=21,
        project_id=123,
        document_id=5,
        kind=SourceAssetKind.CALENDAR,
        filename="calendar.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        created_at=created_at,
    )
    source = StoredSourceAsset(asset=asset, content=b"spreadsheet")
    operation = ProjectOperation(
        id=22,
        project_id=123,
        document_id=5,
        kind=OperationKind.DOCUMENT_INITIALIZATION,
        status=OperationStatus.SUCCEEDED,
        message="PPR document generated",
        created_at=created_at,
        started_at=created_at,
        finished_at=created_at,
    )
    monkeypatch.setattr(project_router_module.ProjectService, "list_source_assets", lambda _project_id: [asset])
    monkeypatch.setattr(project_router_module.ProjectService, "get_project_source_asset", lambda *_ids: source)
    monkeypatch.setattr(project_router_module.ProjectService, "delete_project_source_asset", lambda *_ids: True)
    monkeypatch.setattr(project_router_module.ProjectService, "list_operations", lambda _project_id: [operation])
    monkeypatch.setattr(project_router_module.ProjectService, "get_project_operation", lambda *_ids: operation)
    client = TestClient(create_app())

    list_response = client.get("/api/projects/123/source-assets")
    download_response = client.get("/api/projects/123/source-assets/21/download")
    delete_response = client.delete("/api/projects/123/source-assets/21")
    operations_response = client.get("/api/projects/123/operations")

    assert list_response.status_code == 200
    assert list_response.json()[0]["download_url"] == "/api/projects/123/source-assets/21/download"
    assert download_response.status_code == 200
    assert download_response.content == b"spreadsheet"
    assert download_response.headers["content-disposition"] == "attachment; filename*=UTF-8''calendar.xlsx"
    assert delete_response.status_code == 204
    assert operations_response.status_code == 200
    assert operations_response.json()[0]["status"] == "succeeded"
