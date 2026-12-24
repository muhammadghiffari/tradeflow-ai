"""The HTTP API. Background work runs in src/worker.py."""

from fastapi import FastAPI
from sqlalchemy import text

from . import private_mode
from .config import settings
from .db import DbSession
from .modules.extraction.routes import router as extraction
from .modules.intake.routes import router as intake
from .modules.validation.routes import router as validation

if settings.private:
    private_mode.install(settings.service_hosts)

app = FastAPI(title="TradeFlow AI API", version="6.0.0")
app.include_router(intake)
app.include_router(extraction)
app.include_router(validation)


@app.get("/health")
def health(session: DbSession) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}
