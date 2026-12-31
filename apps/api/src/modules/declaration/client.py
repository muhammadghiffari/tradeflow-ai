"""One HTTP call to customs (the simulator), and what its answer means. Trying again is the work of service.py.

An answer only counts when it names our application number (AJU). Everything else is `unclear`: customs may have the
declaration, so nobody may be told that it was refused.
"""

import asyncio
import re
import ssl
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

import httpx

from ...config import settings
from ..extraction import service as extraction

_KEPT = ("ajuNumber", "status", "submissionId", "ceiSaReference", "beaNumber", "errorCode", "errorMessage",
         "errorClassification", "message", "nomorBl")
_MAX_ANSWER = 1024 * 1024


@dataclass(frozen=True)
class Answer:
    kind: Literal["received", "waiting", "accepted", "rejected", "refused", "forgotten", "unreached", "unclear"]
    reason: str | None = None
    body: dict[str, str] | None = None


def send(payload: dict[str, Any]) -> Answer:
    """received | rejected | refused | unreached | unclear. After an unclear call a rejection can also mean "I already
    have this number", so the caller asks then what customs has."""
    status, body, problem = _ask("POST", "/openapi/document", payload)
    if problem:
        return problem
    if status == 409:
        return Answer("unclear", "AJU conflict. Verify the existing declaration before retrying.")
    about_ours = body.get("ajuNumber") == payload["ajuNumber"]
    if 200 <= status < 300 and about_ours and _another(body.get("nomorBl"), payload.get("nomorBl")):
        return Answer("unclear", f"Customs shows another B/L number for this application number: {body['nomorBl']}.")
    if 200 <= status < 300 and about_ours:
        return Answer("received", body=body)
    if status == 422 and body.get("status") == "REJECTED" and (about_ours or "ajuNumber" not in body):
        if not _repaired_by_customs(body):
            return _rejected(body)
        return Answer("received", body=body) if about_ours else _unclear(status)
    if 400 <= status < 500 and status not in {408, 425, 429} and "ajuNumber" not in body:
        return Answer("refused", f"Customs refused the request (HTTP {status}) without a reason that can be read.")
    return _unclear(status)


def ask(aju: str) -> Answer:
    """waiting | accepted | rejected | forgotten | unreached | unclear"""
    status, body, problem = _ask("GET", f"/openapi/document/status/{aju}")
    if problem:
        return problem
    if status == 404:
        return Answer("forgotten", "Customs does not know this declaration any more.")
    if status != 200 or body.get("ajuNumber") != aju:
        return _unclear(status)
    if body.get("status") == "ACCEPTED":
        return Answer("accepted", body=body)
    if body.get("status") != "REJECTED":
        return Answer("waiting", "The check is not finished yet.")
    if _repaired_by_customs(body):
        return Answer("waiting", f"Customs said that it repairs this by itself: {_rejected(body).reason}.")
    return _rejected(body)


def _ask(method: str, path: str, payload: dict | None = None) -> tuple[int, dict[str, str], Answer | None]:
    """(HTTP status, the texts we know from the body, or what went wrong)"""
    try:
        response = _call(method, path, payload)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.UnsupportedProtocol, httpx.InvalidURL):
        return 0, {}, Answer("unreached", "Customs could not be reached.")
    except (httpx.HTTPError, TimeoutError) as error:
        return 0, {}, Answer("unclear", f"The connection to customs broke ({type(error).__name__}).")
    try:
        body = response.json()
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        body = {}
    # what is not text becomes "", so that a strange number does not look like a missing one
    known = {key: extraction.storable(body[key])[:500] if isinstance(body[key], str) else "" for key in _KEPT if key in body}
    return response.status_code, known, None


@lru_cache
def _certificates() -> ssl.SSLContext:
    """Read once: this takes 0.3 s on Windows."""
    return httpx.create_ssl_context(trust_env=False)


def _call(method: str, path: str, payload: dict | None = None) -> httpx.Response:
    return asyncio.run(_exchange(method, settings.CEISA_BASE_URL.rstrip("/") + path, payload))


def _repaired_by_customs(body: dict[str, str]) -> bool:
    """Customs may still accept this one, so a corrected version would be a second declaration."""
    return body.get("errorClassification") == "AUTO_RECOVERABLE"


def _another(said: str | None, sent: str | None) -> bool:
    """A B/L number with other letters or digits. Another way of writing, or none, says nothing."""
    said, sent = (re.sub(r"[\W_]", "", text or "").upper() for text in (said, sent))
    return bool(said) and said != sent


async def _exchange(method: str, url: str, payload: dict | None) -> httpx.Response:
    # httpx only limits the wait between bytes, so the whole call has a limit too. It is longer than the one of httpx:
    # that one tells apart whether customs was reached.
    async with asyncio.timeout(2 * settings.CEISA_TIMEOUT):
        # trust_env=False: a proxy variable would send the declaration to that proxy. Redirects are not followed.
        async with httpx.AsyncClient(timeout=settings.CEISA_TIMEOUT, trust_env=False, verify=_certificates()) as http:
            # not packed: a small packed answer can become a huge one in memory
            async with http.stream(method, url, json=payload, headers={"Accept-Encoding": "identity"}) as response:
                if response.headers.get("Content-Encoding", "identity") != "identity":
                    raise httpx.DecodingError("a packed answer")
                content = b""
                async for part in response.aiter_bytes():
                    content += part
                    if len(content) > _MAX_ANSWER:
                        raise httpx.ReadError("the answer is too long")
                return httpx.Response(response.status_code, content=content)


def _rejected(body: dict[str, str]) -> Answer:
    said = body.get("errorMessage") or body.get("message") or "Customs gave no reason."
    return Answer("rejected", f"{said} ({body['errorCode']})" if body.get("errorCode") else said, body)


def _unclear(status: int) -> Answer:
    return Answer("unclear", f"Customs gave an answer that cannot be read (HTTP {status}).")
