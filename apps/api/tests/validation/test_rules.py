"""Every rule, through the real validation_rules.json, on fields really extracted from the two fictional sets."""

import asyncio
import hashlib
import json
from functools import cache

import pytest

from src.config import REPO, settings
from src.modules.extraction.checks import check_document
from src.modules.extraction.pages import read_pages
from src.modules.extraction.providers import provider_for
from src.modules.extraction.schema import KEYS
from src.modules.extraction.service import Field
from src.modules.intake.service import Document
from src.modules.validation.service import FieldRef, batch_data, readiness, validate

from ..extraction.test_flow import HAPPY, REJECTED, SETS

RULES_FILE = REPO / "packages/db/validation_rules.json"
RULES = {rule["id"]: rule for rule in json.loads(RULES_FILE.read_text(encoding="utf-8"))["rules"]}
BL, PL, INV = "bill_of_lading", "packing_list", "invoice"


@cache
def extracted(folder, doc_type, name):
    path = SETS / folder / name
    pages = read_pages(path)
    answer = asyncio.run(provider_for(doc_type, hashlib.sha256(path.read_bytes()).hexdigest()).extract(pages))
    return check_document(doc_type, {key: field.value for key, field in answer.fields.items()}, pages)


def rows(folder="CIPL_HappyPath_CDP_01", names=HAPPY, status=None, **changes):
    """The set as rows of the fields table. invoice__cif_value="1" is what a person typed in that field."""
    pairs = []
    for doc_type, name in names.items():
        for key, field in extracted(folder, doc_type, name).items():
            row = Field(key=key, value=field.value, note=field.note, status=(status or {}).get((doc_type, key), field.status))
            if f"{doc_type}__{key}" in changes:
                row.value, row.status = changes.pop(f"{doc_type}__{key}"), "edited"
            pairs.append((Document(doc_type=doc_type), row))
    assert not changes, "unknown field in the test"
    return pairs


def check(**changes):
    return validate(batch_data(rows(**changes)))


def refs(finding):
    return [(ref.doc_type, ref.key) for ref in finding.fields]


# One value that breaks each active rule, and one other form that must still pass
CASES = {
    "CV001": ({"invoice__hs_codes": ["84807900", "731990"]}, {"invoice__hs_codes": ["8480.79.00", "8480 71 90"]}),
    "CV002": ({"invoice__cif_value": "156300.00"}, {"invoice__cif_value": "156200.00"}),  # 0.54% and 0.48%
    "CV003": ({"invoice__importer_nib": "812001234567"}, {"invoice__importer_nib": "8120 0123 45678"}),
    "CV004": ({"invoice__importer_npwp": "01.234.567.8-407.00"}, {"invoice__importer_npwp": "0012345678407000"}),
    "CV005": ({"bill_of_lading__container_numbers": ["MRKU1234567", "MRKU234567", "MRKU3456789"]}, {}),
    "CV006": ({"packing_list__bl_number": "MAEU-CT-08843"}, {"packing_list__bl_number": "maeu ct 08842"}),
    "CV007": ({"packing_list__gross_weight": "16080.0"}, {"packing_list__gross_weight": "16090.0"}),  # 1.05%, 0.98%
    "CV008": ({"packing_list__total_packages": "479 CARTONS"}, {"packing_list__total_packages": "480 CTNS"}),
    "CV011": ({"bill_of_lading__port_of_loading": "NINGBO, CHINA"}, {"bill_of_lading__port_of_loading": "HAIPHONG (VNHPH)"}),
    "CV012": ({"packing_list__container_numbers": ["MRKU1234567", "MRKU2345678"]},
              {"packing_list__container_numbers": ["MRKU3456789", "MRKU1234567", "MRKU2345678"]}),
    "CV013": ({"invoice__importer_name": "PT PERUSAHAAN LAIN"}, {"invoice__importer_name": "Pt Cakra Manufaktur  Indonesia"}),
    "CV014": ({"packing_list__exporter_name": "OTHER TRADING LTD"}, {}),
    "CV015": ({"packing_list__total_packages": "480 PLTS"}, {}),
    "CV016": ({"packing_list__net_weight": "16251"}, {"packing_list__net_weight": "16250"}),
    "CV017": ({"invoice__currency": "EUR"}, {}),
}


