"""Public API composition and route-contract smoke tests."""

from fastapi.testclient import TestClient

from control_point.api import create_app
from control_point.main import app


def test_api_factory_exposes_project_routes() -> None:
    """The standalone API runtime exposes the documented project collection."""
    client = TestClient(create_app())

    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/api/projects/" in response.json()["paths"]


def test_composed_runtime_serves_the_browser_entry_page() -> None:
    """The optional web interface is mounted by the top-level runtime only."""
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
