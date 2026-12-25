import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, text

from src.config import Settings, settings
from src.db import get_engine, session_scope
from src.main import app
from src.modules.audit.service import AuditLog
from src.modules.auth import create_user, routes, service

ORIGIN = "http://localhost:3000"
PASSWORD = "a long test phrase"  # noqa: S105
WRONG_ONE = "wrong"
WRONG = {"detail": "Wrong e-mail or password. After 5 wrong passwords, sign-in is locked for 15 minutes."}


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(routes, "SLOWEST", 0)
    # still Argon2id, with less work: every test here hashes several times
    monkeypatch.setattr(service, "_hasher", PasswordHasher(time_cost=1, memory_cost=1024))


@pytest.fixture
def person(db):
    with session_scope() as session:
        company = session.scalar(text("INSERT INTO companies (name) VALUES ('PT Contoh Fiktif') RETURNING id"))
        return service.create_user(session, company, "Op@Example.test", PASSWORD, "operator")


@pytest.fixture
def client(db):
    return TestClient(app, headers={"Origin": ORIGIN})


def enter(client, email="op@example.test", password=PASSWORD, **more):
    return client.post("/api/auth/sign-in", json={"email": email, "password": password}, **more)


def one(sql):
    with session_scope() as session:
        return session.execute(text(sql)).one()


def execute(sql):
    with session_scope() as session:
        session.execute(text(sql))


def test_sign_in_and_sign_out(client, person):
    answer = enter(client)
    assert (answer.status_code, answer.json()) == (200, {"email": "op@example.test", "role": "operator"})
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/;" in cookie and "secure" not in cookie
    token = client.cookies[service.COOKIE]
    assert len(token) == 43  # 32 random bytes
    assert one("SELECT token_hash, expires_at - now() < interval '12 hours' FROM sessions") == (
        hashlib.sha256(token.encode()).hexdigest(), True)
    assert one("SELECT password_hash FROM users")[0].startswith("$argon2id$")
    assert client.get("/api/auth/me").json() == {"email": "op@example.test", "role": "operator"}

    assert client.post("/api/auth/sign-out").status_code == 204
    assert one("SELECT count(*) FROM sessions") == (0,)
    assert service.COOKIE not in client.cookies
    client.cookies.set(service.COOKIE, token)  # a copy that somebody kept
    assert client.get("/api/auth/me").status_code == 401


def test_an_expired_or_invented_session_is_nobody_and_expired_rows_are_removed(client, person):
    enter(client)
    execute("UPDATE sessions SET expires_at = now()")
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set(service.COOKIE, "x" * 43)
    assert client.get("/api/auth/me").status_code == 401
    enter(client)
    assert one("SELECT count(*) FROM sessions") == (1,)


def test_an_unknown_email_and_a_wrong_password_look_the_same(client, person, monkeypatch):
    monkeypatch.setattr(routes, "SLOWEST", 0.3)
    for email, password in [("op@example.test", "wrong"), ("nobody@example.test", "wrong")]:
        start = time.monotonic()
        answer = enter(client, email, password)
        assert (answer.status_code, answer.json()) == (401, WRONG)
        assert "set-cookie" not in answer.headers
        assert time.monotonic() - start >= 0.3


def test_five_wrong_passwords_lock_for_15_minutes(client, person):
    for _ in range(4):
        enter(client, password=WRONG_ONE)
    assert enter(client).status_code == 200  # a right password starts the count again
    for _ in range(5):
        assert enter(client, password=WRONG_ONE).json() == WRONG
    refused = enter(client)
    assert (refused.status_code, refused.json()) == (401, WRONG)  # the same text, so it tells nothing
    assert one("SELECT locked_until - now() BETWEEN interval '14 minutes' AND interval '15 minutes' FROM users") == (True,)

    execute("UPDATE users SET locked_until = now()")
    assert enter(client, password=WRONG_ONE).status_code == 401  # the first of a new five
    assert one("SELECT failed_logins, locked_until FROM users") == (1, None)
    assert enter(client).status_code == 200


