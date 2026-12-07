"""FastAPI entrypoint: CORS, single JSON error shape, health check, router registration."""
import contextlib
import logging

from fastapi import FastAPI

from .config import get_settings
from .database import SessionLocal, init_db
from .errors import (
    AppError,
    app_error_handler,
    catch_all_handler,
)
from .router_ingest import router as ingest_router
from .router_events import router as events_router
from .router_workspace import router as workspace_router
from .router_audit import router as audit_router
from .router_minit import router as minit_router
from .router_paperwork import router as paperwork_router

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Sekretariat AI API", version="0.1.0")

app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(Exception, catch_all_handler)

_origins = {get_settings().frontend_origin, "http://localhost:5173", "http://localhost:5174", "http://localhost:3000"}
app.add_middleware(
    __import__("fastapi.middleware.cors", fromlist=["CORSMiddleware"]).CORSMiddleware,
    allow_origins=list(_origins),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingest_router, prefix="/api")
app.include_router(events_router, prefix="/api")
app.include_router(workspace_router, prefix="/api")
app.include_router(audit_router, prefix="/api")
app.include_router(minit_router, prefix="/api")
app.include_router(paperwork_router, prefix="/api")


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    from .audit_engine import load_checklist

    load_checklist()  # fail fast if config/um_checklist.json is missing in the image
    await init_db()
    yield


app.router.lifespan_context = lifespan


@app.get("/health")
async def health() -> dict:
    try:
        async with SessionLocal() as session:
            await session.execute(__import__("sqlalchemy").text("SELECT 1"))
        return {"status": "ok", "db": "ok"}
    except Exception:
        logging.getLogger("uvicorn.error").exception("Health check DB failure")
        return {"status": "ok", "db": "error"}
