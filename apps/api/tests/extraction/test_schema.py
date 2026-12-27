from decimal import Decimal

import pytest
from PIL import Image

from src.modules.extraction import schema
from src.modules.extraction.reasons import REASONS
from src.modules.extraction.schema import CEISAFields, FieldValue, to_declaration

from .dev_set import finetune


def test_the_model_is_asked_exactly_what_it_was_trained_on():
    trained = finetune()[0]
    for name in ("KEYS", "LISTS", "NUMBERS", "DATES", "LONGEST_EDGE"):
        assert getattr(schema, name) == getattr(trained, name)
    assert all(schema.prompt(doc_type) == trained.prompt(doc_type) for doc_type in trained.KEYS)
    photo = Image.linear_gradient("L").resize((900, 2000))
    assert schema.fit(photo).tobytes() == trained.fit(photo).tobytes()


def test_declaration_takes_each_value_from_its_document():
    declaration = to_declaration({
        "bill_of_lading": {"bl_number": "MAEU-CT-08842", "total_packages": "480 CTNS", "gross_weight": "16250.0",
                           "container_numbers": ["MRKU1234567"], "importer_name": "PT B/L"},
        "packing_list": {"net_weight": "15290.0", "gross_weight": "1", "bl_number": "OTHER"},
        "invoice": {"currency": "USD", "cif_value": "155450.00", "importer_name": "PT INVOICE"},
    })

    known = declaration.model_dump(exclude_none=True)
    assert known == {
        "bl_number": "MAEU-CT-08842", "total_packages": 480, "gross_weight": Decimal("16250.0"),
        "container_numbers": ["MRKU1234567"], "importer_name": "PT B/L", "net_weight": Decimal("15290.0"),
        "currency": "USD", "cif_value": Decimal("155450.00"),
    }


@pytest.mark.parametrize("documents", [{}, {"invoice": {}}, {"bill_of_lading": {"total_packages": None}}])
def test_nothing_is_filled_in_for_a_missing_value(documents):
    assert set(to_declaration(documents).model_dump().values()) == {None}
    assert set(CEISAFields.model_fields) >= {"bl_number", "cif_value"}


def test_a_reason_without_a_text_for_the_user_cannot_exist():
    with pytest.raises(ValueError, match="new_code"):
        FieldValue(None, reason="new_code")
    assert "extraction_failed" in REASONS  # the only reason that is stored without a FieldValue
