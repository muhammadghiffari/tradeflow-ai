"""The only place where numbers from documents are parsed (Indonesian and English formats)."""

import re
from dataclasses import dataclass
from decimal import Decimal

_SPACE = r"[ \u00a0\u202f]"
# One written number; a space joins only groups of exactly three digits ("9 750,00").
NUMBER = rf"(?:[0-9]{{1,3}}(?:{_SPACE}[0-9]{{3}}(?![0-9]))+|[0-9]+)(?:[.,][0-9]+)*"


@dataclass(frozen=True)
class ParsedNumber:
    value: Decimal | None
    ambiguous: bool  # with value None: digits are there, but no value is safe to take


def parse_number(text: str) -> ParsedNumber:
    found = list(re.finditer(NUMBER, text))
    if not found:
        return ParsedNumber(None, False)
    if len(found) > 1 or "%" in text:
        return ParsedNumber(None, True)
    before = text[: found[0].start()].rstrip()
    bracketed = before.endswith("(") and text[found[0].end() :].lstrip().startswith(")")
    if bracketed or before.endswith(("-", "\u2212", "\u2013")):  # accounting brackets, minus sign, en dash
        return ParsedNumber(None, False)
    if re.search(r"(?<![A-Za-z])[.,]$", before):
        return ParsedNumber(None, True)

    token = found[0].group()
    spaced = re.search(_SPACE, token) is not None
    token = re.sub(_SPACE, "", token)
    marks = re.findall(r"[.,]", token)
    if not marks:
        return ParsedNumber(Decimal(token), spaced)

    decimal_mark = marks[-1]
    if marks.count(decimal_mark) > 1:
        # one repeated mark can only be thousands grouping
        if len(set(marks)) == 1 and re.fullmatch(rf"[0-9]{{1,3}}(?:\{decimal_mark}[0-9]{{3}})+", token):
            return ParsedNumber(Decimal(token.replace(decimal_mark, "")), False)
        return ParsedNumber(None, True)

    whole, fraction = token.rsplit(decimal_mark, 1)
    if len(marks) == 1:
        # "1.234" may be 1234 or 1.234; documents use both, so read thousands and ask a person
        if not spaced and len(fraction) == 3 and re.fullmatch(r"[1-9][0-9]{0,2}", whole):
            return ParsedNumber(Decimal(whole + fraction), True)
    elif spaced or not re.fullmatch(rf"[0-9]{{1,3}}(?:\{marks[0]}[0-9]{{3}})+", whole):
        return ParsedNumber(None, True)
    else:
        whole = whole.replace(marks[0], "")
    return ParsedNumber(Decimal(f"{whole}.{fraction}"), False)


def parse_field(field: str, text: str | None, ambiguous: set[str]) -> float | int | None:
    """Value for an extracted field; adds the field to `ambiguous` when a person must check it."""
    number = parse_number(text or "")
    value = number.value
    fractional_count = field == "total_packages" and value is not None and value % 1 != 0
    if number.ambiguous or fractional_count:
        ambiguous.add(field)
    if value is None or fractional_count:
        return None
    return int(value) if field == "total_packages" else float(value)
