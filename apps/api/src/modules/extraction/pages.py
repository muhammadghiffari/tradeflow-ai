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
VIEW_EDGE = 1800  # pixels on the longest side of the picture that a person looks at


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
    words: tuple[Word, ...] = ()  # what a reader sees: page rotation is applied, hidden text is left out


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
    picture = Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)
    image = _jpeg(picture)
    if _is_picture(page):
        return Page(page.number + 1, "", image, "image")
    words = tuple(Word(*word[:5]) for word in page.get_text("words"))
    if page.rotation:
        words = tuple(Word(*(pymupdf.Rect(word[:4]) * page.rotation_matrix), word.text) for word in words)
    grey = picture.convert("L")
    words = tuple(word for word in words if _is_visible(word, grey, zoom))
    return Page(page.number + 1, page.get_text("text", sort=True), image, "text", words)


def _is_visible(word: Word, grey: Image.Image, zoom: float) -> bool:
    """White, transparent, covered or tiny text is in the file, but no person can compare it with the paper.

    shortcut: text under a picture or a note that has dark spots there still counts, upgrade to the paint order
    (page.get_bboxlog) when such files turn up."""
    sides = word.x1 - word.x0, word.y1 - word.y0  # of upright or of vertical text; one letter is always narrow
    if (max(sides) if len(word.text) == 1 else min(sides)) < 4:  # letters of 3 points
        return False
    x0, y0 = max(0, int(word.x0 * zoom)), max(0, int(word.y0 * zoom))
    x1, y1 = min(grey.width, int(word.x1 * zoom) + 1), min(grey.height, int(word.y1 * zoom) + 1)
    if x1 <= x0 or y1 <= y0:
        return False
    darkest, lightest = grey.crop((x0, y0, x1, y1)).getextrema()
    return lightest - darkest > 40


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


def picture(path: Path, number: int) -> bytes | None:
    """One page as a PNG that a person can read, or None when there is no such page."""
    content = path.read_bytes()
    out = io.BytesIO()
    if not content.startswith(b"%PDF-"):
        if number != 1:
            return None
        with Image.open(io.BytesIO(content), formats=("PNG", "JPEG")) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((VIEW_EDGE, VIEW_EDGE))
            image.save(out, "PNG")
        return out.getvalue()
    with PDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as doc:
        if not 1 <= number <= doc.page_count:
            return None
        page = doc[number - 1]
        zoom = VIEW_EDGE / max(page.rect.width, page.rect.height)
        return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")


def find(path: Path, wanted: dict[str, list[str]]) -> list[dict[str, list[list[float]]]]:
    """For each page: where the texts of a key are printed, as [x0, y0, x1, y1] in parts of the page.

    Only a help for the eye. Whether a value is right is decided by checks.py and by a person."""
    content = path.read_bytes()
    if not content.startswith(b"%PDF-"):
        return [{}]
    with PDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as doc:
        pages = []
        for page in doc:
            width, height = page.rect.width, page.rect.height
            marks = {}
            for key, texts in wanted.items():
                boxes = [rect * page.rotation_matrix for text in texts for rect in page.search_for(text)]
                if boxes:
                    marks[key] = [[box.x0 / width, box.y0 / height, box.x1 / width, box.y1 / height] for box in boxes]
            pages.append(marks)
        return pages
