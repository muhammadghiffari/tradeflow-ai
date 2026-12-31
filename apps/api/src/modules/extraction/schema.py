"""What is asked from a document, and the declaration that is built from the answers."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from PIL import Image
from pydantic import BaseModel, Field

from .numbers import parse_number
from .reasons import REASONS

# KEYS, LISTS, NUMBERS, LONGEST_EDGE, prompt() and fit() are copies of finetune/schema.py, which is not in the Docker
# image. The model was trained with exactly these; tests/extraction/test_schema.py compares the two.
LONGEST_EDGE = 1288
KEYS = {
    "bill_of_lading": ["bl_number", "bl_date", "exporter_name", "importer_name", "vessel_name", "voyage_number",
                       "port_of_loading", "port_of_discharge", "container_numbers", "total_packages", "gross_weight"],
    "packing_list": ["packing_list_number", "document_date", "exporter_name", "importer_name", "bl_number",
                     "container_numbers", "total_packages", "net_weight", "gross_weight"],
    "invoice": ["invoice_number", "document_date", "exporter_name", "importer_name", "importer_npwp", "importer_nib",
                "incoterms", "currency", "fob_value", "freight_value", "insurance_value", "cif_value", "hs_codes"],
}
LISTS = {"container_numbers", "hs_codes"}
NUMBERS = {"gross_weight", "net_weight", "fob_value", "freight_value", "insurance_value", "cif_value", "total_packages"}
DATES = {"bl_date", "document_date"}


def prompt(doc_type: str) -> str:
    return (f"Read this {doc_type.replace('_', ' ')} and return one JSON object with exactly these keys: "
            f"{', '.join(KEYS[doc_type])}. Copy every value exactly as printed, including units and separators. "
            "Names are the company name only, without the address. Weights, packages and money are the document totals. "
            "container_numbers and hs_codes are lists. Use null when a value is not on the page. Do not guess.")


def fit(image: Image.Image) -> Image.Image:
    image = image.convert("RGB")
    scale = LONGEST_EDGE / max(image.size)
    return image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)


@dataclass(frozen=True)
class FieldValue:
    """One field. A reason means that a person must look at it; `value` is null when no value is safe to take."""

    value: Any  # from a provider: the raw answer; after checks.py: text or a list of texts in one fixed form
    page: int | None = None
    reason: str | None = None
    note: str | None = None
    origins: list[int] | None = None
    source: Literal["text_layer", "image"] = "text_layer"

    def __post_init__(self) -> None:
        if self.reason and self.reason not in REASONS:
            raise ValueError(f"reason {self.reason!r} has no text for the user in reasons.py")

    @property
    def status(self) -> str:
        return "needs_check" if self.reason else "ok"


@dataclass(frozen=True)
class Extraction:
    fields: dict[str, FieldValue]
    metrics: tuple[dict, ...] = ()

    @classmethod
    def failed(cls, doc_type: str, reason: str) -> "Extraction":
        return cls({key: FieldValue(None, reason=reason) for key in KEYS[doc_type]})


class CEISAFields(BaseModel):
    """One customs declaration. Null means not known; nothing here has a default value."""

    # Importer / Consignee
    importer_name: str | None = Field(description="Name of importing company (consignee)")
    importer_npwp: str | None = Field(description="NPWP tax ID as printed")
    importer_nib: str | None = Field(description="Importer NIB business ID as printed")
    importer_address: str | None = Field(description="Address of importer/consignee; not extracted")
    # Shipper / Exporter
    exporter_name: str | None = Field(description="Name of exporting company (shipper)")
    exporter_address: str | None = Field(description="Address of exporter/shipper; not extracted")
    # References
    bl_number: str | None = Field(description="Bill of Lading number")
    bl_date: str | None = Field(description="Date of B/L issue, YYYY-MM-DD")
    invoice_number: str | None = Field(description="Commercial invoice number")
    # Vessel, voyage, ports
    vessel_name: str | None = Field(description="Name of the ocean vessel")
    voyage_number: str | None = Field(description="Voyage number")
    port_of_loading: str | None = Field(description="Port of loading as printed")
    port_of_discharge: str | None = Field(description="Port of discharge as printed")
    # Cargo
    total_packages: int | None = Field(description="Total number of packages across all containers")
    gross_weight: Decimal | None = Field(description="Total gross weight in KG")
    net_weight: Decimal | None = Field(description="Total net weight in KG")
    container_numbers: list[str] | None = Field(description="Container numbers, 4 letters and 7 digits each")
    description_of_goods: str | None = Field(description="General description of goods; not extracted")
    hs_codes: list[str] | None = Field(description="HS/BTKI tariff codes exactly as printed, not padded or corrected")
    # Commercial values
    cif_value: Decimal | None = Field(description="Total CIF value")
    fob_value: Decimal | None = Field(description="Total FOB value")
    freight_value: Decimal | None = Field(description="Freight value")
    insurance_value: Decimal | None = Field(description="Insurance value")
    currency: str | None = Field(description="Currency code, ISO 4217")
    incoterms: str | None = Field(description="Incoterms as printed")
    freight_terms: str | None = Field(description="PREPAID or COLLECT; not extracted")


# The document that is the source of a declaration field; the bill of lading carries everything not listed here.
_FROM = {"net_weight": "packing_list"} | dict.fromkeys(set(KEYS["invoice"]) - set(KEYS["bill_of_lading"]), "invoice")


# Goods can travel without a container, and an invoice need not split its price.
_OPTIONAL = {"container_numbers", "fob_value", "freight_value", "insurance_value"}


def may_be_empty(doc_type: str, key: str) -> bool:
    """May a person confirm that the document has no such value? Not when the declaration takes it from there."""
    if key == "line_items":
        return False
    needed = key in CEISAFields.model_fields and _FROM.get(key, "bill_of_lading") == doc_type
    return key in _OPTIONAL or not needed


def to_declaration(documents: dict[str, dict[str, Any]]) -> CEISAFields:
    """Build the declaration from {doc_type: {key: checked value}}. What is not there stays null."""
    values = {}
    for name in CEISAFields.model_fields:
        value = documents.get(_FROM.get(name, "bill_of_lading"), {}).get(name)
        if name == "total_packages" and value is not None:  # "480 CTNS"
            number = parse_number(value)
            value = None if number.ambiguous else number.value
        values[name] = value
    return CEISAFields(**values)
