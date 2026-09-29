"""Public API composition and route-contract smoke tests."""

from pathlib import Path

from fastapi.testclient import TestClient

from control_point.analytics import AnalyticsDashboard
from control_point.analytics.presentation import ProjectStatusDTO
from control_point.api import create_app
from control_point.api.routers import project as project_router_module
from control_point.application.documents import InvalidDocumentInputError
from control_point.main import app


def test_api_factory_exposes_project_routes() -> None:
    """The standalone API runtime exposes the documented project collection."""
    client = TestClient(create_app())

    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/api/projects/" in response.json()["paths"]
    assert "/api/projects/{project_id}/analytics" in response.json()["paths"]


def test_composed_runtime_serves_the_browser_entry_page() -> None:
    """The optional web interface is mounted by the top-level runtime only."""
    client = TestClient(app)

    response = client.get("/")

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
