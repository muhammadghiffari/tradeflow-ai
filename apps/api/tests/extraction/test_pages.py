import io

import pymupdf
import pytest
from PIL import Image

from src.modules.extraction.checks import check_document
from src.modules.extraction.pages import read_pages
from src.modules.extraction.schema import LONGEST_EDGE

TEXT = "BILL OF LADING FICTIONAL DOCUMENT FOR MODEL TESTING NOT A REAL SHIPMENT OR COMPANY"


def scan() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (600, 850), "white").save(out, "PNG")
    return out.getvalue()


def save(doc, tmp_path):
    path = tmp_path / "file"
    path.write_bytes(doc.tobytes())
    return path


def picture_only(page):
    page.insert_image(page.rect, stream=scan())


def scan_with_hidden_text(page):
    page.insert_image(page.rect, stream=scan())
    page.insert_text((40, 100), TEXT, render_mode=3)


def hidden_text_without_picture(page):
    page.insert_text((40, 100), TEXT, render_mode=3)


def picture_over_visible_text(page):
    page.insert_text((40, 100), TEXT)
    page.insert_image(page.rect, stream=scan())


def almost_no_text(page):
    page.insert_text((40, 100), "Page 1 of 2")


@pytest.mark.parametrize("rotation", [0, 90])
@pytest.mark.parametrize("draw", [
    picture_only, scan_with_hidden_text, hidden_text_without_picture, picture_over_visible_text, almost_no_text])
def test_a_page_without_real_text_is_an_image(draw, rotation, tmp_path):
    with pymupdf.open() as doc:
        draw(doc.new_page())
        doc[0].set_rotation(rotation)
        [page] = read_pages(save(doc, tmp_path))
    assert (page.kind, page.text, page.words) == ("image", "", ())


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_page_rotation_is_applied_to_the_picture_and_to_the_word_places(rotation, tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=800)
        page.set_rotation(rotation)
        for x, y, text in [(40, 40, "Booking No."), (150, 40, "ZX-1"), (40, 80, "B/L No."), (150, 80, "NVL-2"), (10, 300, TEXT)]:
            page.insert_text(pymupdf.Point(x, y) * page.derotation_matrix, text, fontsize=8, rotate=rotation)
        [read] = read_pages(save(doc, tmp_path))
    with Image.open(io.BytesIO(read.image)) as image:
        assert max(image.size) == LONGEST_EDGE
        assert (image.width > image.height) == (rotation in (90, 270))

    def reason(number):
        return check_document("bill_of_lading", {"bl_number": number}, [read])["bl_number"].reason

    assert (read.kind, reason("ZX-1"), reason("NVL-2")) == ("text", "other_number", None)


def test_a_photo_is_turned_upright_and_made_small(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6  # the camera was held on its side
    Image.new("RGB", (3000, 2000)).save(tmp_path / "photo", "JPEG", exif=exif)
    [page] = read_pages(tmp_path / "photo")
    with Image.open(io.BytesIO(page.image)) as image:
        assert (page.kind, image.size) == ("image", (859, LONGEST_EDGE))


def test_a_huge_page_is_drawn_small(tmp_path):
    with pymupdf.open() as doc:
        doc.new_page(width=14_400, height=14_400)
        [page] = read_pages(save(doc, tmp_path))
    with Image.open(io.BytesIO(page.image)) as image:
        assert image.size == (LONGEST_EDGE, LONGEST_EDGE)


def white(page):
    page.insert_text((150, 100), "9,999.00 KGS", color=(1, 1, 1), fontsize=9)


def nearly_white(page):
    page.insert_text((150, 100), "9,999.00 KGS", color=(.95, .95, .95), fontsize=9)


def transparent(page):
    page.insert_text((150, 100), "9,999.00 KGS", fill_opacity=0, fontsize=9)


def tiny(page):
    page.insert_text((150, 100), "9,999.00 KGS", fontsize=2)


def under_a_white_box(page):
    page.insert_text((150, 100), "9,999.00 KGS", fontsize=9)
    page.draw_rect((140, 85, 300, 110), color=(1, 1, 1), fill=(1, 1, 1))


def under_a_small_picture(page):
    page.insert_text((150, 100), "9,999.00 KGS", fontsize=9)
    page.insert_image((140, 85, 300, 110), stream=scan(), keep_proportion=False)


def visible(page):
    page.insert_text((150, 100), "9,999.00 KGS", fontsize=9)


def small_and_grey(page):
    page.insert_text((150, 100), "9,999.00 KGS", fontsize=5, color=(.5, .5, .5))


@pytest.mark.parametrize("rotation", [0, 90])
@pytest.mark.parametrize("draw", [white, nearly_white, transparent, tiny, under_a_white_box, under_a_small_picture, visible,
                                  small_and_grey])
def test_text_that_nobody_can_see_is_not_printed(draw, rotation, tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 700), TEXT, fontsize=8)
        page.insert_text((40, 100), "Gross Weight", fontsize=9)
        draw(page)
        page.set_rotation(rotation)
        [read] = read_pages(save(doc, tmp_path))

    shown = "9,999.00" in [word.text for word in read.words]
    assert (read.kind, shown) == ("text", draw in (visible, small_and_grey))
