import asyncio
import hashlib
import io
import struct
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageFilter
from sqlalchemy import select, text

from src.config import REPO
from src.db import session_scope
from src.main import app
from src.modules.audit.service import AuditLog
from src.modules.jobs import Job

TYPES = ["bill_of_lading", "packing_list", "invoice"]
MB = 1024 * 1024


def pdf(words: str = "BILL OF LADING", pages: int = 1, **save) -> bytes:
    with pymupdf.open() as doc:
        for _ in range(pages):
            doc.new_page().insert_text((72, 72), words)
        return doc.tobytes(**save)


def image(kind: str, color: str = "white") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 80), color).save(out, kind)
    return out.getvalue()


def png_claiming(width: int, height: int) -> bytes:
    """A tiny PNG file that asks for a huge picture."""
    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 100)) + chunk(b"IEND", b"")


def pdf_with_huge_picture() -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page()
        xref = page.insert_image(page.rect, stream=image("PNG"))
        doc.xref_set_key(xref, "Width", "60000")
        doc.xref_set_key(xref, "Height", "60000")
        return doc.tobytes()


BL, PL, INVOICE = pdf("BILL OF LADING"), image("PNG"), image("JPEG")


def post(client: TestClient, *contents: bytes, names=("bl.pdf", "pl.png", "invoice.jpg"), types=TYPES):
    files = [("files", (name, content)) for name, content in zip(names, contents, strict=False)]
    return client.post("/api/batches", files=files, data={"doc_types": types})


def assert_nothing_saved(storage) -> None:
    assert not storage.exists() or list(storage.iterdir()) == []
    with session_scope() as session:
        for table in ("batches", "documents", "jobs", "audit_log"):
            assert session.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table  # noqa: S608


@pytest.fixture
def user(make_user):
    return make_user()


@pytest.fixture
def client(sign_in, user):
    return sign_in(user)


def test_upload_saves_files_batch_job_and_history(client, user, storage):
    response = post(client, BL, PL, INVOICE)

    assert response.status_code == 201, response.text
    batch = response.json()
    assert (batch["status"], batch["version"]) == ("extracting", 0)
    assert [(d["doc_type"], d["filename"], d["mime"], d["size"]) for d in batch["documents"]] == [
        ("bill_of_lading", "bl.pdf", "application/pdf", len(BL)),
        ("invoice", "invoice.jpg", "image/jpeg", len(INVOICE)),
        ("packing_list", "pl.png", "image/png", len(PL)),
    ]
    assert client.get(f"/api/batches/{batch['id']}").json() == batch
    assert {path.name: path.read_bytes() for path in storage.iterdir()} == {
        hashlib.sha256(content).hexdigest(): content for content in (BL, PL, INVOICE)
    }
    with session_scope() as session:
        job = session.scalars(select(Job)).one()
        assert (job.kind, job.payload, job.unique_key) == (
            "extract", {"batch_id": batch["id"]}, f"extract:{batch['id']}")
        row = session.scalars(select(AuditLog)).one()
        assert (row.action, row.actor, str(row.batch_id), row.user_id, row.company_id) == (
            "batch.created", user.email, batch["id"], user.id, user.company_id)
        assert [d["sha256"] for d in row.after["documents"]] == [
            hashlib.sha256(content).hexdigest() for content in (BL, INVOICE, PL)]


def test_the_form_decides_the_document_type_not_the_file_name(client):
    response = post(client, INVOICE, BL, PL, names=["sample.pdf", "invoice.pdf", "bl.pdf"],
                    types=["invoice", "bill_of_lading", "packing_list"])

    assert {d["filename"]: d["doc_type"] for d in response.json()["documents"]} == {
        "sample.pdf": "invoice", "invoice.pdf": "bill_of_lading", "bl.pdf": "packing_list"}


def test_the_fictional_sample_set_is_accepted(client):
    folder = REPO / "eval/integration_fixtures/CIPL_HappyPath_CDP_01"
    contents = [next(folder.glob(f"{prefix}_*.pdf")).read_bytes() for prefix in ("BL", "PL", "Invoice")]

    assert post(client, *contents).status_code == 201