def test_wrong_passwords_and_the_lock_are_in_the_history_of_the_company(client, person):
    for _ in range(7):
        enter(client, password=WRONG_ONE)
    enter(client, "nobody@example.test")
    with session_scope() as session:
        rows = session.scalars(select(AuditLog).where(AuditLog.action.startswith("sign_in")).order_by(AuditLog.id)).all()
    assert [row.action for row in rows] == ["sign_in.failed"] * 4 + ["sign_in.locked"]  # a locked account adds no rows
    assert {(row.company_id, row.user_id, row.actor) for row in rows} == {(person.company_id, None, "unknown person")}
    assert rows[-1].after == {"email": "op@example.test", "wrong_attempts": 5}


def test_parallel_wrong_passwords_are_all_counted_and_never_more_than_five_are_tried(person, monkeypatch):
    tried, real = [], service._matches
    monkeypatch.setattr(service, "_matches", lambda hashed, password: tried.append(hashed) or real(hashed, password))

    def together(count):
        barrier = Barrier(count)

        def attempt(_):
            barrier.wait()
            return service.sign_in("op@example.test", "wrong")

        with ThreadPoolExecutor(count) as pool:
            assert list(pool.map(attempt, range(count))) == [None] * count

    together(4)
    assert one("SELECT failed_logins, locked_until IS NULL FROM users") == (4, True)
    execute("UPDATE users SET failed_logins = 0")
    tried.clear()
    together(10)
    assert one("SELECT failed_logins, locked_until > now() FROM users") == (5, True)
    [[real_hash]] = [one("SELECT password_hash FROM users")]
    assert (len(tried), tried.count(real_hash)) == (10, 5)  # the others were compared with a hash of nothing
    assert service.sign_in("op@example.test", PASSWORD) is None


def test_five_parallel_wrong_passwords_lock(person):
    barrier = Barrier(5)

    def attempt(_):
        barrier.wait()
        return service.sign_in("op@example.test", "wrong")

    with ThreadPoolExecutor(5) as pool:
        assert list(pool.map(attempt, range(5))) == [None] * 5
    assert service.sign_in("op@example.test", PASSWORD) is None


@pytest.mark.parametrize("origin", [None, "null", "http://evil.example", "http://localhost:3000.evil.example", "https://localhost:3000"])
def test_a_request_from_another_site_changes_nothing(person, origin):
    client = TestClient(app, headers={"Origin": origin} if origin else {})
    assert enter(client).status_code == 403
    assert one("SELECT count(*) FROM sessions") == (0,)


def test_the_cookie_is_secure_on_https(person, monkeypatch):
    monkeypatch.setattr(settings, "WEB_ORIGINS", "https://tradeflow.example")
    client = TestClient(app, headers={"Origin": "https://tradeflow.example"})
    assert "; secure" in enter(client).headers["set-cookie"].lower()


def test_plain_http_is_only_for_this_computer():
    assert Settings(WEB_ORIGINS="http://127.0.0.1:3000 https://tradeflow.example").web_origins == {
        "http://127.0.0.1:3000", "https://tradeflow.example"}
    for wrong in ("http://tradeflow.example", "*", "", "https://tradeflow.example/"):
        with pytest.raises(ValidationError):
            Settings(WEB_ORIGINS=wrong)


@pytest.mark.parametrize("body", [
    '{"email": "a\\u0000@example.test", "password": "x"}', '{"email": "a\\ud800@example.test", "password": "x"}',
    '{"email": "op@example.test", "password": "\\ud800\\u0000"}', '{"email": "op@example.test"}', "[]", "{",
])
def test_strange_input_is_refused(client, person, body):
    answer = client.post("/api/auth/sign-in", content=body, headers={"content-type": "application/json"})
    assert answer.status_code in (401, 422)
    assert isinstance(answer.json()["detail"], str)


def test_a_refusal_never_repeats_the_password(client):
    answer = enter(client, password="secret-" * 40)
    assert answer.status_code == 422 and "secret" not in answer.text