def test_every_active_rule_has_a_case():
    assert set(CASES) == {rule_id for rule_id, rule in RULES.items() if rule["active"]}


def test_inactive_rules_say_why_and_the_other_rules_are_all_there():
    assert {rule_id for rule_id, rule in RULES.items() if not rule["active"]} == {"CV009", "CV010"}
    assert all(rule["reason"] for rule in RULES.values() if not rule["active"])
    assert set(RULES) == {f"CV{number:03}" for number in range(1, 18)}


@pytest.mark.parametrize("rule_id", [rule_id for rule_id, rule in RULES.items() if rule["active"]])
def test_every_active_rule_reads_fields_that_are_extracted(rule_id):
    known = {key for keys in KEYS.values() for key in keys}
    rule = RULES[rule_id]
    assert {*rule["fields"], *([rule["total"]] if "total" in rule else [])} <= known


@pytest.mark.parametrize("rule_id", CASES)
def test_rule_fails(rule_id):
    # a container number that is wrong in one document also differs from the other document
    found = {finding.rule_id: finding for finding in check(**CASES[rule_id][0])}
    assert set(found) - ({"CV012"} if rule_id == "CV005" else set()) == {rule_id}
    assert found[rule_id].severity == RULES[rule_id]["severity"]
    [changed] = CASES[rule_id][0]
    assert tuple(changed.split("__")) in refs(found[rule_id])


@pytest.mark.parametrize("rule_id", CASES)
def test_rule_passes(rule_id):
    assert check(**CASES[rule_id][1]) == []


@pytest.mark.parametrize("change,message", [
    ("CV001", "The invoice says HS code 731990. An HS code must have exactly 8 digits. Only the number of digits is "
              "checked, not whether the code is in the official tariff list (BTKI)."),
    ("CV002", "The invoice says CIF value 156300.00, but FOB value 150625.00 + freight value 4500.00 + insurance value "
              "325.00 = 155450.00. The CIF value must equal FOB + freight + insurance, within 0.5%."),
    ("CV008", "The package count is not the same: the bill of lading says 480 CTNS; the packing list says 479 CARTONS. "
              "The package count must be the same on the bill of lading and the packing list."),
    ("CV012", "The container numbers are not the same: the bill of lading says MRKU1234567, MRKU2345678, MRKU3456789; "
              "the packing list says MRKU1234567, MRKU2345678. The bill of lading and the packing list must name the "
              "same containers, in any order."),
])
def test_the_message_tells_a_clerk_which_document_says_what(change, message):
    assert [finding.message for finding in check(**CASES[change][0])] == [message]


@pytest.mark.parametrize("value", ["812001234567O", "NIB8120012345678", "81200123456789", "٨١٢٠٠١٢٣٤٥٦٧٨", "8120012345678\n1"])
def test_only_separators_are_ignored_in_a_nib(value):
    assert [finding.rule_id for finding in check(invoice__importer_nib=value)] == ["CV003"]


@pytest.mark.parametrize("value", ["TOKYO, JAPAN", "TOKYO", "CNNGB1", "NINGBO (CNN)", "NINGBO (cnngb)"])
def test_a_port_name_is_not_taken_for_a_port_code(value):
    assert [finding.rule_id for finding in check(bill_of_lading__port_of_loading=value)] == ["CV011"]


# --- missing input ---

@pytest.mark.parametrize("field,value,rule_id,severity", [
    ("packing_list__bl_number", None, "CV006", "NOT_CHECKED"),
    ("bill_of_lading__gross_weight", None, "CV007", "NOT_CHECKED"),
    ("packing_list__total_packages", "", "CV008", "NOT_CHECKED"),
    ("invoice__freight_value", None, "CV002", "NOT_CHECKED"),
    ("invoice__freight_value", "unknown", "CV002", "NOT_CHECKED"),
    ("invoice__importer_nib", None, "CV003", "ERROR"),  # the declaration itself needs these
    ("invoice__importer_npwp", " ", "CV004", "ERROR"),
    ("invoice__hs_codes", [], "CV001", "ERROR"),
    ("bill_of_lading__port_of_discharge", None, "CV011", "ERROR"),
])
def test_a_missing_input_is_reported_as_not_checked(field, value, rule_id, severity):
    [finding] = check(**{field: value})
    assert (finding.rule_id, finding.severity) == (rule_id, severity)
    assert finding.message.startswith("Not checked: ")
    assert refs(finding) == [tuple(field.split("__"))]


