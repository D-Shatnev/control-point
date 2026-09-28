from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from server.database import Base, engine
from server.routers import sites, ppr, analysis

# Создаём таблицы
Path("data").mkdir(exist_ok=True)
Base.metadata.create_all(bind=engine)

app = FastAPI(title="LCT — Site Control System")

# API
app.include_router(sites.router)
app.include_router(ppr.router)
app.include_router(analysis.router)

# Статика
STATIC_DIR = Path("./server/static")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/site/{site_id}")
def site_page(site_id: str):
    return FileResponse(STATIC_DIR / "site.html")