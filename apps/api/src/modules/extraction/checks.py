"""Plain code that decides whether a model's answer may be used. The model itself is never trusted.

A value that passes has one fixed form: amounts and weights "12500.75", packages "480 CTNS", dates "2026-06-12",
containers "MRKU1234567". When that form cannot be made safely the value is null and the reason says why.
"""

import math
import re
from dataclasses import replace
from datetime import date
from functools import lru_cache
from typing import Any

from .items import clean_items
from .numbers import NUMBER, parse_number
from .pages import Page, Word
from .reasons import REASONS
from .schema import DATES, KEYS, LISTS, NUMBERS, FieldValue

MAX_LENGTH, MAX_ITEMS = 500, 200

PACKAGE_UNITS = {"CTN", "CTNS", "CARTON", "CARTONS", "PKG", "PKGS", "PACKAGE", "PACKAGES", "PALLET", "PALLETS", "PLT", "PLTS"}
KILOGRAMS = {"KG", "KGS", "KGM", "KILOGRAM", "KILOGRAMS"}
# also joined to a number or a label: "25.5MT", "M.TONS", "WT/LBS", "(LB)"
OTHER_WEIGHTS = re.compile(r"(?<![A-Z])(?:LBS?|POUNDS?|CWT|MTS?|M?[./]?\s?TON(?:NE)?S?)(?![A-Z])|(?<=[0-9])\s?T(?![A-Z0-9./])")
IN_KILOGRAMS = re.compile(r"(?<![A-Z])(?:KGS?|KGM|KILOS?|KILOGRAMS?)(?![A-Z])")
CURRENCIES = {"USD", "EUR", "GBP", "JPY", "CNY", "SGD", "AUD", "CAD", "CHF", "HKD", "KRW", "MYR", "THB", "IDR", "INR",
              "AED", "SAR", "SEK", "NOK", "DKK", "VND", "TWD", "NZD", "PHP"}
MONEY_SIGNS = CURRENCIES | {"", "$", "US$", "RP", "€", "£", "¥"}
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11,
          "dec": 12} | {"mei": 5, "agu": 8, "ags": 8, "okt": 10, "des": 12}  # the second part is Indonesian
INCOTERMS = "EXW|FCA|FAS|FOB|CFR|CIF|CPT|CIP|DAP|DPU|DAT|DDP|CNF|C&F"  # 2010 and 2020 codes, and the old name of CFR

# The words that must be printed beside or above these values. "Booking No." beside a B/L number means that the model
# took the wrong number, which is the most common mistake of the v2 model (finetune/HASIL-V2.md).
_LABELS = {
    "bl_number": r"B/?L\b|BILL OF LADING|WAYBILL",
    "invoice_number": r"INV",
    "packing_list_number": r"PACKING|P/?L\b",
    "importer_nib": r"NIB\b|BUSINESS ID",
    "importer_npwp": r"NPWP|TAX ID",
    "voyage_number": r"VOY",
    "port_of_loading": r"(?:\w+ OF )?LOADING|POL\b",
    "port_of_discharge": r"(?:\w+ OF )?DISCHARGE|POD\b",
    "exporter_name": r"SHIPPER|EXPORTER|CONSIGNOR|SELLER|SUPPLIER|VENDOR|EKSPORTIR|PENGIRIM|PENJUAL",
    "importer_name": r"CONSIGNEE|CONSIGNED TO|IMPORTER|BUYER|(?:SOLD|BILL|SHIP) TO|IMPORTIR|PENERIMA|PEMBELI",
    "bl_date": r"DATE|ISSUED|TANGGAL",
    "document_date": r"DATE|ISSUED|TANGGAL",
    "incoterms": r"INCOTERM|(?:DELIVERY|TRADE|PRICE) TERM|TERMS?\b",
    "currency": r"CURR|VALUTA|MATA UANG",
    "container_numbers": r"CONTAINER|CNTR|CTNR",
    "": r"BOOKING|P\.?\s?O\b|PURCHASE|ORDER|JOB|REF|NOTIFY",
}
# A label with these words names something else, whatever other words it has.
_NOT_A_NUMBER = r"ORIGINAL|PRO-?\s?FORMA|COPIES|^(?!.*\b(?:NO|NUMBER|REF)\b).*\bDATE"
_NOT = dict.fromkeys(("bl_number", "invoice_number", "packing_list_number"), _NOT_A_NUMBER) | dict.fromkeys(
    DATES, r"\b(?:DUE|PAYMENT|EXPIR|VALID|ETD|ETA|ARRIVAL|DEPARTURE|DELIVERY|L/?C\b)")

