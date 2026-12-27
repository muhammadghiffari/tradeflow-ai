"""Uploaded files on disk: checked by content, named by their SHA-256."""

import hashlib
import logging
import os
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

import pymupdf
from PIL import Image

from ...config import REPO, settings
from . import quality

log = logging.getLogger(__name__)

MAX_PAGES = 30
MAX_PIXELS = 40_000_000  # an A4 page at 600 dpi is 35 megapixels
_MAGIC = {b"%PDF-": "application/pdf", b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}
PDF_LOCK = threading.Lock()  # PyMuPDF is not thread-safe; it also keeps one big picture in memory at a time

pymupdf.TOOLS.mupdf_display_errors(False)  # it would print to stderr; a broken file is refused with a message instead
pymupdf.TOOLS.mupdf_display_warnings(False)


class BadFile(Exception):  # noqa: N818
    """The file is refused; the text is for the user."""


def path_of(sha256: str) -> Path:
    return _folder() / sha256


@contextmanager
def staging() -> Iterator[Path]:
    """A temporary folder on the same disk as the stored files. Whatever is left in it is deleted."""
    _folder().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".upload-", dir=_folder()) as folder:
        yield Path(folder)


def stage(source: BinaryIO, target: Path) -> tuple[str, str, str | None]:
    """Write the upload to `target`, check it, and return its SHA-256, its content type and a warning for the reader."""
    digest = hashlib.sha256()
    with target.open("wb") as out:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
            out.write(chunk)
        out.flush()
        os.fsync(out.fileno())  # the database must never point to a file that a power cut emptied
    return digest.hexdigest(), *_check(target)


def keep(staged: Path, sha256: str) -> None:
    try:
        os.replace(staged, path_of(sha256))
    except PermissionError:  # Windows: the same file is being read or written by another request
        if not path_of(sha256).exists():
            raise


def _folder() -> Path:
    return REPO / settings.STORAGE_DIR


def _check(path: Path) -> tuple[str, str | None]:
    with path.open("rb") as file:
        head = file.read(8)
    mime = next((mime for magic, mime in _MAGIC.items() if head.startswith(magic)), None)
    if mime is None:
        raise BadFile("the file is not a PDF, PNG or JPG.")
    try:
        with PDF_LOCK:
            warning = _check_pdf(path) if mime == "application/pdf" else _check_image(path)
    except BadFile:
        raise
    except Exception as error:  # the parsers raise many types on a hostile file
        log.warning("upload refused, cannot be opened as %s: %s", mime, type(error).__name__)
        raise BadFile("the file is damaged and cannot be opened.") from error
    return mime, warning


def _check_pdf(path: Path) -> str | None:
    # from memory: after a failed open MuPDF keeps the file open, and Windows then cannot delete it
    with pymupdf.open(stream=path.read_bytes(), filetype="pdf") as doc:
        if doc.needs_pass:
            raise BadFile("the PDF has a password. Remove the password and upload it again.")
        if doc.page_count == 0:
            raise BadFile("the PDF has no readable pages.")
        if doc.page_count > MAX_PAGES:
            raise BadFile(f"the PDF has {doc.page_count} pages, more than the limit of {MAX_PAGES} pages.")
        for page in doc:
            for _, _, width, height, *_ in page.get_images():
                _check_size(width, height)
        found = [_judge(f"Page {page.number + 1}", *scan) for page in doc if (scan := _scan(page))]
        return " ".join(filter(None, found)) or None


def _scan(page: pymupdf.Page) -> tuple[Image.Image, int] | None:
    """A page that is mostly one picture, as it is shown, and the pixels on the longest side of that picture."""
    sides = [max(info["width"], info["height"]) for info in page.get_image_info()
             if abs(pymupdf.Rect(info["bbox"]) & page.rect) > abs(page.rect) / 2]
    if not sides:
        return None
    zoom = quality.EDGE / max(page.rect.width, page.rect.height)
    shown = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return Image.frombytes("RGB", (shown.width, shown.height), shown.samples), max(sides)


def _judge(name: str, picture: Image.Image, pixels: int | None = None) -> str | None:
    """A warning for a doubtful picture; one that nobody can read is refused, because a new photo is quicker."""
    found = quality.measure(picture, pixels)
    if found is None:
        return None
    problem, useless = found
    advice = f"{name} {quality.ADVICE[problem]}."
    if useless:
        raise BadFile(f"{advice} Then upload it again.")
    return advice


def _check_image(path: Path) -> str | None:
    try:
        with Image.open(path, formats=("PNG", "JPEG")) as image:
            _check_size(*image.size)
            image.load()  # decode all of it: a cut off file fails only here
            return _judge("The picture", image)
    except Image.DecompressionBombError:
        _check_size(MAX_PIXELS, 2)


def _check_size(width: int, height: int) -> None:
    if width * height > MAX_PIXELS:
        raise BadFile(f"a picture is larger than {MAX_PIXELS // 1_000_000} megapixels. Scan it at a lower resolution.")
