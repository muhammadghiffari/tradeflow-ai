"""Turn an uploaded file into pages: words where the PDF really has text, a picture for everything else."""

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NamedTuple

import pymupdf
from PIL import Image, ImageOps

from ..intake.service import PDF_LOCK
from .schema import LONGEST_EDGE, fit

MIN_CHARACTERS = 50  # a page with fewer letters and digits has no usable text layer


class Word(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float
    text: str


@dataclass(frozen=True)
class Page:
    number: int
    text: str
    image: bytes | None  # JPEG in the size the olmOCR models were trained on
    kind: Literal["text", "image"]
    words: tuple[Word, ...] = ()  # as the reader sees them: page rotation is applied


def read_pages(path: Path) -> list[Page]:
    content = path.read_bytes()
    if not content.startswith(b"%PDF-"):
        with Image.open(io.BytesIO(content), formats=("PNG", "JPEG")) as image:
            return [Page(1, "", _jpeg(ImageOps.exif_transpose(image)), "image")]  # a phone photo may lie on its side
    with PDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as doc:
        return [_read(page) for page in doc]


def _read(page: pymupdf.Page) -> Page:
    zoom = LONGEST_EDGE / max(page.rect.width, page.rect.height)  # not a fixed dpi: a page can be metres wide
    pixels = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    image = _jpeg(Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples))
    if _is_picture(page):
        return Page(page.number + 1, "", image, "image")
    words = tuple(Word(*word[:5]) for word in page.get_text("words"))
    if page.rotation:
        words = tuple(Word(*(pymupdf.Rect(word[:4]) * page.rotation_matrix), word.text) for word in words)
    return Page(page.number + 1, page.get_text("text", sort=True), image, "text", words)


def _is_picture(page: pymupdf.Page) -> bool:
    if sum(char.isalnum() for char in page.get_text()) < MIN_CHARACTERS:
        return True
    if any(span["type"] == 3 for span in page.get_texttrace()):  # invisible text: a scan with an OCR layer
        return True
    area = page.cropbox if page.rotation else page.rect
    covered = sum(abs(pymupdf.Rect(info["bbox"]) & pymupdf.Rect(0, 0, area.width, area.height))
                  for info in page.get_image_info())
    return covered > abs(page.rect) / 2


def _jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    fit(image).save(out, "JPEG", quality=95)
    return out.getvalue()
