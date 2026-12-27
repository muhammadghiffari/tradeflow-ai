"""The document page beside the fields: a picture of it, and where the printed values are."""

import io

import pymupdf
import pytest
from PIL import Image

from src.modules.extraction.pages import find, picture
from src.worker import drain

from .test_flow import HAPPY, fixture_set


@pytest.fixture
def opened(sign_in, make_user):
    client = sign_in(make_user())
    files = fixture_set("CIPL_HappyPath_CDP_01", HAPPY)
    batch = client.post("/api/batches", files=[("files", (f"{t}.pdf", content)) for t, content in files.items()],
                        data={"doc_types": list(files)}).json()
    drain()
    ids = {d["doc_type"]: d["id"] for d in batch["documents"]}
    return client, f"/api/batches/{batch['id']}/documents/{ids['bill_of_lading']}/pages"


def test_a_page_is_a_picture_and_says_where_each_value_is_printed(opened):
    client, url = opened
    pages = client.get(url).json()
    response = client.get(f"{url}/1")

    assert response.headers["content-type"] == "image/png"
    assert "no-store" in response.headers["cache-control"]
    [[x0, y0, x1, y1], *_] = pages[0]["bl_number"]
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    page = Image.open(io.BytesIO(response.content)).convert("L")
    marked = page.crop((round(x0 * page.width), round(y0 * page.height), round(x1 * page.width), round(y1 * page.height)))
    assert marked.getextrema()[0] < 100  # there is ink under the mark
    assert len(pages[0]["container_numbers"]) >= 3


def test_pages_that_do_not_exist_or_belong_to_others_are_not_found(opened, sign_in, make_user):
    client, url = opened
    assert client.get(f"{url}/0").status_code == client.get(f"{url}/{len(client.get(url).json()) + 1}").status_code == 404
    stranger = sign_in(make_user())
    assert stranger.get(url).status_code == stranger.get(f"{url}/1").status_code == 404


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_marks_follow_the_rotation_of_the_page(tmp_path, rotation):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 100), "BL-12345")
        page.set_rotation(rotation)
        (tmp_path / "file").write_bytes(doc.tobytes())

    [marks] = find(tmp_path / "file", {"bl_number": ["BL-12345"], "vessel_name": ["NOT THERE"]})
    [[x0, y0, x1, y1]] = marks["bl_number"]
    image = Image.open(io.BytesIO(picture(tmp_path / "file", 1))).convert("L")
    box = round(x0 * image.width), round(y0 * image.height), round(x1 * image.width), round(y1 * image.height)
    assert image.crop(box).getextrema()[0] < 100
    image.paste(255, box)
    assert image.getextrema()[0] > 200  # nothing was left outside the mark
    assert "vessel_name" not in marks


def test_a_photo_is_one_page_without_marks(tmp_path):
    Image.new("RGB", (60, 80), "white").save(tmp_path / "file", "PNG")
    assert find(tmp_path / "file", {"bl_number": ["BL-1"]}) == [{}]
    assert picture(tmp_path / "file", 1) and picture(tmp_path / "file", 2) is None
