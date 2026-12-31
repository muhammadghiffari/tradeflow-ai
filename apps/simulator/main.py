"""CEISA simulator: stands in for the customs system. It has no connection to the real one, and its interface was not
checked against an official document. What the declaration holds decides the answer:

  nomorBl starts with TIMEOUT   503 twice, then accepted
  posTarif with 0000            422, rejected at once
  uraian with AUTO_FIX          rejected, "can be repaired"
  uraian with MANUAL_FIX        rejected, needs a person
  uraian with SLOW              accepted at the fourth question
  anything else                 accepted at the second question
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import random
import re
import string
import tempfile
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_state()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="CEISA 4.0 PIA Simulator",
    description="Development simulator for CEISA H2H integration testing",
    version="1.0.0",
)

# ─────────────────────────────────────────────────────────────
# In-memory state
# ─────────────────────────────────────────────────────────────
_submissions: dict[str, dict] = {}
_timeout_counts: dict[str, int] = defaultdict(int)
STATE_PATH = Path(os.environ["SIMULATOR_STATE_PATH"]) if os.environ.get("SIMULATOR_STATE_PATH") else None


def load_state() -> None:
    if STATE_PATH is not None and STATE_PATH.exists():
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        _submissions.clear()
        _submissions.update(state["submissions"])
        _timeout_counts.clear()
        _timeout_counts.update(state["timeout_counts"])


def save_state(submissions: dict, timeout_counts: dict) -> None:
    if STATE_PATH is None:
        return
    path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=STATE_PATH.parent, delete=False) as file:
            path = Path(file.name)
            json.dump({"submissions": submissions, "timeout_counts": timeout_counts}, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(path, STATE_PATH)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


def valid_payload(body: object) -> bool:
    if not isinstance(body, dict):
        return False
    strings = ("kodeDokumen", "ajuNumber", "nomorBl", "tglBl", "nomorInvoice", "namaKapal", "voyageNumber",
               "pelabuhanMuat", "pelabuhanBongkar", "incoterm", "valuta")
    if any(not isinstance(body.get(key), str) or not body[key].strip() for key in strings):
        return False
    if body["kodeDokumen"] != "20" or not re.fullmatch(r"[0-9]{18}", body["ajuNumber"]):
        return False
    try:
        datetime.strptime(body["tglBl"], "%Y-%m-%d")
    except ValueError:
        return False
    if not re.fullmatch(r"[A-Z]{3}", body["valuta"]):
        return False
    for key in ("jumlahKemasan", "beratKotor", "beratBersih", "nilaiFob", "nilaiFreight", "nilaiAsuransi", "nilaiCif"):
        if key not in body and key in ("beratBersih", "nilaiFob", "nilaiFreight", "nilaiAsuransi"):
            continue
        value = body.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or (isinstance(value, float) and not math.isfinite(value)) or value < 0:
            return False
    entities, goods = body.get("entitas"), body.get("barang")
    if not isinstance(entities, list) or not isinstance(goods, list) or not goods:
        return False
    if any(not isinstance(item, dict) for item in entities + goods):
        return False
    if any(not isinstance(item.get("tipeEntitas"), str) for item in entities):
        return False
    if {item.get("tipeEntitas") for item in entities} != {"IMPORTIR", "EKSPORTIR"} or len(entities) != 2:
        return False
    for item in entities:
        if not isinstance(item.get("namaEntitas"), str) or not item["namaEntitas"].strip():
            return False
        if item["tipeEntitas"] == "IMPORTIR" and any(
            not isinstance(item.get(key), str) or not re.fullmatch(pattern, item[key])
            for key, pattern in (("nomorIdentitas", r"[0-9]{16}"), ("nibEntitas", r"[0-9]{13}"))
        ):
            return False
    if "nomorContainer" in body and (not isinstance(body["nomorContainer"], list) or any(
        not isinstance(value, str) or not re.fullmatch(r"[A-Z]{4}[0-9]{7}", value)
        for value in body["nomorContainer"]
    )):
        return False
    return all(type(item.get("seriBarang")) is int and item["seriBarang"] > 0
               and isinstance(item.get("posTarif"), str) and re.fullmatch(r"[0-9]{8}", item["posTarif"])
               and isinstance(item.get("uraian", ""), str) for item in goods)



# ─────────────────────────────────────────────────────────────
# AJU Number Generator
# ─────────────────────────────────────────────────────────────
def generate_aju_number(kpbc_code: str = "050100") -> str:
    """
    Generate a realistic AJU number.
    Format: KPBC_CODE + YEAR(2) + MONTH(2) + SEQUENCE(6)
    Example: 050100260600123456
    """
    now = datetime.now(UTC)
    year = now.strftime("%y")
    month = now.strftime("%m")
    seq = "".join(random.choices(string.digits, k=6))  # noqa: S311
    return f"{kpbc_code}{year}{month}{seq}"


# ─────────────────────────────────────────────────────────────
# Scenario detection
# ─────────────────────────────────────────────────────────────
def detect_scenario(payload: dict) -> str:
    """Detect which scenario to simulate based on payload content."""
    bl_number = payload.get("nomorBl", "")
    barang = payload.get("barang", [])
    uraian = " ".join(b.get("uraian", "") for b in barang).upper()
    pos_tarif = " ".join(b.get("posTarif", "") for b in barang)

    if bl_number.startswith("TIMEOUT"):
        return "GATEWAY_TIMEOUT"
    if "0000" in pos_tarif:
        return "INVALID_SCHEMA"
    if "AUTO_FIX" in uraian:
        return "REJECTED_AUTO"
    if "MANUAL_FIX" in uraian:
        return "REJECTED_MANUAL"
    if "SLOW" in uraian:
        return "PENDING_LONG"

    return "ACCEPTED"  # Default: success


# ─────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────
@app.post("/openapi/document")
async def submit_pib(request: Request) -> JSONResponse:
    """
    PIB submission endpoint. Mirrors CEISA PIA POST /openapi/document.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from None

    if not valid_payload(body):
        raise HTTPException(status_code=422, detail="Malformed declaration")
    # A client that got no answer sends the same number again: one declaration, not two.
    aju_number = body["ajuNumber"]
    if known := _submissions.get(aju_number):
        if known["body"] != body:
            raise HTTPException(status_code=409, detail="AJU already used for a different declaration")
        return JSONResponse(content={
            "status": known["status"],
            "ajuNumber": aju_number,
            "submissionId": known["submissionId"],
            "nomorBl": known["nomorBl"],  # so that the sender can see whose declaration this is
            "message": "Dokumen PIB sudah diterima sebelumnya",
        })

    scenario = detect_scenario(body)
    bl_number = body["nomorBl"]
    submission_id = str(uuid.uuid4())

    # Scenario: GATEWAY_TIMEOUT
    if scenario == "GATEWAY_TIMEOUT":
        bl = body.get("nomorBl", "")
        counts = dict(_timeout_counts)
        counts[bl] = counts.get(bl, 0) + 1
        save_state(_submissions, counts)
        _timeout_counts[bl] = counts[bl]
        if _timeout_counts[bl] <= 2:
            # Simulate slow response
            await asyncio.sleep(0.5)
            return JSONResponse(
                status_code=503,
                content={"error": "gateway_timeout", "message": "CEISA gateway timeout"},
            )
        # 3rd attempt succeeds
        scenario = "ACCEPTED"

    # Scenario: INVALID_SCHEMA
    if scenario == "INVALID_SCHEMA":
        unknown = next(b["posTarif"] for b in body["barang"] if "0000" in b.get("posTarif", ""))
        return JSONResponse(
            status_code=422,
            content={
                "status": "REJECTED",
                "ajuNumber": aju_number,
                "errorCode": "E_PIB_001",
                "errorMessage": f"Kode HS tidak valid: {unknown} tidak ditemukan dalam BTKI",
                "errorClassification": "OPERATOR_REQUIRED",
                "submissionId": submission_id,
            },
        )

    # Store submission
    if known := _submissions.get(aju_number):
        if known["body"] != body:
            raise HTTPException(status_code=409, detail="AJU already used for a different declaration")
        return JSONResponse({"status": known["status"], "ajuNumber": aju_number,
                             "submissionId": known["submissionId"], "nomorBl": known["nomorBl"],
                             "message": "Dokumen PIB sudah diterima sebelumnya"})
    submission = {
        "submissionId": submission_id,
        "ajuNumber": aju_number,
        "scenario": scenario,
        "status": "QUEUED",
        "nomorBl": bl_number,
        "submittedAt": datetime.now(UTC).isoformat(),
        "body": body,
        "pollCount": 0,
    }
    save_state(_submissions | {aju_number: submission}, _timeout_counts)
    _submissions[aju_number] = submission

    return JSONResponse(
        status_code=200,
        content={
            "status": "QUEUED",
            "ajuNumber": aju_number,
            "submissionId": submission_id,
            "message": "Dokumen PIB diterima dan sedang diproses",
            "estimatedProcessingTime": "30-120 detik",
        },
    )


