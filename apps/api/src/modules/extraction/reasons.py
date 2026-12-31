"""Why a value needs a person, as a sentence with what to do. The same text refuses a value that a person typed."""

REASONS = {
    "not_applicable": "The operator verified that this field does not apply.",
    "operator_exception": "Operator exception. This value could not be verified and was left empty.",
    # checks.py
    "items": "Verify each item, its unit and its source page before confirming.",
    "invalid_items": "Item rows are incomplete or invalid. Enter them from the document.",
    "missing": "No value was found. Type it as it is printed in the document.",
    "wrong_type": "This is not one value of a normal length. Type it as it is printed in the document.",
    "container_shape": "A container number has 4 letters and 7 digits, for example MRKU1234567. Leave out the seal number.",
    "hs_shape": "An HS code is written in digits, for example 84807900 or 8480.79.00.",
    "package_unit": "A package count needs a whole number and a package unit such as CTNS, PKGS or PALLETS, for example 480 CTNS.",
    "weight_unit": "The weight must be in KG, for example 12500.75.",
    "money_unit": "Type the amount as a number only, for example 12500.75. The currency has its own field.",
    "not_a_number": "This is not a number of a normal length. Type it like 12500.75.",
    "ambiguous_number": "This number can be read in two ways, because the dot or comma is unclear. "
                        "Type it without a thousands separator, for example 12500.75 or 1234.",
    "ambiguous_date": "This date can be read in two ways or does not exist. Type it as YYYY-MM-DD, for example 2026-06-12.",
    "currency_code": "Use the 3-letter code of a known currency, for example USD.",
    "incoterms_code": "Start with a known delivery term, for example FOB or CIF.",
    "other_number": "The document prints this value beside the label of something else, such as a booking number.",
    "label_not_found": "The value is printed in the document, but not beside a label that says what it is.",
    "not_the_total": "This looks like one line of a table, or a part, and not the total of the document.",
    "other_currency": "The currency printed beside this value, or in the document, is a different one or not clear.",
    "container_missing": "The document shows another container number that is not in this list.",
    "not_in_text": "This value is not printed in the document as it was read. Compare it with the document.",
    "read_from_image": "This was read from a scan or photo. Compare it with the document.",
    # providers
    "stub_unknown_document": "The demo mode knows only its own sample documents and did not read this one. Type the value.",
    "no_text_layer": "This page is a scan or photo, and the chosen model cannot read pictures. Type the value.",
    "page_too_long": "A page has too much text for the model, so it was not read. Type the value.",
    "page_not_read": "A page of this document could not be read, so this value may be incomplete.",
    "pages_disagree": "Two pages of this document show different values. Choose the right one.",
    "invalid_json": "The model gave an answer that cannot be used. Type the value.",
    "provider_timeout": "The model took too long to answer. Type the value.",
    "provider_error": "The model could not be reached or gave an error. Type the value.",
    "provider_not_local": "Private mode stopped this model, because it does not run on this computer. Type the value.",
    # the job
    "extraction_failed": "The document could not be read, also after several tries. Type the value.",
}