# The same for totals, which stand far from their label: at the end of a row, or at the bottom of a column.
_FIGURES = {
    "gross_weight": r"GROSS|G\.?\s?W\b|BRUTO",
    "net_weight": r"NETT?O?\b|N\.?\s?W\b",
    "total_packages": r"PACKAGES?\b|PKGS?\b|CARTONS?\b|CTNS?\b|PALLETS?\b|KOLI\b",
    "fob_value": r"FOB\b",
    "freight_value": r"FREIGHT|FRT\b",
    "insurance_value": r"INSURANCE|ASURANSI",
    "cif_value": r"CIF\b",
    "": r"TARE\b|VGM\b|VOLUME|CBM\b|M3\b|MEASUREMENT|PAGE\b|PRICE|QTY|QUANTITY|CFR\b|C&F\b",
}
_TOTAL = r"(?<!SUB)(?<!SUB[ -])(?<!PAGE )TOTALS?\b|\bJUMLAH"
_COUNTED = re.compile(rf"{NUMBER}\s*(?:{'|'.join(PACKAGE_UNITS | KILOGRAMS)}|CBM|M3)\b")  # here the word is a unit, not a label
_CURRENCY = re.compile(rf"(?<![A-Z])(?:{'|'.join(CURRENCIES)}|US\$)(?![A-Z])")
_CONTAINER = re.compile(r"(?<![A-Za-z0-9])(?!SEAL|TELP)([A-Z]{4}[\s-]?[0-9]{3}[\s-]?[0-9]{3}[\s-]?[0-9])(?![0-9])")


# What counts as a letter but shows nothing, and NUL, which PostgreSQL cannot store
_UNSEEN = dict.fromkeys(map(ord, "\x00\u115f\u1160\u2800\u3164\uffa0"))


class _Bad(Exception):  # noqa: N818
    """No safe value; the text is the reason."""


class EditRefused(Exception):  # noqa: N818
    """What a person typed cannot be saved; the text is for that person."""


def edited_value(key: str, typed: Any, currency: str | None = None) -> tuple[Any, str | None]:
    """(value, note) in the same fixed form as a checked answer. A person may overrule where a value stands in the
    document, but a value that can be read in two ways is refused."""
    try:
        if not all(item.replace("\n", " ").replace("\t", " ").isprintable() for item in _items(typed)):
            raise EditRefused("The text has a character that cannot be seen. Type it again without copying.")
        items = _texts(key, typed)
        if key in NUMBERS and len(items[0]) > 30:
            raise _Bad("not_a_number")
        if currency and items[0].upper().startswith(currency + " "):
            items[0] = items[0][4:]
        if key.endswith("_value") and re.search(r"[^0-9.,\s-]", items[0]):  # the currency has its own field
            raise _Bad("money_unit")
        value, reason, note, _ = _clean(key, items, [])
        if reason and reason != "other_number":
            raise _Bad(reason)
    except _Bad as bad:
        raise EditRefused(REASONS[str(bad)]) from bad
    return value, note


def _items(raw: Any) -> list[str]:
    return raw if isinstance(raw, list) else [raw]


def check_extraction(doc_type: str, answers: dict[str, FieldValue], pages: list[Page]) -> dict[str, FieldValue]:
    """Check what a provider gave. Why it gave nothing, or what it doubts, says more than our `missing` or no reason."""
    checked = check_document(doc_type, {key: field.value for key, field in answers.items()}, pages,
                             {key: field.page for key, field in answers.items()})
    if "line_items" in answers:
        raw = answers["line_items"]
        try:
            rows = clean_items(doc_type, raw.value)
            checked["line_items"] = replace(raw, value=rows, reason=raw.reason or "items", source="image"
                                            if any(p.kind == "image" for p in pages) else "text_layer")
        except ValueError:
            checked["line_items"] = replace(raw, value=None, reason=raw.reason or "invalid_items")
    return {key: replace(field, reason=answers[key].reason)
            if key in answers and answers[key].reason and field.reason in (None, "missing") else field
            for key, field in checked.items()}


