"""FastAPI application factory for the public HTTP API."""

from fastapi import FastAPI

from control_point.api.routers import project_router


def create_app() -> FastAPI:
    """Create the API application without coupling it to a browser UI."""
    application = FastAPI(title="LCT — Site Control System")
    application.include_router(project_router)
    return application


app = create_app()