@pytest.mark.parametrize("bad", [
    pytest.param(b"MZ\x90\x00" + b"\0" * 500, id="renamed exe"),
    pytest.param(b"MZ\x90\x00" + BL, id="exe with a PDF inside"),
    pytest.param(b"<html><script>alert(1)</script></html>", id="html"),
    pytest.param(b"<!-- %PDF-1.7 --><html></html>", id="html that mentions PDF"),
    pytest.param(b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', id="svg"),
    pytest.param(b"%PDF-1.7\n" + b"garbage \x00\xff" * 500, id="PDF header, then garbage"),
    pytest.param(b"%PDF-1.7\n<html><script>alert(1)</script></html>", id="PDF header, then html"),
    pytest.param(b"\x89PNG\r\n\x1a\n" + b"garbage" * 50, id="PNG header, then garbage"),
    pytest.param(PL[:-40], id="cut off PNG"),
    pytest.param(INVOICE[:-200], id="cut off JPG"),
    pytest.param(b"GIF89a" + b"\0" * 50, id="gif"),
    pytest.param(b"", id="empty"),
])
def test_a_file_is_judged_by_its_content(client, storage, capfd, bad):
    response = post(client, bad, PL, INVOICE)

    assert response.status_code == 422
    assert response.json()["detail"].startswith("Bill of lading: ")
    assert_nothing_saved(storage)
    assert capfd.readouterr().err == ""  # MuPDF writes its own messages to stderr


@pytest.mark.parametrize(("bad", "reason"), [
    pytest.param(pdf(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner"), "password",
                 id="encrypted"),
    pytest.param(pdf(pages=31), "30 pages", id="too many pages"),
    pytest.param(png_claiming(60000, 60000), "megapixels", id="huge PNG"),
    pytest.param(png_claiming(8000, 6000), "megapixels", id="PNG just over the limit"),
    pytest.param(pdf_with_huge_picture(), "megapixels", id="huge picture in a PDF"),
])
def test_files_that_cannot_be_processed_are_refused_with_the_reason(client, storage, bad, reason):
    response = post(client, bad, PL, INVOICE)

    assert response.status_code == 422
    assert reason in response.json()["detail"]
    assert_nothing_saved(storage)


def test_thirty_pages_are_accepted(client):
    assert post(client, pdf(pages=30), PL, INVOICE).status_code == 201


def test_a_file_over_20_mb_is_refused_and_exactly_20_mb_is_not(client, storage):
    def padded(size: int) -> bytes:
        return PL + b"\0" * (size - len(PL))

    refused = post(client, BL, padded(20 * MB + 1), INVOICE)

    assert refused.status_code == 413
    assert refused.json()["detail"] == "Packing list: the file is larger than 20 MB."
    assert_nothing_saved(storage)
    assert post(client, BL, padded(20 * MB), INVOICE).status_code == 201


def send_raw(client: TestClient, receive, content_length: bytes | None) -> int:
    """POST without an HTTP client, which would correct the headers; returns the status."""
    sent = []

    async def send(message: dict) -> None:
        sent.append(message)

    cookie = "; ".join(f"{name}={value}" for name, value in client.cookies.items())
    headers = [(b"content-type", b"multipart/form-data; boundary=x"), (b"cookie", cookie.encode()),
               (b"origin", client.headers["origin"].encode())]
    if content_length:
        headers.append((b"content-length", content_length))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": "/api/batches", "raw_path": b"/api/batches", "query_string": b"", "root_path": "",
             "headers": headers, "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 80)}
    asyncio.run(app(scope, receive, send))
    return sent[0]["status"]


FORM_START = b'--x\r\nContent-Disposition: form-data; name="files"; filename="a.pdf"\r\n\r\n%PDF-1.7'


@pytest.mark.parametrize(("content_length", "most_read"), [(b"10", 62 * MB), (None, 62 * MB), (b"80000000", 0)])
def test_reading_stops_at_the_limit_whatever_content_length_says(client, storage, content_length, most_read):
    received = 0

    async def receive() -> dict:  # a body without end
        nonlocal received
        body = FORM_START if received == 0 else b"\0" * MB
        received += len(body)
        assert received < 70 * MB, "the body is read past the limit"
        return {"type": "http.request", "body": body, "more_body": True}

    assert send_raw(client, receive, content_length) == 413
    assert received <= most_read
    assert_nothing_saved(storage)


def test_a_browser_that_goes_away_is_not_a_server_error(client, storage):
    messages = iter([{"type": "http.request", "body": FORM_START, "more_body": True}, {"type": "http.disconnect"}])

    async def receive() -> dict:
        return next(messages)

    assert send_raw(client, receive, None) == 400
    assert_nothing_saved(storage)


@pytest.mark.parametrize(("count", "types", "reason"), [
    (3, ["invoice", "invoice", "packing_list"], "exactly one"),
    (2, ["bill_of_lading", "invoice"], "exactly one"),
    (3, ["bill_of_lading", "invoice"], "exactly one"),
    (3, ["bill_of_lading", "invoice", "passport"], "exactly one"),
    (0, TYPES, "multipart/form-data"),
    (4, TYPES, "Too many files"),
])
def test_one_file_of_each_type_is_needed(client, storage, count, types, reason):
    response = post(client, *[BL, PL, INVOICE, pdf("extra")][:count], names=["a", "b", "c", "d"], types=types)

    assert response.status_code == 422
    assert reason in response.json()["detail"]
    assert_nothing_saved(storage)


@pytest.mark.parametrize(("content_type", "body"), [
    ("multipart/form-data; boundary=x", b"this is not multipart"),
    ("multipart/form-data", b"--x--"),
    ("application/json", b"{}"),
    (None, b""),
])
def test_a_body_that_is_not_a_form_is_refused(client, storage, content_type, body):
    response = client.post("/api/batches", content=body, headers={"content-type": content_type} if content_type else {})

    assert response.status_code == 422
    assert_nothing_saved(storage)


def test_the_same_file_twice_in_a_batch_is_refused(client, storage):
    response = post(client, BL, PL, BL)

    assert response.status_code == 422
    assert response.json()["detail"] == "Bill of lading and invoice are the same file. Choose a different file for one."
    assert_nothing_saved(storage)


def test_parallel_uploads_of_the_same_files_both_succeed(client, storage):
    with ThreadPoolExecutor(6) as pool:
        responses = list(pool.map(lambda _: post(client, BL, PL, INVOICE), range(6)))

    assert [r.status_code for r in responses] == [201] * 6
    assert len({r.json()["id"] for r in responses}) == 6
    assert {path.name for path in storage.iterdir()} == {
        hashlib.sha256(content).hexdigest() for content in (BL, PL, INVOICE)}


@pytest.mark.parametrize(("sent", "shown"), [
    ("../../x.pdf", "x.pdf"),
    ("C:\\Users\\me\\x.pdf", "x.pdf"),
    ("a\x00b\x1b[31m\u202efdp.pdf", "ab[31mfdp.pdf"),
    ("../..", ".."),
    ("///", "unnamed"),
    ("faktur é 发票.pdf", "faktur é 发票.pdf"),
    ("x" * 1000 + ".pdf", "x" * 200),
])
def test_the_file_name_is_only_shown(client, storage, sent, shown):
    # written by hand: an HTTP client would escape these names
    parts = b"".join(
        b'--x\r\nContent-Disposition: form-data; name="files"; filename="' + name + b'"\r\n\r\n' + content + b"\r\n"
        for name, content in [(sent.replace("\\", "\\\\").encode(), BL), (b"b", PL), (b"c", INVOICE)])
    parts += b"".join(b'--x\r\nContent-Disposition: form-data; name="doc_types"\r\n\r\n' + t.encode() + b"\r\n"
                      for t in TYPES)
    response = client.post("/api/batches", content=parts + b"--x--\r\n",
                           headers={"content-type": "multipart/form-data; boundary=x"})

    assert response.status_code == 201, response.text
    batch = response.json()
    assert batch["documents"][0]["filename"] == shown
    assert all(len(path.name) == 64 for path in storage.iterdir())
    assert len(list(storage.parent.iterdir())) == 1  # nothing next to the folder
    file = client.get(f"/api/batches/{batch['id']}/documents/{batch['documents'][0]['id']}/file")
    assert (file.status_code, file.content) == (200, BL)
    assert file.headers["content-disposition"].startswith("inline; filename")


def test_a_document_is_sent_inline_with_its_checked_type(client):
    batch = post(client, BL, PL, INVOICE, names=["x.html", "x.svg", "x.exe"]).json()

    for document, content, mime in zip(
            batch["documents"], (BL, INVOICE, PL), ("application/pdf", "image/jpeg", "image/png"), strict=True):
        response = client.get(f"/api/batches/{batch['id']}/documents/{document['id']}/file")
        assert (response.status_code, response.content) == (200, content)
        assert response.headers["content-type"] == mime
        assert response.headers["content-disposition"].startswith("inline")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "private, no-store"


def test_batches_are_listed_newest_first(client):
    ids = [post(client, BL, PL, INVOICE).json()["id"] for _ in range(2)]

    assert [batch["id"] for batch in client.get("/api/batches").json()] == ids[::-1]
    assert client.get(f"/api/batches/{ids[0]}").json()["id"] == ids[0]


def test_another_company_sees_nothing_and_a_colleague_sees_all(sign_in, make_user):
    owner = make_user()
    batch = post(sign_in(owner), BL, PL, INVOICE).json()
    paths = [f"/api/batches/{batch['id']}", f"/api/batches/{batch['id']}/documents/{batch['documents'][0]['id']}/file"]

    colleague = sign_in(make_user(owner.company_id))
    assert [colleague.get(path).status_code for path in paths] == [200, 200]

    stranger = sign_in(make_user())
    own = post(stranger, BL, PL, INVOICE).json()
    assert [stranger.get(path).status_code for path in paths] == [404, 404]
    assert [b["id"] for b in stranger.get("/api/batches").json()] == [own["id"]]
    # a foreign document under one's own batch
    mixed = f"/api/batches/{own['id']}/documents/{batch['documents'][0]['id']}/file"
    assert stranger.get(mixed).status_code == 404
    assert stranger.get(f"/api/batches/{uuid.uuid4()}").status_code == 404


def test_without_sign_in_every_route_answers_401_and_reads_nothing(db, storage):
    client = TestClient(app, headers={"Origin": "http://localhost:3000"})
    some_id = uuid.uuid4()

    assert post(client, BL, PL, INVOICE).status_code == 401
    for path in ("", f"/{some_id}", f"/{some_id}/documents/{some_id}/file"):
        assert client.get(f"/api/batches{path}").status_code == 401
    assert_nothing_saved(storage)


def test_a_database_failure_leaves_no_batch_and_no_job(client, storage, owner):
    client = TestClient(app, raise_server_exceptions=False, cookies=client.cookies, headers=client.headers)
    owner.execute("ALTER TABLE audit_log ADD CONSTRAINT no_rows CHECK (false)")
    try:
        response = post(client, BL, PL, INVOICE)
    finally:
        owner.execute("ALTER TABLE audit_log DROP CONSTRAINT no_rows")

    assert response.status_code == 500
    with session_scope() as session:
        assert session.scalar(text("SELECT (SELECT count(*) FROM batches) + (SELECT count(*) FROM jobs)")) == 0


def photo(blur: float, kind: str = "JPEG") -> bytes:
    """A photo of a typed page; blur in pixels."""
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), ["BILL OF LADING  NVL-8020676"] * 40)
        shown = doc[0].get_pixmap(dpi=120)
    out = io.BytesIO()
    page = Image.frombytes("RGB", (shown.width, shown.height), shown.samples)
    page.filter(ImageFilter.GaussianBlur(blur)).save(out, kind)
    return out.getvalue()


def scan(*pictures: bytes) -> bytes:
    with pymupdf.open() as doc:
        for picture in pictures:
            page = doc.new_page()
            page.insert_image(page.rect, stream=picture)
        return doc.tobytes()


@pytest.mark.parametrize("bad,name", [(photo(4), "The picture"), (scan(photo(0), photo(4)), "Page 2")],
                         ids=["photo", "scanned PDF"])
def test_a_picture_that_nobody_can_read_is_refused_with_advice(client, user, storage, bad, name):
    response = post(client, bad, PL, INVOICE)

    assert response.status_code == 422
    assert response.json()["detail"] == (f"Bill of lading: {name} is blurred. Hold the camera still and tap on the text to "
                                         "focus, or use a scanner. Then upload it again.")
    assert_nothing_saved(storage)


def test_a_doubtful_picture_is_kept_with_a_warning(client, user, storage):
    documents = post(client, scan(photo(1.7), photo(0)), photo(0), INVOICE).json()["documents"]

    assert {d["doc_type"]: d["warning"] for d in documents} == {
        "bill_of_lading": "Page 1 is blurred. Hold the camera still and tap on the text to focus, or use a scanner.",
        "packing_list": None, "invoice": None}