def check_document(doc_type: str, raw_fields: dict[str, Any], pages: list[Page],
                   read_on: dict[str, int | None] | None = None) -> dict[str, FieldValue]:
    """Clean the raw answer of one document. Every expected key comes back; unknown keys are dropped.

    read_on: the page that each value was read from. In a document with a scanned page a value passes only when that
    page is known and typed, also when the same text is printed on another page."""
    read_on = read_on or {}
    return {key: _check(key, raw_fields.get(key), pages, read_on.get(key)) for key in KEYS[doc_type]}


def _check(key: str, raw: Any, pages: list[Page], read_on: int | None) -> FieldValue:
    typed = [page for page in pages if page.kind == "text"]
    if len(typed) < len(pages) and read_on not in {page.number for page in typed}:
        typed = []
    source = "text_layer" if typed else "image"
    try:
        items = _texts(key, raw)
        value, reason, note, printed = _clean(key, items, typed)
    except _Bad as bad:
        return FieldValue(None, page=read_on, reason=str(bad), source=source)

    if key.endswith("_value"):
        currencies = _currencies(items[0])
        if len(currencies) == 1:
            note = next(iter(currencies))
    field = FieldValue(value, page=read_on, reason=reason, note=note, source=source)
    if not typed:
        return replace(field, reason=reason or "read_from_image")
    places = [[(page, i) for page in typed for i in _find(key, page.words, text)] for text in printed]
    if not all(places):
        return replace(field, reason=reason or "not_in_text")
    if key.endswith("_value"):
        nearby = {code for page, i in places[0] for code in _currencies(*(w.text for w in _beside(page.words, i)))}
        codes = nearby or _currencies(*(page.text for page in typed))
        if len(codes) == 1:
            field = replace(field, note=next(iter(codes)))
        elif len(nearby) > 1:
            reason = reason or "other_currency"
    return replace(field, page=places[0][0][0].number, reason=reason or _wrong_place(key, items[0], value, places, typed))


def _wrong_place(key: str, text: str, value: Any, places: list[list[tuple[Page, int]]], pages: list[Page]) -> str | None:
    """The value is printed, but does its place in the document say that it is this value?"""
    if key == "container_numbers":
        if any({_label_kind(key, page.words, i) for page, i in spots} == {"other"} for spots in places):
            return "other_number"
        return "container_missing" if _other_containers(value, pages) else None
    if key == "currency" and len(_currencies(*(page.text for page in pages))) < 2:
        return None
    if key in NUMBERS:
        kinds = {_figure_kind(key, page.words, i) for page, i in places[0]}
    elif key in _LABELS:
        kinds = {_label_kind(key, page.words, i) for page, i in places[0]}
    else:
        return None
    if "own" not in kinds:
        if key == "currency":
            return "other_currency"
        return "not_the_total" if "item" in kinds else "other_number" if "other" in kinds else "label_not_found"
    if key == "total_packages" and _larger_count(int(value.split()[0]), pages):
        return "not_the_total"
    claimed = _currencies(text)
    if claimed and key in NUMBERS and not any(_fits_currency(claimed, page, i, pages) for page, i in places[0]):
        return "other_currency"
    return None


def _fits_currency(claimed: set[str], page: Page, place: int, pages: list[Page]) -> bool:
    """The currency in the answer is the one beside the number, or else the only one in the document."""
    beside = _currencies(" ".join(word.text for word in _beside(page.words, place)))
    return claimed == beside or (not beside and claimed == _currencies(*(page.text for page in pages)))


def _texts(key: str, raw: Any) -> list[str]:
    """The answer as a list of texts, or _Bad for a missing answer or a type that was not asked for."""
    if raw is None or raw == []:
        raise _Bad("missing")
    items = raw if key in LISTS and isinstance(raw, list) else [raw]
    if key in LISTS and isinstance(raw, str):
        items = re.split(r"[,;\n]", raw[: MAX_LENGTH * MAX_ITEMS])
    if len(items) > MAX_ITEMS:
        raise _Bad("wrong_type")
    texts = []
    for item in items:
        if isinstance(item, bool) or not isinstance(item, str | int | float):
            raise _Bad("wrong_type")
        if (isinstance(item, float) and not math.isfinite(item)) or (isinstance(item, int) and abs(item) >= 10**30):
            raise _Bad("wrong_type")
        text = " ".join(str(item).translate(_UNSEEN).encode("utf-8", "replace").decode().split())
        if len(text) > MAX_LENGTH:
            raise _Bad("wrong_type")
        if any(map(str.isalnum, text)) and text.casefold() not in {"null", "none", "n/a"}:
            texts.append(text)
    if not texts:
        raise _Bad("missing")
    return texts


