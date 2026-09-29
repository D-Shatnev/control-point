"""Application entry point for the Control Point API."""

from fastapi import FastAPI


app = FastAPI(title="Control Point API")


@app.get("/health")
def health() -> dict[str, str]:
    """Return the API readiness status."""
    return {"status": "ok"}


@app.get("/")
def root() -> dict[str, str]:
    """Return API stub metadata."""
    return {"service": "control-point-api", "status": "stub"}
