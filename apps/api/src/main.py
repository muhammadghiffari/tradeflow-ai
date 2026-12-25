"""The HTTP API. Background work runs in src/worker.py."""

from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from starlette.types import ASGIApp, Message, Receive, Scope, Send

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

MAX_JSON = 1024 * 1024


class SmallBodies:
    """FastAPI reads a JSON body before it looks at the origin and the session, so a stranger could fill the memory.
    The upload is the exception: it signs in first and has its own limit (modules/intake/routes.py)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/api/batches":
            return await self.app(scope, receive, send)
        size = 0

        async def limited() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_JSON:
                raise HTTPException(413, "The request is too large.")
            return message

        await self.app(scope, limited, send)


app = FastAPI(title="TradeFlow AI API", version="6.0.0", dependencies=[Depends(check_origin)])
app.add_middleware(SmallBodies)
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