def _clean(key: str, items: list[str], pages: list[Page]) -> tuple[Any, str | None, str | None, list[str]]:
    """(value, reason, note, texts that must be printed in the document)."""
    text = items[0]
    if key == "container_numbers":
        found = [_container(item) for item in items]
        numbers = list(dict.fromkeys(number for number, _ in found))
        seals = ", ".join(f"seal {seal}" for _, seal in found if seal)
        return numbers, None, seals or None, numbers
    if key == "hs_codes":
        codes = [re.fullmatch(r"(?:HS(?: CODE)?[\s.:]*)?([0-9]{4}(?:[. ]?[0-9]{2}){0,4})", item.upper()) for item in items]
        if not all(codes):
            raise _Bad("hs_shape")
        codes = list(dict.fromkeys(code[1] for code in codes))
        return codes, None, None, codes
    if key == "total_packages":
        return *_packages(text), None, [text]
    if key in NUMBERS:
        return *_amount(key, text, pages), None, [re.search(NUMBER, text)[0]]
    if key in DATES:
        return _date(text), None, None, [text]
    if key == "currency":
        if text.upper() not in CURRENCIES:
            raise _Bad("currency_code")
        return text.upper(), None, None, [text]
    if key == "incoterms" and not re.match(rf"(?:{INCOTERMS})\b", text.upper()):
        raise _Bad("incoterms_code")
    booking = key in _LABELS and re.match(r"BK[\s-]?\d", text.upper())
    return text, "other_number" if booking or (key in _NOT and _is_date(text)) else None, None, [text]


def _container(text: str) -> tuple[str, str | None]:
    match = re.fullmatch(r"([A-Z]{4}[\s-]*(?:[0-9][\s-]*){7})(.*)", text.upper())
    if not match:
        raise _Bad("container_shape")
    number, rest = re.sub(r"[\s-]", "", match[1]), match[2]
    if not rest:
        return number, None
    seal = re.fullmatch(r"[\s/,:|-]*(?:SEAL(?:\s*NO)?[\s.:]*)?([A-Z]{0,4}[\s-]?[0-9]{4,10})", rest)
    # an eighth digit is a misread number, and a second container must not get lost as a "seal"
    if not seal or rest[0].isdigit() or re.fullmatch(r"[A-Z]{4}[\s-]?[0-9]{7}", seal[1]):
        raise _Bad("container_shape")
    return number, seal[1]


def _packages(text: str) -> tuple[str, str | None]:
    match = re.fullmatch(rf"({NUMBER})\s*([A-Z]+)\.?", text.upper())
    if not match or match[2] not in PACKAGE_UNITS:
        raise _Bad("package_unit")
    number = parse_number(match[1])
    if number.value is None or number.value < 1 or number.value % 1:
        raise _Bad("ambiguous_number")
    return f"{int(number.value)} {match[2]}", "ambiguous_number" if number.ambiguous else None


def _amount(key: str, text: str, pages: list[Page]) -> tuple[str, str | None]:
    match = re.search(NUMBER, text)
    if not match:
        raise _Bad("not_a_number")
    unit = (text[: match.start()] + text[match.end() :]).upper().strip(" .:")
    if key.endswith("_weight"):
        printed = " ".join(word.text for page in pages for word in page.words).upper()
        with_unit = unit and any(_find("total_packages", page.words, text) for page in pages)
        if unit not in KILOGRAMS | {""} or (OTHER_WEIGHTS.search(printed) and not with_unit):
            raise _Bad("weight_unit")
        if unit and pages and not IN_KILOGRAMS.search(printed):  # the model made it up
            raise _Bad("weight_unit")
    elif unit not in MONEY_SIGNS:
        raise _Bad("money_unit")
    number = parse_number(text)
    if number.value is None:
        raise _Bad("ambiguous_number")
    return format(number.value, "f"), "ambiguous_number" if number.ambiguous else None


