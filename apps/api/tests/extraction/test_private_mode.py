"""R3: with EXTRACTION_PROVIDER=ollama nothing leaves this computer, and these tests can tell when it does."""

import ipaddress
import json
import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from src.config import REPO, TRACING, Settings
from src.modules.extraction.providers.stub import RECORDED

from .fake_server import fake_server, ollama

API = REPO / "apps/api"
LOCAL_DB = "postgresql+psycopg://postgres:db-password@127.0.0.1/x"
PROXIES = dict.fromkeys(["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"],
                        "http://93.184.216.34:3128")


def run(args, env, code=None):
    env = {**os.environ, "EXTRACTION_PROVIDER": "ollama", "PYTHONPATH": str(API), "PYTHONIOENCODING": "utf-8", **env}
    return subprocess.run(  # noqa: S603
        [sys.executable, *args], cwd=API, env=env, input=code, capture_output=True, text=True,
        encoding="utf-8", timeout=100)


def reads_the_text(body):
    """A stand-in for a local model: finds which fictional document it was sent."""
    printed = body["messages"][1]["content"]
    for document in RECORDED.values():
        keys = list(document["fields"])
        if list(body["format"]["properties"]) == keys and document["fields"][keys[0]] in printed:
            return json.dumps(document["fields"])
    return "{}"


def flow(mode, tmp_path, database):
    with fake_server(ollama(reads_the_text)) as server:
        result = run(["-m", "tests.extraction.private_flow", mode], {
            "DATABASE_URL": database, "OLLAMA_BASE_URL": server.url, "STORAGE_DIR": str(tmp_path), **PROXIES})
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout.splitlines()[-1])
    outside = [attempt for attempt in report["attempts"] if attempt[0] != "spy" and not loopback(attempt[1])]
    return report, outside, server.requests, result.stderr


def loopback(host):
    return host in ("localhost", "None") or ipaddress.ip_address(host).is_loopback


@pytest.fixture
def clean(db, database):
    return database


def test_the_whole_flow_stays_on_this_computer(clean, tmp_path):
    """Also with a proxy in every environment variable: a client that obeyed them would fail here."""
    report, outside, requests, _ = flow("normal", tmp_path, clean)

    assert outside == []
    assert report["status"] == "needs_review"
    assert {field["status"] for field in report["fields"]} == {"ok"} and len(report["fields"]) == 33
    chats = [body for path, body, _ in requests if path == "/api/chat"]
    assert len(chats) == 3
    assert any("MAEU-CT-08842" in body["messages"][1]["content"] for body in chats)  # the text really went there
    assert any(attempt[0] != "socket.getaddrinfo" for attempt in report["attempts"])  # the recorder sees connections


def test_a_leak_would_be_noticed_and_is_stopped(clean, tmp_path):
    """The same flow with a provider and a library thread that both try an outside address."""
    report, outside, _, log = flow("leaky", tmp_path, clean)

    assert {host for _, host in outside} == {"93.184.216.34"}  # so the test above can fail
    assert "private mode refused a connection to '93.184.216.34'" in log
    assert report["status"] == "needs_review"
    assert {field["reason"] for field in report["fields"]} == {"provider_error"}
    assert ["spy", "OutsideConnection"] in report["attempts"]
    assert any(attempt == ["connect", "93.184.216.34"] for attempt in outside)