@app.get("/openapi/document/status/{aju_number}")
async def get_status(aju_number: str) -> JSONResponse:
    """
    Status polling endpoint. Mirrors CEISA PIA GET /openapi/document/status/{aju}.
    """
    submission = _submissions.get(aju_number)
    if not submission:
        raise HTTPException(status_code=404, detail=f"AJU {aju_number} not found")

    submission = submission | {"pollCount": submission["pollCount"] + 1}
    save_state(_submissions | {aju_number: submission}, _timeout_counts)
    _submissions[aju_number] = submission
    poll_count = submission["pollCount"]
    scenario = submission["scenario"]

    # Scenario state machine
    if scenario == "ACCEPTED":
        if poll_count >= 2:
            return JSONResponse({
                "ajuNumber": aju_number,
                "status": "ACCEPTED",
                "ceiSaReference": f"PIB-{aju_number}-ACCEPTED",
                "message": "PIB diterima dan telah mendapat nomor pendaftaran",
                "beaNumber": f"BEA-{aju_number}",
                "acceptedAt": datetime.now(UTC).isoformat(),
            })

    elif scenario == "REJECTED_AUTO":
        if poll_count == 1:
            return JSONResponse({
                "ajuNumber": aju_number,
                "status": "REJECTED",
                "errorCode": "E_VAL_012",
                "errorMessage": "NIB importir tidak ditemukan di sistem OSS",
                "errorClassification": "AUTO_RECOVERABLE",
                "message": "Sistem akan mencoba perbaikan otomatis",
            })
        elif poll_count >= 3:
            return JSONResponse({
                "ajuNumber": aju_number,
                "status": "ACCEPTED",
                "ceiSaReference": f"PIB-{aju_number}-AUTO-FIXED",
                "message": "PIB berhasil diperbaiki dan diterima secara otomatis",
                "acceptedAt": datetime.now(UTC).isoformat(),
            })

    elif scenario == "REJECTED_MANUAL":
        if poll_count >= 2:
            return JSONResponse({
                "ajuNumber": aju_number,
                "status": "REJECTED",
                "errorCode": "E_HS_007",
                "errorMessage": "Kode HS 39269090 memerlukan dokumen lartas (SNI)",
                "errorClassification": "OPERATOR_REQUIRED",
                "message": "Diperlukan tindakan operator: unggah dokumen lartas",
                "requiredDocuments": ["SNI certificate", "BPOM approval"],
            })

    elif scenario == "PENDING_LONG" and poll_count >= 4:
        return JSONResponse({
                "ajuNumber": aju_number,
                "status": "ACCEPTED",
                "ceiSaReference": f"PIB-{aju_number}-LONG",
                "message": "PIB berhasil setelah proses pemeriksaan panjang",
                "acceptedAt": datetime.now(UTC).isoformat(),
            })

    # Still processing
    return JSONResponse({
        "ajuNumber": aju_number,
        "status": "PROCESSING",
        "message": "Dokumen sedang dalam proses pemeriksaan",
        "pollCount": poll_count,
        "estimatedCompletion": "30 detik",
    })


@app.get("/health")
async def health() -> JSONResponse:
    return JSONResponse({
        "status": "ok",
        "service": "ceisa-simulator",
        "active_submissions": len(_submissions),
        "timestamp": datetime.now(UTC).isoformat(),
    })


@app.post("/admin/reset")
async def reset_state() -> JSONResponse:
    """Reset all simulation state (dev/test use only)."""
    save_state({}, {})
    _submissions.clear()
    _timeout_counts.clear()
    return JSONResponse({"status": "reset", "message": "All simulation state cleared"})


@app.get("/admin/submissions")
async def list_submissions() -> JSONResponse:
    """List all tracked submissions for debugging."""
    return JSONResponse({
        "count": len(_submissions),
        "submissions": [
            {
                "ajuNumber": aju,
                "scenario": s["scenario"],
                "status": s["status"],
                "pollCount": s["pollCount"],
                "nomorBl": s["nomorBl"],
            }
            for aju, s in _submissions.items()
        ],
    })


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8006)  # noqa: S104