def test_a_stored_number_means_what_the_declaration_sends():
    """16.250 in the table is sent as 16.25, so it must differ from 16250 here."""
    assert [(f.rule_id, f.severity) for f in check(packing_list__gross_weight="16.250")] == [
        ("CV007", "ERROR"), ("CV016", "ERROR")]


def test_a_zero_is_a_value():
    assert check(invoice__insurance_value="0", invoice__cif_value="155125.00") == []
    assert [f.rule_id for f in check(**{f"invoice__{key}_value": "0" for key in ("fob", "freight", "insurance")})] == ["CV002"]
    assert check(**{f"invoice__{key}_value": "0" for key in ("fob", "freight", "insurance", "cif")}) == []


# --- readiness ---

def ready(pairs):
    batch = batch_data(pairs)
    return readiness(validate(batch), batch)


def test_the_happy_set_is_ready_once_its_fields_are_confirmed():
    place = (PL, "gross_weight")
    waiting = ready(rows(status={place: "needs_check"}))
    assert (waiting.status, waiting.open_fields, waiting.findings) == ("blocked", [FieldRef(*place)], [])

    done = ready(rows(status={place: "confirmed"}))
    assert (done.status, done.open_fields, done.findings) == ("ready", [], [])


def test_the_rejected_set_is_blocked_by_the_four_mistakes_of_its_ground_truth():
    result = ready(rows("CIPL_Rejected_CDP_01", REJECTED))
    truth = json.loads((SETS / "CIPL_Rejected_CDP_01/CIPL_Rejected_GroundTruth.json").read_text(encoding="utf-8"))
    assert (result.status, result.open_fields) == ("blocked", [])
    found = {finding.rule_id: finding for finding in result.findings}
    # the ground truth uses the rule numbers of v5: package count, CIF, HS code, NIB
    assert set(found) == {"CV008", "CV002", "CV001", "CV003"}
    assert len(found) == len(truth["deliberate_failures"])
    assert {finding.severity for finding in result.findings} == {"ERROR"}
    fields = truth["ceisa_fields"]
    for rule_id, facts in {"CV008": [fields["jumlahKemasan_bl"], fields["jumlahKemasan_pl_sum"]],
                           "CV002": [f"{fields['cif_stated']:.2f}", f"{fields['cif_computed']:.2f}"],
                           "CV001": [fields["hs_code"]], "CV003": [fields["nibEntitas"]]}.items():
        assert all(str(fact) in found[rule_id].message for fact in facts), found[rule_id].message


def test_the_rejected_set_is_ready_after_a_person_corrected_it():
    fixed = rows("CIPL_Rejected_CDP_01", REJECTED, bill_of_lading__total_packages="480 CTNS", invoice__cif_value="14618.00",
                 invoice__importer_nib="8120012345670", invoice__hs_codes=["73199000"])
    assert ready(fixed).status == "ready"


def test_unresolved_null_blocks_even_without_error():
    result = ready(rows(bill_of_lading__container_numbers=["BAD"], packing_list__container_numbers=["BAD"],
                        packing_list__bl_number=None))
    assert (result.status, [f.severity for f in result.findings]) == ("blocked", ["WARNING", "WARNING", "NOT_CHECKED"])


def test_a_batch_without_its_fields_is_never_ready():
    nothing = ready([])
    assert nothing.status == "blocked"
    assert len(nothing.open_fields) == sum(map(len, KEYS.values()))
    assert ready(rows()[:-1]).open_fields == [FieldRef(INV, "hs_codes")]


# --- the rules come from the file ---