def _date(text: str) -> str:
    """ISO date. 08/01/2022 can be January or August, so a person decides."""
    if match := re.fullmatch(r"([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})", text):
        year, month, day = map(int, match.groups())
    elif match := re.fullmatch(r"([0-9]{1,2})[\s/.-]+([A-Za-z]{3})[a-z]*[\s/.,-]+([0-9]{4})", text, re.I):
        day, month, year = int(match[1]), MONTHS.get(match[2].lower(), 0), int(match[3])
    elif match := re.fullmatch(r"([A-Za-z]{3})[a-z]*\.? ([0-9]{1,2}),? ([0-9]{4})", text, re.I):
        month, day, year = MONTHS.get(match[1].lower(), 0), int(match[2]), int(match[3])
    elif match := re.fullmatch(r"([0-9]{1,2})[/.-]([0-9]{1,2})[/.-]([0-9]{4})", text):
        day, month, year = map(int, match.groups())
        if month > 12:
            day, month = month, day
        elif day <= 12 and day != month:
            raise _Bad("ambiguous_date")
    else:
        raise _Bad("ambiguous_date")
    try:
        return date(year, month, day).isoformat()
    except ValueError as error:
        raise _Bad("ambiguous_date") from error


def _is_date(text: str) -> bool:
    return re.fullmatch(r"[0-9]{1,4}[\s/.-]+(?:[0-9]{1,2}|[A-Za-z]{3,9})[\s/.,-]+[0-9]{1,4}", text) is not None


# --- the text layer ---

@lru_cache(20_000)  # the same words are compared for every field
def _letters(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).upper()


def _find(key: str, words: tuple[Word, ...], text: str) -> list[int]:
    """Where `text` is printed: index of the first word of each place. Only whole words count, so a cut-off number
    is not found. Amounts keep their separators; other values are compared by letters and digits only."""
    if key in NUMBERS:
        def form(word: str) -> str:
            return re.sub(r"\s", "", word).strip("():;,").upper()
    else:
        form = _letters
    tokens = [(i, form(part)) for i, word in enumerate(words)
              for part in (word.text.split("/") if key == "container_numbers" else [word.text])]
    tokens = [(i, token) for i, token in tokens if token]
    target = form(text)
    places = []
    for start, (index, _) in enumerate(tokens):
        joined = ""
        for last, token in tokens[start:]:
            joined += token
            if not target.startswith(joined):
                break
            if joined == target:
                if key not in NUMBERS or not (_grouped(words, index - 1) or _grouped(words, last)):
                    places.append(index)
                break
    if not places and key in NUMBERS and key != "total_packages":  # "USD13,600.00", or 13600.00 for 13,600.00
        wanted = parse_number(text).value
        places = [i for i, word in enumerate(words) if wanted is not None and parse_number(word.text).value == wanted
                  and not (_grouped(words, i - 1) or _grouped(words, i))]
    return places


def _grouped(words: tuple[Word, ...], i: int) -> bool:
    """Do word i and the next one form one number with a space for thousands, such as "4 705.93"?"""
    if not 0 <= i < len(words) - 1:
        return False
    first, second = words[i], words[i + 1]
    return (abs(first.y0 - second.y0) < 2 and 0 <= second.x0 - first.x1 < (first.y1 - first.y0) / 2
            and re.search(r"(?:^|\D)[0-9]{1,3}$", first.text) is not None
            and re.match(r"[0-9]{3}(?:\D|$)", second.text) is not None)


def _label_kind(key: str, words: tuple[Word, ...], place: int) -> str | None:
    """Does the label left of the value, or else above it, name this field or another one?"""
    value = words[place]
    height = value.y1 - value.y0
    middle = (value.y0 + value.y1) / 2
    left = [w for w in words if w.y0 < middle < w.y1 and w.x1 <= value.x0 + 1]
    above = [w for w in words if -height / 2 < value.y0 - w.y1 < height and w.x0 >= value.x0 - height / 2]
    for label in (_phrase(sorted(left, key=lambda w: -w.x0), height), _phrase(sorted(above), height)):
        if key in _NOT and re.search(_NOT[key], label):
            return "other"
        if re.search(rf"\b(?:{_LABELS[key]})", label):
            return "own"
        if any(re.search(rf"\b(?:{pattern})", label) for pattern in _LABELS.values()):
            return "other"
    return None


