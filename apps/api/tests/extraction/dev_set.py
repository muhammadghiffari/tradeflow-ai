"""The 60 dev documents behind finetune/results, rebuilt read-only: exact labels, and PDFs with a text layer.

finetune/make_data.py runs unchanged with its fixed seed. Its drawing and image packages are not installed here, so a
small canvas draws the same strings with PyMuPDF and the picture damage is skipped. The scores of HASIL-V2.md (567 and
642 of 660) come out only when every label is the original one; test_checks.py asserts that.
"""
import json
import random
import sys
from functools import lru_cache
from types import ModuleType
from unittest.mock import MagicMock, patch

import pymupdf

from src.config import REPO

FINETUNE = REPO / "finetune"
_FONTS = {"Helvetica": "helv", "Times-Roman": "tiro", "Courier": "cour",
          "Helvetica-Bold": "hebo", "Times-Bold": "tibo", "Courier-Bold": "cobo"}


class _Canvas:
    pdfs: list[bytes] = []

    def __init__(self, _buffer, pagesize):
        self.doc, self.height = pymupdf.open(), pagesize[1]
        self.shape = self.doc.new_page(width=pagesize[0], height=pagesize[1]).new_shape()  # written once, in save()

    def setFont(self, font, size):  # noqa: N802
        self.font, self.size = _FONTS[font], size

    def stringWidth(self, text, font, size):  # noqa: N802
        return pymupdf.get_text_length(text, _FONTS[font], size)

    def drawString(self, x, y, text):  # noqa: N802
        self.shape.insert_text((x, self.height - y), text, fontname=self.font, fontsize=self.size)

    def drawRightString(self, x, y, text):  # noqa: N802
        self.drawString(x - pymupdf.get_text_length(text, self.font, self.size), y, text)

    def rect(self, *_):
        pass

    line = setLineWidth = rect  # noqa: N815

    def save(self):
        self.shape.commit()
        self.pdfs.append(self.doc.tobytes())


def _module(name, **content):
    module = ModuleType(name)
    module.__dict__.update(content)
    return module


@lru_cache
def finetune():
    """(schema, score, make_data) of the delivered kit, without leaving their names in sys.modules."""
    a4, letter = (595.2755905511812, 841.8897637795277), (612.0, 792.0)
    canvas = _module("reportlab.pdfgen.canvas", Canvas=_Canvas)
    stand_ins = {
        "reportlab": _module("reportlab"), "reportlab.lib": _module("reportlab.lib"),
        "reportlab.lib.pagesizes": _module("reportlab.lib.pagesizes", A4=a4, letter=letter),
        "reportlab.pdfgen": _module("reportlab.pdfgen", canvas=canvas), "reportlab.pdfgen.canvas": canvas,
        "pdf2image": MagicMock(), "numpy": MagicMock(),
    }
    with patch.dict(sys.modules, stand_ins), patch.object(sys, "path", [str(FINETUNE), *sys.path]):
        import make_data
        import schema
        import score
    return schema, score, make_data


@lru_cache
def dev_documents() -> list[dict]:
    """[{image, doc_type, answer, pdf}] in the order of the original dev.jsonl."""
    schema, _, make_data = finetune()
    _Canvas.pdfs.clear()
    rng, rows = random.Random("7-dev"), []  # noqa: S311
    picture = MagicMock(width=100, height=100, size=(100, 100))
    with patch.multiple(make_data, Image=MagicMock(), ImageDraw=MagicMock(), ImageFilter=MagicMock()):
        for i in range(60):
            doc_type = list(schema.KEYS)[i % 3]
            values = make_data.make_values(rng, doc_type, "dev")
            make_data.draw(rng, doc_type, values, "dev")
            make_data.degrade(rng, picture)  # only for the random numbers it takes
            rows.append({"image": f"dev/{i:05d}.jpg", "doc_type": doc_type, "answer": values, "pdf": _Canvas.pdfs[i]})
    return rows


@lru_cache
def saved_answers(name: str) -> dict[str, str]:
    lines = (FINETUNE / "results" / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
    return {row["image"]: row["raw"] for row in map(json.loads, lines)}
