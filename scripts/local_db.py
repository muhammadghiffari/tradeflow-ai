"""Portable PostgreSQL 17 for development and tests: no Docker, no system install.

Run in apps/api: uv run python ../../scripts/local_db.py start|stop|url
start and url print the two lines for .env: the role of the api and the worker, and the owner for src.migrate.
Everything is kept in <repo>/.local-db. The server listens on 127.0.0.1 only and has no password.
"""

import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1] / ".local-db"
DATA = ROOT / "data"
PORT_FILE = ROOT / "port"
DATABASE = "tradeflow"

_OS = {"win32": "windows", "linux": "linux", "darwin": "darwin"}[sys.platform]
_CPU = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}[platform.machine().lower()]
PACKAGE = f"@embedded-postgres/{_OS}-{_CPU}"
VERSION = "17.12.0-beta.19"  # PostgreSQL 17.12; "beta" is the npm wrapper, not the server
BIN = ROOT / "npm" / "node_modules" / PACKAGE / "native" / "bin"


def _run(program: str, *args: str) -> int:
    # Output goes to a file: with a pipe, Windows waits until the server itself exits.
    with (ROOT / "tool.log").open("ab") as log:
        return subprocess.run(  # noqa: S603
            [str(BIN / program), *args],
            stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            # own hidden console, so Ctrl+C in this terminal does not stop the server
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).returncode


def _install() -> None:
    if not list(BIN.glob("pg_ctl*")):
        npm = shutil.which("npm")
        if npm is None:
            raise RuntimeError("npm is needed once to fetch PostgreSQL; or set TEST_DATABASE_URL to a server you have")
        subprocess.run(  # noqa: S603
            [npm, "install", "--prefix", str(ROOT / "npm"), "--no-audit", "--no-fund", f"{PACKAGE}@{VERSION}"],
            check=True,
            stdin=subprocess.DEVNULL,  # Node hangs on Windows when demo.py is reading the same input
        )
    if not (DATA / "PG_VERSION").exists() and _run(
        "initdb", "-D", str(DATA), "-U", "postgres", "-E", "UTF8", "--locale=C", "--auth=trust"
    ):
        raise RuntimeError(f"initdb failed, see {ROOT / 'tool.log'}")


def _free_port() -> int:
    """The port of last time if it is still free, so a DATABASE_URL in .env stays right."""
    for port in (int(PORT_FILE.read_text()) if PORT_FILE.exists() else 0, 0):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return probe.getsockname()[1]
    raise RuntimeError("no free port on 127.0.0.1")


def running() -> bool:
    return DATA.exists() and _run("pg_ctl", "-D", str(DATA), "status") == 0


def url(database: str = "", user: str = "postgres") -> str:
    return f"postgresql+psycopg://{user}@127.0.0.1:{PORT_FILE.read_text()}/{database or DATABASE}"


def start() -> str:
    ROOT.mkdir(exist_ok=True)
    _install()
    if not running():
        PORT_FILE.write_text(str(_free_port()))
        options = f"-p {PORT_FILE.read_text()} -c listen_addresses=127.0.0.1"
        if _run("pg_ctl", "-D", str(DATA), "-l", str(DATA.parent / "server.log"), "-o", options, "-w", "start"):
            raise RuntimeError(f"PostgreSQL did not start, see {DATA.parent / 'server.log'}")
    with psycopg.connect(url("postgres").replace("+psycopg", ""), autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DATABASE,)).fetchone():
            conn.execute(f"CREATE DATABASE {DATABASE}")
    return url()


def stop() -> None:
    if running() and _run("pg_ctl", "-D", str(DATA), "-m", "fast", "-w", "stop"):
        raise RuntimeError(f"PostgreSQL did not stop, see {ROOT / 'tool.log'}")


def _print_env() -> None:
    print(f"DATABASE_URL={url(user='tradeflow_app')}\nOWNER_DATABASE_URL={url()}")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if command == "start":
        start()
        _print_env()
    elif command == "stop":
        stop()
    elif command == "url":
        if not running():
            sys.exit("not running; use: start")
        _print_env()
    else:
        sys.exit(__doc__)
