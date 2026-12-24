"""The HTTP API. Background work runs in src/worker.py."""

from fastapi import FastAPI
from sqlalchemy import text

from .db import DbSession
from .modules.intake.routes import router as intake

app = FastAPI(title="TradeFlow AI API", version="6.0.0")
app.include_router(intake)


@app.get("/health")
def health(session: DbSession) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}