def test_every_route_needs_a_session(client):
    nobody = "00000000-0000-0000-0000-000000000000"
    open_routes = {"/health", "/api/auth/sign-in", "/api/auth/sign-out", "/api/auth/demo"}
    checked = []
    for path, methods in app.openapi()["paths"].items():
        if path not in open_routes:
            for method in methods:
                url = path.replace("{batch_id}", nobody).replace("{field_id}", nobody).replace("{document_id}", nobody)
                assert client.request(method, url, json={}).status_code == 401, (method, path)
                checked.append(path)
    assert len(checked) >= 11


def test_no_database_connection_is_kept_while_an_upload_arrives(client, person, monkeypatch):
    from src.modules.intake import routes as intake
    enter(client)
    busy, real = [], intake._read_form

    async def read(request):
        busy.append(get_engine().pool.checkedout())
        return await real(request)

    monkeypatch.setattr(intake, "_read_form", read)
    assert client.post("/api/batches", files={"files": b"x"}).status_code == 422
    assert busy == [0]


def new_user(client, **changes):
    return client.post("/api/users", json={"email": "new@example.test", "password": PASSWORD, "role": "operator"} | changes)


def test_an_admin_creates_users_in_the_own_company_only(client, person):
    enter(client)
    assert new_user(client).status_code == 403
    execute("UPDATE users SET role = 'admin'")

    assert new_user(client, company_id="00000000-0000-0000-0000-000000000000").status_code == 422
    answer = new_user(client)
    assert (answer.status_code, answer.json()) == (201, {"email": "new@example.test", "role": "operator"})
    assert one("SELECT count(DISTINCT company_id), count(*) FROM users") == (1, 2)
    with session_scope() as session:
        rows = session.scalars(select(AuditLog).where(AuditLog.action == "user.created").order_by(AuditLog.id)).all()
        assert rows[-1].actor == "op@example.test"
        assert rows[-1].after == {"email": "new@example.test", "role": "operator"}

    assert new_user(client, email="NEW@example.test").status_code == 422
    assert new_user(client, email="no-address").status_code == 422
    assert new_user(client, email="short@example.test", password=PASSWORD[:11]).status_code == 422
    assert new_user(client, email="boss@example.test", role="owner").status_code == 422
    assert enter(client, "new@example.test").status_code == 200


def test_the_command_makes_the_first_admin(db, monkeypatch, capsys):
    monkeypatch.setattr(create_user, "getpass", lambda prompt: PASSWORD)
    create_user.main(["Boss@example.test", "--company", "PT Contoh Fiktif"])
    create_user.main(["second@example.test", "--company", "PT Contoh Fiktif"])
    assert one("SELECT count(*), min(role), count(DISTINCT company_id) FROM users") == (2, "admin", 1)
    assert PASSWORD not in "".join(capsys.readouterr())
    assert service.sign_in("boss@example.test", PASSWORD)

    monkeypatch.setattr(create_user, "getpass", lambda prompt: "short")
    with pytest.raises(SystemExit, match="12"):
        create_user.main(["third@example.test", "--company", "PT Lain"])
    assert one("SELECT count(*) FROM companies") == (1,)


def test_there_is_no_way_in_without_an_account(client):
    assert client.post("/api/auth/demo").status_code == 404
    assert client.get("/api/auth/me").status_code == 401


def test_each_visitor_of_the_public_demo_gets_an_empty_company(client, monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_DEMO", True)
    first, second = client, TestClient(app, headers={"Origin": ORIGIN})
    people = [visitor.post("/api/auth/demo").json() for visitor in (first, second)]

    assert {person["role"] for person in people} == {"operator"} and people[0]["email"] != people[1]["email"]
    assert first.get("/api/auth/me").json() == people[0]
    assert one("SELECT count(DISTINCT company_id) FROM users")[0] == 2


def test_the_public_demo_never_uses_a_real_model():
    with pytest.raises(ValidationError, match="PUBLIC_DEMO"):
        Settings(PUBLIC_DEMO=True, EXTRACTION_PROVIDER="ollama")
