"""TradeFlow on this computer, with a fictional company and the recorded answers for the two sample sets.

Run in the repository root: uv run --project apps/api python demo.py [--reset]
Ctrl+C stops everything that was started here, and nothing else.

--reset             start with an empty demo: only its own folder in .local-db is deleted (database and uploads)
--name NAME         another demo beside the usual one, with its own data (the browser tests use "e2e")
--until-input-ends  also stop when standard input closes, for a program that starts this one

The password is new at every start, or taken from DEMO_PASSWORD. Sample files: eval/integration_fixtures.
"""

import argparse
import contextlib
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import psycopg
from argon2 import PasswordHasher

REPO = Path(__file__).resolve().parent
API, WEB = REPO / "apps/api", REPO / "apps/web"
sys.path.insert(0, str(REPO / "scripts"))
import local_db  # noqa: E402

EMAIL, COMPANY = "demo@example.test", "PT Contoh Fiktif"
PORTS = {"web": 3000, "api": 8888, "simulator": 8006}  # the usual ones: the address of the API is built into the web app
WINDOWS = os.name == "nt"


class Problem(Exception):  # noqa: N818
    """Cannot go on; the text is for the person who started this."""


class Programs:
    """The processes that were started here."""

    def __init__(self, logs: Path) -> None:
        self.logs, self.running = logs, {}

    def start(self, name: str, args: list[str], cwd: Path, env: dict[str, str]) -> None:
        with (self.logs / f"{name}.log").open("wb") as log:
            # a group of its own: Ctrl+C reaches only this program, which then stops the others in order
            own_group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
            self.running[name] = subprocess.Popen(  # noqa: S603
                args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **own_group)

    def check(self) -> None:
        for name, process in self.running.items():
            if process.poll() is not None:
                said = (self.logs / f"{name}.log").read_text(encoding="utf-8", errors="replace")
                raise Problem(f"{name} stopped by itself (exit code {process.returncode}). Its last lines:\n{said[-1500:]}")

    def wait_for(self, url: str, stop: threading.Event, seconds: int = 90) -> None:
        end = time.monotonic() + seconds
        while not stop.is_set() and not _answers(url):
            self.check()
            if time.monotonic() > end:
                raise Problem(f"{url} gave no answer within {seconds} seconds. See {self.logs}")
            time.sleep(0.3)

    def stop(self) -> None:
        for process in reversed(self.running.values()):
            if process.poll() is None:
                if WINDOWS:  # with its children: uvicorn runs under the small python.exe of the virtual environment
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)  # noqa: S603, S607
                else:
                    os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()


def _answers(url: str) -> bool:
    try:
        # no proxy: these are addresses of this computer
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=3) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError):
        return False


def _tool(name: str) -> str:
    if (path := shutil.which(name)) is None:
        raise Problem(f"{name} is not installed. This needs Node.js 22 and pnpm 9.")
    return path


def _check_ports() -> None:
    for name, port in PORTS.items():
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise Problem(f"Port {port} ({name}) is in use. Stop the program that uses it first.")


def _run(args: list[str], cwd: Path, env: dict[str, str]) -> None:
    done = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,  # noqa: S603
                          encoding="utf-8", errors="replace")
    if done.returncode:
        raise Problem(f"This failed: {' '.join(args)}\n{(done.stdout + done.stderr)[-3000:]}")


def _user(owner_url: str, password: str, env: dict[str, str]) -> None:
    """The demo user with this password; a demo that was started before keeps its declarations."""
    with psycopg.connect(owner_url.replace("+psycopg", "")) as connection:
        known = connection.execute(
            "UPDATE users SET password_hash = %s, failed_logins = 0, locked_until = NULL WHERE email = %s",
            (PasswordHasher().hash(password), EMAIL)).rowcount
    if not known:
        _run([sys.executable, "-m", "src.modules.auth.create_user", EMAIL, "--company", COMPANY], API,
             {**env, "NEW_USER_PASSWORD": password})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--name", default="")
    parser.add_argument("--until-input-ends", action="store_true")
    given = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9]{0,20}", given.name):
        parser.error("--name: small letters and digits only")

    folder = local_db.ROOT / f"demo{given.name and '-'}{given.name}"
    # A database server of its own beside the one of a developer, which the tests start and stop as they need
    local_db.DATA, local_db.PORT_FILE, local_db.DATABASE = folder / "data", folder / "port", "tradeflow_demo"
    password = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(12)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    if given.until_input_ends:
        threading.Thread(target=lambda: (sys.stdin.read(), stop.set()), daemon=True).start()

    node, pnpm = _tool("node"), _tool("pnpm")
    _check_ports()  # before anything is deleted: another demo may be running
    if given.reset and folder.exists():
        local_db.stop()  # left over when a computer was switched off, for example
        shutil.rmtree(folder)
    (folder / "logs").mkdir(parents=True, exist_ok=True)

    web, api, simulator = (f"http://127.0.0.1:{PORTS[name]}" for name in ("web", "api", "simulator"))
    env = {**os.environ, "INTERNAL_API_URL": api, "NEXT_TELEMETRY_DISABLED": "1"}
    print("Building the web app, about a minute", flush=True)
    _run([pnpm, "install", "--frozen-lockfile"], REPO, env)  # nothing to do when it is already installed
    _run([pnpm, "--filter", "web", "build"], REPO, env)  # before the rest runs, because it needs the most memory

    programs = Programs(folder / "logs")
    try:
        owner_url = local_db.start()
        env |= {
            "DATABASE_URL": local_db.url(user="tradeflow_app"), "OWNER_DATABASE_URL": owner_url,
            "STORAGE_DIR": str(folder / "uploads"), "EXTRACTION_PROVIDER": "stub",
            "WEB_ORIGINS": f"{web} http://localhost:{PORTS['web']}", "CEISA_BASE_URL": simulator, "CEISA_POLL_SECONDS": "2",
        }
        _run([sys.executable, "-m", "src.migrate"], API, env)
        _user(owner_url, password, env)

        del env["OWNER_DATABASE_URL"]  # the api and the worker run without it
        python = [sys.executable, "-m"]
        host = ["--host", "127.0.0.1", "--port"]
        programs.start("simulator", [*python, "uvicorn", "main:app", *host, str(PORTS["simulator"])], REPO / "apps/simulator", env)
        programs.start("api", [*python, "uvicorn", "src.main:app", *host, str(PORTS["api"])], API, env)
        programs.start("worker", [*python, "src.worker"], API, env)
        next_program = str(WEB / "node_modules/next/dist/bin/next")
        programs.start("web", [node, next_program, "start", "-H", "127.0.0.1", "-p", str(PORTS["web"])], WEB, env)
        for url in (f"{simulator}/health", f"{api}/health", f"{web}/sign-in"):
            programs.wait_for(url, stop)

        if not stop.is_set():
            said = "from DEMO_PASSWORD" if os.environ.get("DEMO_PASSWORD") else password
            print(f"\nReady: {web}\nE-mail:   {EMAIL}\nPassword: {said}\nLogs:     {programs.logs}\nCtrl+C stops everything.",
                  flush=True)
        while not stop.wait(1):
            programs.check()
    finally:
        programs.stop()
        local_db.stop()
        with contextlib.suppress(OSError, ValueError):
            print("Stopped", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (Problem, RuntimeError) as problem:
        sys.exit(str(problem))
