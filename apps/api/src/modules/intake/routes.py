import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from python_multipart.exceptions import FormParserError
from starlette.datastructures import FormData
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from ...db import DbSession
from ..auth.service import CurrentUser, current_user
from . import service, storage

MB = 1024 * 1024
MAX_FILE = 20 * MB
MAX_BODY = 3 * MAX_FILE + MB  # three files, plus the form around them
TOO_LARGE = "The upload is too large. Each file can be up to 20 MB."

router = APIRouter(prefix="/api/batches", tags=["batches"])
SignedIn = Annotated[CurrentUser, Depends(current_user)]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    doc_type: str
    filename: str
    mime: str
    size: int
    warning: str | None


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    version: int
    created_at: datetime
    updated_at: datetime
    documents: list[DocumentOut]


class _BodyTooLarge(MultiPartException):
    """A MultiPartException, because that makes the parser close its temporary files."""


async def _read_form(request: Request) -> FormData:
    """The form, read only after sign-in and never past MAX_BODY. An UploadFile parameter would do neither."""
    async def capped() -> AsyncIterator[bytes]:
        if int(request.headers.get("content-length", 0)) > MAX_BODY:  # an honest header is refused at once
            raise _BodyTooLarge(TOO_LARGE)
        size = 0
        async for chunk in request.stream():
            size += len(chunk)  # counted, because Content-Length may be missing or wrong
            if size > MAX_BODY:
                raise _BodyTooLarge(TOO_LARGE)
            yield chunk

    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise HTTPException(422, "Send the files as multipart/form-data.")
    try:
        return await MultiPartParser(request.headers, capped(), max_files=3, max_fields=3).parse()
    except _BodyTooLarge as error:
        raise HTTPException(413, error.message) from error
    except MultiPartException as error:
        raise HTTPException(422, error.message) from error
    except FormParserError as error:
        raise HTTPException(422, "The upload form is damaged.") from error
    except ClientDisconnect as error:
        raise HTTPException(400, "The upload was interrupted.") from error


@router.post("", status_code=201)
async def upload(request: Request, user: SignedIn, session: DbSession) -> BatchOut:
    """Multipart form: `files` three times and `doc_types` three times, in the same order."""
    form = await _read_form(request)
    try:
        files = [file for file in form.getlist("files") if not isinstance(file, str)]
        types = [str(doc_type) for doc_type in form.getlist("doc_types")]
        if len(files) != len(types):
            types = []  # no telling which type belongs to which file; create_batch refuses it
        return await run_in_threadpool(_save, session, user, list(zip(types, files, strict=False)))
    finally:
        await form.close()


def _save(session: DbSession, user: CurrentUser, uploads: list[tuple[str, UploadFile]]) -> BatchOut:
    for doc_type, file in uploads:
        if file.size > MAX_FILE:
            label = service.DOC_TYPES.get(doc_type, "Upload")
            raise HTTPException(413, f"{label}: the file is larger than 20 MB.")
    try:
        batch = service.create_batch(session, user, [(kind, file.filename, file.file) for kind, file in uploads])
    except service.UploadRefused as error:
        raise HTTPException(422, str(error)) from error
    return BatchOut.model_validate(batch)


@router.get("")
def list_batches(user: SignedIn, session: DbSession) -> list[BatchOut]:
    return service.list_batches(session, user.company_id)


@router.get("/{batch_id}")
def get_batch(batch_id: uuid.UUID, user: SignedIn, session: DbSession) -> BatchOut:
    return _own_batch(session, user, batch_id)


@router.get("/{batch_id}/documents/{document_id}/file")
def get_file(batch_id: uuid.UUID, document_id: uuid.UUID, user: SignedIn, session: DbSession) -> FileResponse:
    batch = _own_batch(session, user, batch_id)
    document = next((d for d in batch.documents if d.id == document_id), None)
    if document is None:
        raise HTTPException(404, "Document not found.")
    return FileResponse(
        storage.path_of(document.sha256), media_type=document.mime, filename=document.filename,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


def _own_batch(session: DbSession, user: CurrentUser, batch_id: uuid.UUID) -> service.Batch:
    batch = service.get_batch(session, user.company_id, batch_id)
    if batch is None:  # also for another company's batch: 403 would tell that it exists
        raise HTTPException(404, "Batch not found.")
    return batch
