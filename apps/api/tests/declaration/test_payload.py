"""The declaration is built from the approved data only, and refuses to guess."""

import pytest

from src.modules.declaration.payload import PayloadRefused, build
from src.modules.extraction.schema import KEYS, may_be_empty

from ..validation.test_rules import rows

AJU = "050100261200000001"
BL, PL, INVOICE = "bill_of_lading", "packing_list", "invoice"


def data(**changes):
    documents = {}
    for document, field in rows(**changes):
        documents.setdefault(document.doc_type, {})[field.key] = field.value
    return documents


def test_every_value_comes_from_the_approved_data():
    assert build(data(), AJU) == {
        "kodeDokumen": "20", "ajuNumber": AJU,
        "nomorBl": "MAEU-CT-08842", "tglBl": "2026-06-12", "nomorInvoice": "ZSI-2026-0614",
        "namaKapal": "MAERSK NINGBO", "voyageNumber": "118W",
        "pelabuhanMuat": data()[BL]["port_of_loading"], "kodePelabuhanMuat": "CNNGB",
        "pelabuhanBongkar": data()[BL]["port_of_discharge"], "kodePelabuhanBongkar": "IDJBK",
        "jumlahKemasan": 480, "beratKotor": 16250.0, "beratBersih": 15290.0,
        "nomorContainer": ["MRKU1234567", "MRKU2345678", "MRKU3456789"],
        "incoterm": data()[INVOICE]["incoterms"], "valuta": "USD",
        "nilaiFob": 150625.0, "nilaiFreight": 4500.0, "nilaiAsuransi": 325.0, "nilaiCif": 155450.0,
        "entitas": [
            {"tipeEntitas": "IMPORTIR", "namaEntitas": data()[BL]["importer_name"], "nomorIdentitas": "0012345678407000",
             "nibEntitas": "8120012345678"},
            {"tipeEntitas": "EKSPORTIR", "namaEntitas": data()[BL]["exporter_name"]}],
        "barang": [{"seriBarang": 1, "posTarif": "84807900"}],
    }


REQUIRED = [(t, key) for t, keys in KEYS.items() for key in keys if not may_be_empty(t, key)]


@pytest.mark.parametrize("doc_type,key", REQUIRED)
@pytest.mark.parametrize("empty", [None, "gone"])
def test_a_missing_required_value_stops_the_declaration_and_is_named(doc_type, key, empty):
    documents = data()
    if empty is None:
        documents[doc_type][key] = None
    else:
        del documents[doc_type][key]
    with pytest.raises(PayloadRefused, match=key.replace("_", " ")):
        build(documents, AJU)


@pytest.mark.parametrize("documents", [{}, {BL: {}, PL: {}, INVOICE: {}}])
def test_an_empty_declaration_is_never_built(documents):
    with pytest.raises(PayloadRefused):
        build(documents, AJU)


def test_what_may_be_missing_is_left_out_and_not_filled_in():
    documents = data()
    documents[BL]["container_numbers"] = None
    for key in ("fob_value", "freight_value", "insurance_value"):
        documents[INVOICE][key] = None
    built = build(documents, AJU)
    assert {"nomorContainer", "nilaiFob", "nilaiFreight", "nilaiAsuransi"}.isdisjoint(built)
    assert None not in built.values()


@pytest.mark.parametrize("printed,code", [
    ("NINGBO, CHINA (CNNGB)", "CNNGB"), ("NINGBO", None), ("NINGBO (CHINA)", "CHINA"), ("NINGBO (NGB)", None), ("TOKYO", None)])
def test_a_port_code_is_only_taken_when_it_is_printed_in_brackets(printed, code):
    documents = data()
    documents[BL]["port_of_loading"] = printed
    built = build(documents, AJU)
    assert (built["pelabuhanMuat"], built.get("kodePelabuhanMuat")) == (printed, code)


@pytest.mark.parametrize("printed,sent", [
    ("01.234.567.8-407.000", "0012345678407000"), ("0012 3456 7840 7000", "0012345678407000")])
def test_the_npwp_is_sent_with_16_digits(printed, sent):
    documents = data()
    documents[INVOICE]["importer_npwp"] = printed
    assert build(documents, AJU)["entitas"][0]["nomorIdentitas"] == sent


@pytest.mark.parametrize("doc_type,key,value,words", [
    (INVOICE, "importer_npwp", "123", "NPWP"),
    (INVOICE, "cif_value", "12345678901234567890.12", "cif value"),  # a JSON number would change it
    (BL, "total_packages", "1.234 CTNS", "total packages"),  # 1234 or 1.234
])
def test_a_value_that_cannot_be_sent_unchanged_is_refused(doc_type, key, value, words):
    documents = data()
    documents[doc_type][key] = value
    with pytest.raises(PayloadRefused, match=words):
        build(documents, AJU)


def test_every_hs_code_becomes_one_line_of_goods():
    documents = data()
    documents[INVOICE]["hs_codes"] = ["8480.79.00", "7318 15 90"]
    assert build(documents, AJU)["barang"] == [
        {"seriBarang": 1, "posTarif": "84807900"}, {"seriBarang": 2, "posTarif": "73181590"}]