GUARD = """
import asyncio, socket, sys, time
from src import private_mode
refused, passed = [], []

def tried(name, action):
    try:
        action()
    except private_mode.OutsideConnection:
        refused.append(name)
    except OSError:
        passed.append(name)
    else:
        passed.append(name)

def tcp(host, family=socket.AF_INET):
    with socket.socket(family) as s:
        s.settimeout(0.3)
        s.connect((host, 443))

def udp(host):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(b"x", (host, 53))

async def stream(host):
    async with asyncio.timeout(0.3):
        await asyncio.open_connection(host, 443)

async def datagram(connected):
    loop = asyncio.get_running_loop()
    if connected:
        await loop.create_datagram_endpoint(asyncio.DatagramProtocol, remote_addr=("93.184.216.34", 53))
        return
    problems = []

    class Protocol(asyncio.DatagramProtocol):
        def error_received(self, error):
            problems.append(error)

    transport, _ = await loop.create_datagram_endpoint(Protocol, local_addr=("127.0.0.1", 0))
    transport.sendto(b"x", ("93.184.216.34", 53))
    await asyncio.sleep(0.1)
    if problems:
        raise problems[0]

private_mode.install({"localhost", "127.0.0.1"})
OUT = ["93.184.216.34", "0.0.0.0", "10.0.0.7", "192.168.1.5", "169.254.169.254", "localhost.evil.com", "127.0.0.1.nip.io",
       "example.com", "127.1", "2130706433", "", b"93.184.216.34"]
OUT6 = ["2606:2800:220:1::1", "::ffff:93.184.216.34", "::", "::ffff:10.0.0.7", "64:ff9b::5db8:d822"]
for host in OUT:
    tried(("tcp", host), lambda: tcp(host))
for host in OUT6:
    tried(("tcp6", host), lambda: tcp(host, socket.AF_INET6))
for host in ["example.com", "localhost.evil.com", "127.0.0.1.nip.io", b"example.com", "evil"]:
    tried(("getaddrinfo", host), lambda: socket.getaddrinfo(host, 80))
tried("gethostbyname", lambda: socket.gethostbyname("example.com"))
tried("gethostbyname_ex", lambda: socket.gethostbyname_ex("example.com"))
tried("getnameinfo", lambda: socket.getnameinfo(("93.184.216.34", 80), 0))
tried("udp", lambda: udp("93.184.216.34"))
tried("asyncio", lambda: asyncio.run(stream("93.184.216.34")))
tried("asyncio name", lambda: asyncio.run(stream("example.com")))
tried("asyncio udp connected", lambda: asyncio.run(datagram(True)))
tried("connect_ex", lambda: socket.socket().connect_ex(("no-such-name.invalid", 80)))
tried("asyncio udp", lambda: asyncio.run(datagram(False)))
assert passed == [], passed
assert len(refused) == len(OUT) + len(OUT6) + 14

with socket.create_server(("127.0.0.1", 0)) as server:   # and this computer still works
    port = server.getsockname()[1]
    for host in ["127.0.0.1", "localhost"]:
        socket.create_connection((host, port), timeout=5).close()
    async def local():
        _, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.close()
    asyncio.run(local())
with socket.socket(socket.AF_INET6) as s:
    s.settimeout(0.3)
    try:
        s.connect(("::ffff:127.0.0.1", 9))
    except private_mode.OutsideConnection:
        raise SystemExit("mapped loopback refused")
    except OSError:
        pass
print("GUARDED")
"""


def test_the_guard_refuses_every_way_out():
    result = run(["-"], {"DATABASE_URL": LOCAL_DB}, GUARD)
    assert "GUARDED" in result.stdout, result.stderr[-3000:]


DOCKER = """
import socket
from src import private_mode
addresses = {"ollama": "172.18.0.5", "db": "93.184.216.34"}
real = socket.getaddrinfo
socket.getaddrinfo = lambda host, *rest, **more: (
    [(2, 1, 6, "", (addresses[host], 0))] if host in addresses else real(host, *rest, **more))
private_mode.install({"ollama", "db"})
for host, allowed in {"172.18.0.5": True, "172.18.0.6": False, "93.184.216.34": False}.items():
    s = socket.socket()
    s.settimeout(0.2)
    try:
        s.connect((host, 9))
    except private_mode.OutsideConnection:
        assert not allowed, host
    except OSError:
        assert allowed, host
print("GUARDED")
"""


def test_a_docker_service_is_reached_only_at_its_own_private_address():
    result = run(["-"], {"DATABASE_URL": LOCAL_DB}, DOCKER)
    assert "GUARDED" in result.stdout, result.stderr[-3000:]


# --- settings that refuse to start ---

def private(monkeypatch, **values):
    for name in (*TRACING, "PGHOSTADDR", "PGSERVICE"):
        monkeypatch.delenv(name, raising=False)
    return lambda: Settings(_env_file=None, **{"EXTRACTION_PROVIDER": "ollama", "DATABASE_URL": LOCAL_DB, **values})


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:11434", "http://localhost:11434", "http://[::1]:11434", "http://ollama:11434",
    "http://host.docker.internal:11434"])
