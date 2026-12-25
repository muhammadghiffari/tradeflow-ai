"""Recorded answers for known fictional files, for tests and the public demo. It never guesses (D11)."""

import json
from pathlib import Path

from ..pages import Page
from ..schema import Extraction, FieldValue

# SHA-256 -> {doc_type, fields}; typed from what is printed in the PDFs of eval/integration_fixtures
RECORDED = json.loads(Path(__file__).with_name("stub_answers.json").read_text(encoding="utf-8"))


class Stub:
    def __init__(self, doc_type: str, sha256: str) -> None:
        self.doc_type, self.sha256 = doc_type, sha256

    async def extract(self, pages: list[Page]) -> Extraction:
        recorded = RECORDED.get(self.sha256)
        if recorded is None or recorded["doc_type"] != self.doc_type:
            return Extraction.failed(self.doc_type, "stub_unknown_document")
        return Extraction({key: FieldValue(value, page=1) for key, value in recorded["fields"].items()})
