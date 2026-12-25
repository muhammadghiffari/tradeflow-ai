"""The HTTP API. Background work runs in src/worker.py."""

from typing import Literal

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from . import private_mode
from .config import settings
from .db import DbSession
from .modules.audit.routes import router as history
from .modules.auth.routes import router as auth
from .modules.auth.service import check_origin, current_user
from .modules.declaration.routes import router as declaration
from .modules.extraction.routes import router as extraction
from .modules.intake.routes import router as intake
from .modules.review.routes import router as review
from .modules.validation.routes import router as validation

if settings.private:
    private_mode.install(settings.service_hosts)

app = FastAPI(title="TradeFlow AI API", version="6.0.0", dependencies=[Depends(check_origin)])
app.include_router(auth)
app.include_router(intake)
app.include_router(extraction)
app.include_router(validation)
app.include_router(review)
app.include_router(declaration)
app.include_router(history)


class System(BaseModel):
    provider: str
    private: bool  # nothing leaves the computer that runs this program
    simulator: Literal[True] = True  # v6 has no connection to the real customs system


@app.get("/api/system", dependencies=[Depends(current_user)])
def system() -> System:
    return System(provider=settings.EXTRACTION_PROVIDER, private=settings.private)


@app.exception_handler(RequestValidationError)
def not_valid(request: Request, error: RequestValidationError) -> JSONResponse:
    """FastAPI's own answer repeats the input, so also a password, and fails on half characters."""
    said = "; ".join(f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in error.errors())
    return JSONResponse({"detail": f"Not valid: {said.encode('ascii', 'replace').decode()}"}, 422)


@app.get("/health")
def health(session: DbSession) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}