def test_local_addresses_are_accepted(url, monkeypatch):
    settings = private(monkeypatch, OLLAMA_BASE_URL=url, CEISA_BASE_URL="http://simulator:8006")()
    assert settings.private and "simulator" in settings.service_hosts


@pytest.mark.parametrize("name", ["OLLAMA_BASE_URL", "CEISA_BASE_URL"])
@pytest.mark.parametrize("url", [
    "https://ollama.com", "http://localhost.evil.com:11434", "http://127.0.0.1.nip.io:11434", "http://0.0.0.0:11434",
    "http://127.0.0.1@evil.com/", "http://127.0.0.1:11434@evil.com", "http://192.168.1.5:11434", "http://[::ffff:8.8.8.8]",
    "http://officepc:11434", "http://evil.com#127.0.0.1", "127.0.0.1:11434", "", "ftp://127.0.0.1"])
def test_other_addresses_are_refused(name, url, monkeypatch):
    with pytest.raises(ValidationError, match=name):
        private(monkeypatch, **{name: url})()


@pytest.mark.parametrize("model", ["gpt-oss:120b-cloud", "glm-4.6:cloud", "Kimi-K2:1T-CLOUD"])
def test_cloud_models_are_refused(model, monkeypatch):
    with pytest.raises(ValidationError, match="cloud model"):
        private(monkeypatch, OLLAMA_MODEL=model)()


@pytest.mark.parametrize("url", [
    "postgresql+psycopg://u:db-password@db.example.com/x", "postgresql+psycopg://u:db-password@127.0.0.1/x?hostaddr=93.184.216.34",
    "postgresql+psycopg:///x?host=127.0.0.1,evil.com", "postgresql+psycopg:///x", "postgresql+psycopg://127.0.0.1/x?service=cloud"])
def test_a_database_somewhere_else_is_refused_without_showing_the_password(url, monkeypatch):
    with pytest.raises(ValidationError, match="DATABASE_URL") as error:
        private(monkeypatch, DATABASE_URL=url)()
    assert "db-password" not in str(error.value) and "input_value" not in str(error.value)


@pytest.mark.parametrize("name", ["PGHOSTADDR", "PGSERVICE"])
def test_a_database_address_from_the_environment_is_refused(name, monkeypatch):
    make = private(monkeypatch)
    monkeypatch.setenv(name, "93.184.216.34")
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        make()


@pytest.mark.parametrize("name", TRACING)
def test_tracing_is_refused(name, monkeypatch):
    make = private(monkeypatch)
    monkeypatch.setenv(name, "false")
    make()
    monkeypatch.setenv(name, "true")
    with pytest.raises(ValidationError, match=name):
        make()


def test_other_providers_are_not_limited_but_need_their_settings(monkeypatch):
    private(monkeypatch, EXTRACTION_PROVIDER="stub", OLLAMA_BASE_URL="https://example.com")()
    for provider, needed in {"gemini": "GEMINI_API_KEY", "olmocr": "OLMOCR_BASE_URL"}.items():
        with pytest.raises(ValidationError, match=needed):
            private(monkeypatch, EXTRACTION_PROVIDER=provider)()


def test_try_local_saves_the_answer_and_the_time(tmp_path):
    pdf = REPO / "eval/integration_fixtures/CIPL_HappyPath_CDP_01/BL_MAEU-CT-08842.pdf"
    with fake_server(ollama(reads_the_text)) as server:
        result = run(["-m", "src.modules.extraction.try_local", str(pdf), "bill_of_lading", str(tmp_path)],
                     {"DATABASE_URL": LOCAL_DB, "OLLAMA_BASE_URL": server.url, **PROXIES})
    assert "11 of 11 fields ok" in result.stdout, result.stderr
    [file] = tmp_path.glob("ollama-*.json")
    saved = json.loads(file.read_text(encoding="utf-8"))
    assert (saved["model"], saved["fields"]["bl_number"]["value"]) == ("granite4:3b", "MAEU-CT-08842")
    assert saved["seconds"] >= 0 and saved["pages"] == ["text"]
