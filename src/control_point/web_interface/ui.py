"""Optional browser UI mounted alongside the API runtime."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

STATIC_DIR = Path(__file__).parent / "static"


def mount_ui(app: FastAPI) -> None:
    """Mount static browser assets and page routes on an ASGI application."""
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        """Serve the browser entry page."""
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/site/{site_id}", include_in_schema=False)
    def site_page(_site_id: str) -> FileResponse:
        """Serve the project page for a browser-selected project."""
        return FileResponse(STATIC_DIR / "site.html")