def edited_rules(tmp_path, monkeypatch, rule_id, **changes):
    content = json.loads(RULES_FILE.read_text(encoding="utf-8"))
    next(rule for rule in content["rules"] if rule["id"] == rule_id).update(changes)
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    monkeypatch.setattr(settings, "VALIDATION_RULES_PATH", str(path))


@pytest.mark.parametrize("rule_id,changes,field,value", [
    ("CV007", {"tolerance_pct": 0.1}, "packing_list__gross_weight", "16200.0"),
    ("CV003", {"regex": "[0-9]{12}"}, "invoice__importer_nib", "8120012345678"),
])
def test_a_changed_rule_file_changes_the_result(rule_id, changes, field, value, tmp_path, monkeypatch):
    assert check(**{field: value}) == []
    edited_rules(tmp_path, monkeypatch, rule_id, **changes)
    assert [finding.rule_id for finding in check(**{field: value})] == [rule_id]


def test_severity_comes_from_the_file_and_a_wrong_one_is_an_error(tmp_path, monkeypatch):
    edited_rules(tmp_path, monkeypatch, "CV008", severity="WARNING")
    assert [f.severity for f in check(packing_list__total_packages="1 CTN")] == ["WARNING"]
    edited_rules(tmp_path, monkeypatch, "CV008", severity="error")
    with pytest.raises(ValueError, match="error"):
        check(packing_list__total_packages="1 CTN")


# --- shadow compact review ---

VALID_CONTAINER = "CSQU3054383"


def clean(**changes):
    """The happy set with real digital metadata and valid ISO 6346 container check digits."""
    pairs = rows(**{"bill_of_lading__container_numbers": [VALID_CONTAINER],
                    "packing_list__container_numbers": [VALID_CONTAINER], **changes})
    for document, field in pairs:
        document.filename = f"{document.doc_type}.pdf"
        document.sha256 = hashlib.sha256(document.doc_type.encode()).hexdigest()
        document.mime = "application/pdf"
        document.size = 1
        document.warning = None
        field.source = "text_layer"
        field.page = 1
        field.reason = None
        document.page_kinds = ["text"]
        if field.status == "edited":
            field.status = "ok"
    return pairs


def explains(result, *words):
    text = " ".join(result.reasons).lower()
    return any(word in text for word in words)


def test_compact_review_is_eligible_for_a_clean_digital_batch():
    result = ready(clean())
    assert (result.status, result.findings) == ("ready", [])
    assert result.compact_review is True
    assert result.reasons == []


def test_compact_review_needs_zero_weight_difference_not_one_kg():
    result = ready(clean(packing_list__gross_weight="16251.0"))
    assert (result.status, result.findings) == ("ready", [])
    assert result.compact_review is False
    assert explains(result, "weight")


def test_compact_review_needs_zero_package_difference():
    result = ready(clean(packing_list__total_packages="479 CARTONS"))
    assert result.status == "blocked"
    assert [finding.rule_id for finding in result.findings] == ["CV008"]
    assert result.compact_review is False
    assert explains(result, "package")


def test_compact_review_requires_the_same_package_unit():
    result = ready(clean(packing_list__total_packages="480 PALLETS"))
    assert result.status == "blocked"
    assert result.compact_review is False
    assert explains(result, "unit", "pallet")


def test_compact_review_uses_exact_decimal_cif():
    exact = ready(clean(invoice__fob_value="100.10", invoice__freight_value="200.20",
                        invoice__insurance_value="50.00", invoice__cif_value="350.30"))
    assert (exact.status, exact.findings) == ("ready", [])
    assert exact.compact_review is True
    assert exact.reasons == []

    off = ready(clean(invoice__fob_value="100.10", invoice__freight_value="200.20",
                      invoice__insurance_value="50.00", invoice__cif_value="350.31"))
    assert (off.status, off.findings) == ("ready", [])
    assert off.compact_review is False
    assert explains(off, "cif")


def test_compact_review_uses_the_container_check_digit_without_changing_cv005():
    result = ready(clean(bill_of_lading__container_numbers=["CSQU3054380"],
                         packing_list__container_numbers=["CSQU3054380"]))
    assert (result.status, result.findings) == ("ready", [])
    assert result.compact_review is False
    assert explains(result, "check digit", "iso 6346", "bic", "container")