def _phrase(words: list[Word], height: float) -> str:
    """The words from the nearest one on, up to the first wide gap: one label, not the whole line."""
    phrase = words[:1]
    for word in words[1:]:
        if max(phrase[-1].x0 - word.x1, word.x0 - phrase[-1].x1) > height:
            break
        phrase.append(word)
    return " ".join(word.text for word in sorted(phrase)).upper()


def _figure_kind(key: str, words: tuple[Word, ...], place: int) -> str | None:
    """What the row or else the column says about a number: "own", "other", "item" (one line, not the total) or None."""
    value = words[place]
    height = value.y1 - value.y0
    left = " ".join(w.text for w in _row(words, value) if w.x1 <= value.x0 + 1).upper()
    in_total_row = re.search(_TOTAL, left) is not None
    if kind := _figure_label(key, left):
        return kind
    if in_total_row and key == "total_packages":
        return "own"

    unit = [w for w in _row(words, value) if 0 <= w.x0 - value.x1 < height]
    x0, x1 = value.x0, max([value.x1, *(w.x1 for w in unit[:1])])
    column = [w for w in words if w.x0 < x1 and w.x1 > x0]
    for word in sorted((w for w in column if w.y1 - value.y0 < height / 2), key=lambda w: -w.y1):
        row = _row(words, word)
        i = row.index(word)
        label = _phrase([*row[i::-1]], height / 2) + " " + _phrase(row[i:], height / 2).partition(" ")[2]
        kind = _figure_label(key, label) or ("other" if key.endswith("_value") and re.search("AMOUNT|TOTAL", label) else None)
        if kind == "own" and not in_total_row and any(
                w.y0 > word.y0 and w is not value and re.fullmatch(NUMBER, w.text) for w in column):
            return "item"
        if kind:
            return kind
    return None


def _figure_label(key: str, text: str) -> str | None:
    """The last label in `text`, when no other number stands behind it."""
    text = _COUNTED.sub("#", text)
    found = [(match.start(), match.end(), name) for name, pattern in _FIGURES.items()
             for match in re.finditer(rf"(?<![A-Z])(?:{pattern})", text)]
    if not found or re.search("[0-9#]", text[max(found)[1]:]):
        return None
    return "own" if max(found)[2] == key else "other"


def _row(words: tuple[Word, ...], word: Word) -> list[Word]:
    middle = (word.y0 + word.y1) / 2
    return sorted(w for w in words if w.y0 < middle < w.y1)


def _beside(words: tuple[Word, ...], place: int) -> list[Word]:
    value = words[place]
    gap = value.y1 - value.y0
    return [w for w in _row(words, value) if w.x0 - value.x1 < gap and value.x0 - w.x1 < gap]


def _currencies(*texts: str) -> set[str]:
    return {code.replace("US$", "USD") for text in texts for code in _CURRENCY.findall(text.upper())}


def _larger_count(count: int, pages: list[Page]) -> bool:
    """Is a larger number of packages printed, or a total row without this number but with a larger one?"""
    def number(word: Word) -> float:
        match = re.fullmatch(rf"\(?({NUMBER})\)?({'|'.join(PACKAGE_UNITS)})?", word.text.upper())
        return float(parse_number(match[1]).value or 0) if match else 0

    for page in pages:
        for word in page.words:
            if number(word) > count:
                row = _row(page.words, word)
                after = row[row.index(word) + 1 :][:1]
                if word.text[-1:].isalpha() or (after and _letters(after[0].text) in PACKAGE_UNITS):
                    return True
            if re.search(_TOTAL, word.text.upper()):  # also "Gross Wt Total", which says nothing about packages
                row = _row(page.words, word)
                numbers = [number(w) for w in row]
                label = " ".join(w.text for w, n in zip(row, numbers, strict=True) if not n).upper()
                if _figure_label("total_packages", label) != "other" and count not in numbers and max(numbers) > count:
                    return True
    return False


def _other_containers(numbers: list[str], pages: list[Page]) -> bool:
    """Does the text show a container number that is not in the answer? A B/L number can have the same shape."""
    for page in pages:
        for printed in _CONTAINER.findall(" ".join(word.text for word in page.words)):
            number = re.sub(r"[\s-]", "", printed)
            if number not in numbers and "own" not in {
                    _label_kind("bl_number", page.words, i) for i in _find("container_numbers", page.words, number)}:
                return True
    return False
