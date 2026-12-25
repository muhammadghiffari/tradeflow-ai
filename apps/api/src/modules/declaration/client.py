"""One HTTP call to customs (the simulator), and what its answer means. Trying again is the work of service.py.

An answer only counts when it names our application number (AJU). Everything else is `unclear`: customs may have the
declaration, so nobody may be told that it was refused.
"""

import asyncio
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
    """received | rejected | refused | unreached | unclear"""
    status, body, problem = _ask("POST", "/openapi/document", payload)
    if problem:
        return problem
    about_ours = body.get("ajuNumber") == payload["ajuNumber"]
    if 200 <= status < 300 and about_ours and body.get("nomorBl", payload.get("nomorBl")) != payload.get("nomorBl"):
        return Answer("refused", "Customs already has another declaration with this application number. "
                                 "Save a field again and approve: the new version gets a new number.")
    if 200 <= status < 300 and about_ours:
        return Answer("received", body=body)
    if status == 422 and body.get("status") == "REJECTED" and (about_ours or "ajuNumber" not in body):
        return _rejected(body)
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
    # customs repairs this one by itself and may still accept it, so a corrected version would be a second declaration
    final = body.get("errorClassification") != "AUTO_RECOVERABLE"
    return _rejected(body) if body.get("status") == "REJECTED" and final else Answer("waiting", "The check is not finished yet.")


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


async def _exchange(method: str, url: str, payload: dict | None) -> httpx.Response:
    # httpx only limits the wait between bytes, so the whole call has a limit too. It is longer than the one of httpx:
    # that one tells apart whether customs was reached.
    async with asyncio.timeout(2 * settings.CEISA_TIMEOUT):
        # trust_env=False: a proxy variable would send the declaration to that proxy. Redirects are not followed.
        async with httpx.AsyncClient(timeout=settings.CEISA_TIMEOUT, trust_env=False, verify=_certificates()) as http:
            async with http.stream(method, url, json=payload) as response:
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
