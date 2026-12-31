"""The declaration in the form of the customs interface, from approved data only. Nothing is filled in or guessed."""

import re
from decimal import Decimal
from typing import Any

from ..extraction import service as extraction

_REQUIRED = [key for doc_type, keys in extraction.KEYS.items() for key in keys
             if not extraction.may_be_empty(doc_type, key)]


class PayloadRefused(Exception):  # noqa: N818
    """Nothing may be sent; the text is for the user."""


def build(data: dict[str, dict[str, Any]], aju: str) -> dict[str, Any]:
    """data is Review.data. A value that may be missing and is missing is left out."""
    fields = extraction.to_declaration(data)
    if missing := [key for key in _REQUIRED if getattr(fields, key) in (None, "", [])]:
        names = ", ".join(key.replace("_", " ") for key in missing)
        raise PayloadRefused(f"The approved data has no clear value for: {names}. Correct it and approve again.")
    payload = {
        "kodeDokumen": "20",
        "ajuNumber": aju,
        "nomorBl": fields.bl_number,
        "tglBl": fields.bl_date,
        "nomorInvoice": fields.invoice_number,
        "namaKapal": fields.vessel_name,
        "voyageNumber": fields.voyage_number,
        "pelabuhanMuat": fields.port_of_loading,
        "kodePelabuhanMuat": _port_code(fields.port_of_loading),
        "pelabuhanBongkar": fields.port_of_discharge,
        "kodePelabuhanBongkar": _port_code(fields.port_of_discharge),
        "jumlahKemasan": fields.total_packages,
        "beratKotor": _number("gross weight", fields.gross_weight),
        "beratBersih": _number("net weight", fields.net_weight),
        "nomorContainer": fields.container_numbers,
        "incoterm": fields.incoterms,
        "valuta": fields.currency,
        "nilaiFob": _number("fob value", fields.fob_value),
        "nilaiFreight": _number("freight value", fields.freight_value),
        "nilaiAsuransi": _number("insurance value", fields.insurance_value),
        "nilaiCif": _number("cif value", fields.cif_value),
        "entitas": [
            {"tipeEntitas": "IMPORTIR", "namaEntitas": fields.importer_name,
             "nomorIdentitas": _npwp(fields.importer_npwp), "nibEntitas": _bare(fields.importer_nib)},
            {"tipeEntitas": "EKSPORTIR", "namaEntitas": fields.exporter_name},
        ],
        "barang": [{"seriBarang": number, "posTarif": _bare(code)} for number, code in enumerate(fields.hs_codes, 1)],
    }
    if items := data["invoice"].get("line_items"):
        payload["barang"] = [
            {"seriBarang": index, "posTarif": item["hs_code"], "uraian": item["description"], "sku": item["sku"],
             "jumlahSatuan": _number("quantity", Decimal(item["quantity"])), "kodeSatuan": item["unit"],
             "hargaSatuan": _number("unit price", Decimal(item["unit_price"])),
             "nilaiBarang": _number("amount", Decimal(item["amount"]))}
            for index, item in enumerate(items, 1)]
    return {key: value for key, value in payload.items() if value is not None}


def _bare(printed: str) -> str:
    """Without the separators that the rules ignore too."""
    return re.sub(r"[ .-]", "", printed)


def _port_code(port: str) -> str | None:
    """Only a code that is printed: NINGBO (CNNGB)."""
    found = re.search(r"\(([A-Z]{2}[A-Z2-9]{3})\)$", port)
    return found and found[1]


def _npwp(printed: str) -> str:
    """16 digits; the old form of a company has 15 and gets a 0 in front (D36)."""
    digits = _bare(printed)
    if not re.fullmatch(r"\d{15,16}", digits, re.ASCII):
        raise PayloadRefused("The importer NPWP does not have 15 or 16 digits. Correct it and approve again.")
    return digits.zfill(16)


def _number(name: str, value: Decimal | None) -> float | None:
    """A JSON number, unless that would send another number than the approved one."""
    if value is None:
        return None
    if Decimal(repr(float(value))) != value:
        raise PayloadRefused(f"The {name} has too many digits to be sent exactly. Correct it and approve again.")
    return float(value)
