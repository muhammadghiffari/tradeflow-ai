"""The limits of quality.py, on sample pages that are made worse step by step. Real phone photos are not in here."""

import io
from functools import cache

import pymupdf
import pytest
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from src.config import REPO
from src.modules.intake.quality import EDGE, measure

PHOTOS = sorted((REPO / "finetune/handwritten").glob("*.jpg"))[:2]
PDFS = sorted((REPO / "eval/integration_fixtures/CIPL_HappyPath_CDP_01").glob("*.pdf"))


@cache
def pages() -> list[Image.Image]:
    found = [ImageOps.exif_transpose(Image.open(path)).convert("RGB") for path in PHOTOS]
    for path in PDFS:
        with pymupdf.open(path) as doc:
            found.append(Image.open(io.BytesIO(doc[0].get_pixmap(dpi=200).tobytes("png"))).convert("RGB"))
    assert len(found) == 5
    return found


def blur(strength):
    """In pixels of the size that the models see."""
    return lambda page: page.filter(ImageFilter.GaussianBlur(strength * max(page.size) / EDGE))


def light(share):
    return lambda page: ImageEnhance.Brightness(page).enhance(share)


def shadow(page):
    slope = Image.linear_gradient("L").resize(page.size).point(lambda level: 60 + level * 195 // 255)
    return Image.composite(page, Image.new("RGB", page.size, "black"), slope)


def size(pixels):
    return lambda page: ImageOps.contain(page, (pixels, pixels))


@pytest.mark.parametrize("change,expected", [
    (lambda page: page, None), (blur(0.7), None), (light(0.7), None), (size(1100), None),
    (blur(1.5), ("blurred", False)), (blur(3), ("blurred", True)),
    (light(0.45), ("dark", False)), (light(0.2), ("dark", True)),
    (size(800), ("small", False)), (size(500), ("small", True)),
    (lambda page: ImageEnhance.Contrast(page).enhance(0.1), ("faint", False)),
    (shadow, ("uneven", False)),
], ids=["as it is", "a little soft", "a little dark", "1100 pixels", "blurred", "very blurred", "dark", "very dark",
        "800 pixels", "500 pixels", "faint", "shadow"])
def test_a_page_that_gets_worse_is_noticed_and_then_refused(change, expected):
    assert [measure(change(page)) for page in pages()] == [expected] * len(pages())


@pytest.mark.parametrize("color,expected", [("white", None), ("black", ("dark", True))])
def test_an_empty_page_is_no_problem_but_a_covered_lens_is(color, expected):
    assert measure(Image.new("RGB", (900, 1200), color)) == expected


def test_print_that_shines_through_an_empty_page_is_not_refused():
    page = Image.blend(Image.new("RGB", pages()[2].size, "white"), blur(4)(pages()[2]), 0.25)

    assert measure(page) in (None, ("faint", False))


def test_a_rendered_scan_is_judged_by_the_pixels_of_the_scan():
    assert measure(pages()[2], 500) == ("small", True)