@pytest.mark.parametrize("container", ["CSQJ3054386", "CSQZ3054387"])
def test_compact_review_rejects_a_valid_check_digit_without_the_u_prefix(container):
    result = ready(clean(bill_of_lading__container_numbers=[container],
                         packing_list__container_numbers=[container]))
    assert (result.status, result.findings) == ("ready", [])
    assert result.compact_review is False
    assert explains(result, "container", "prefix", "iso 6346", "6346")


def test_compact_review_is_blocked_by_a_warning_without_changing_ready():
    result = ready(clean(packing_list__exporter_name="OTHER TRADING LTD"))
    assert (result.status, [finding.severity for finding in result.findings]) == ("ready", ["WARNING"])
    assert result.compact_review is False
    assert explains(result, "warning", "cv014")


def test_unresolved_null_also_blocks_compact():
    result = ready(clean(packing_list__bl_number=None))
    assert (result.status, [finding.severity for finding in result.findings]) == ("blocked", ["NOT_CHECKED"])
    assert result.compact_review is False
    assert explains(result, "not checked", "not_checked", "cv006")


@pytest.mark.parametrize("missing", ["mime", "source", "page"])
def test_compact_review_needs_complete_text_metadata(missing):
    pairs = clean()
    document, field = pairs[0]
    if missing == "mime":
        document.mime = None
    elif missing == "source":
        field.source = None
    else:
        field.page = None
    result = ready(pairs)
    assert result.status == "ready"
    assert result.compact_review is False
    assert result.reasons
    assert explains(result, "metadata", "mime", "source", "page", "text", "pdf")


def test_compact_review_rejects_an_image_page():
    pairs = clean()
    for document, field in pairs:
        if document.doc_type == PL:
            field.source = "image"
            field.reason = "read_from_image"
            field.status = "needs_check"
    result = ready(pairs)
    assert result.status == "blocked"
    assert result.compact_review is False
    assert explains(result, "image", "scan", "photo", "text")


def test_compact_review_rejects_mixed_text_and_image_pages_even_when_ready():
    pairs = clean()
    field = next(field for document, field in pairs
                 if document.doc_type == PL and field.key == "total_packages")
    field.source = "image"
    result = ready(pairs)
    assert (result.status, result.findings) == ("ready", [])
    assert result.compact_review is False
    assert explains(result, "mixed", "image", "scan", "text")


def test_compact_review_needs_all_page_metadata():
    pairs = clean()
    result = ready(pairs)
    assert result.compact_review is True
    for document, _ in pairs:
        if document.doc_type == PL:
            document.page_kinds = None
    result = ready(pairs)
    assert result.status == "ready"
    assert result.compact_review is False
    assert explains(result, "metadata", "page")


def test_compact_review_rejects_mixed_document_pages_even_when_fields_are_text_layer():
    pairs = clean()
    for document, _ in pairs:
        if document.doc_type == PL:
            document.page_kinds = ["text", "image"]
    result = ready(pairs)
    assert (result.status, result.findings) == ("ready", [])
    assert result.compact_review is False
    assert explains(result, "mixed", "image", "scan", "text", "page")


def test_generic_package_unit_needs_attention_but_is_not_a_contradiction():
    result = ready(clean(packing_list__total_packages="480 PKGS"))
    assert [(f.rule_id, f.severity) for f in result.findings] == [("CV015", "WARNING")]
    assert result.status == "ready" and not result.compact_review


@pytest.mark.parametrize("change", ["past_end", "confirmed", "null"])
def test_compact_requires_unedited_values_on_real_pages(change):
    pairs = clean()
    field = pairs[0][1]
    if change == "past_end":
        field.page = 2
    elif change == "confirmed":
        field.status = "confirmed"
    else:
        field.value = None
    assert not ready(pairs).compact_review


def test_item_reconciliation_stays_in_full_review():
    data = batch_data(clean())
    data.values[FieldRef(INV, "line_items")] = [{"sku": "A"}]
    assert not readiness([], data).compact_review
