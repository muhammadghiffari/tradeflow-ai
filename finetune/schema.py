"""One prompt, one image size and one set of keys, shared by training, prediction and scoring."""
from PIL import Image

LONGEST_EDGE = 1288  # size the olmOCR-2 model card asks for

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
IDS = {"bl_number", "packing_list_number", "invoice_number", "voyage_number", "importer_npwp", "importer_nib"}


def prompt(doc_type: str) -> str:
    return (f"Read this {doc_type.replace('_', ' ')} and return one JSON object with exactly these keys: "
            f"{', '.join(KEYS[doc_type])}. Copy every value exactly as printed, including units and separators. "
            "Names are the company name only, without the address. Weights, packages and money are the document totals. "
            "container_numbers and hs_codes are lists. Use null when a value is not on the page. Do not guess.")


def fit(image: Image.Image) -> Image.Image:
    image = image.convert("RGB")
    scale = LONGEST_EDGE / max(image.size)
    return image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)


def chat(doc_type: str, answer: str | None = None) -> list[dict]:
    messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": prompt(doc_type)}]}]
    if answer is not None:
        messages.append({"role": "assistant", "content": [{"type": "text", "text": answer}]})
    return messages
