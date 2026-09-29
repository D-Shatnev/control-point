from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from control_point.constants import load_environment

load_environment()

from control_point.web_interface.api.routers import project_router  # noqa: E402

app = FastAPI(title="LCT — Site Control System")

# API
app.include_router(project_router)

# Статика
STATIC_DIR = Path("./src/control_point/web_interface/static")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/site/{site_id}")
def site_page(site_id: str):
    return FileResponse(STATIC_DIR / "site.html")
