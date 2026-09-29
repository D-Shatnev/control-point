"""FastAPI application factory for the public HTTP API."""

from fastapi import FastAPI, HTTPException

from control_point.api.routers import project_router
from control_point.application.projects import ProjectService


def create_app() -> FastAPI:
    """Create the API application without coupling it to a browser UI."""
    application = FastAPI(title="LCT — Site Control System")

    @application.get("/health", tags=["operations"])
    def health() -> dict[str, str]:
        """Report that this HTTP process can accept requests."""
        return {"status": "ok"}

    @application.get("/ready", tags=["operations"])
    def readiness() -> dict[str, str]:
        """Verify that the process can reach its mandatory local persistence."""
        try:
            ProjectService.list_projects()
        except Exception as error:
            raise HTTPException(503, "Persistence is unavailable") from error
        return {"status": "ready"}

    application.include_router(project_router)
    return application


app = create_app()
