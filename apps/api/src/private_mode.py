"""Private mode: with EXTRACTION_PROVIDER=ollama this process may only connect to services on this computer.

The guard is a Python audit hook, so it also covers libraries and background threads. Two ways around the hook are
closed separately (see the _guard_ functions). It cannot see:
- libpq (the database) and other native code with its own sockets: config.py therefore checks DATABASE_URL at start;
- child processes: the app starts none;
- what the Ollama program itself does: the provider refuses a model that Ollama would forward to the cloud.
"""

import ipaddress
import logging
import socket
import sys
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
_installed = False

# Names that Docker gives to services on the same machine; any other name could be another computer. Outside a container
# these are ordinary names too, and the office network may answer for them.
IN_CONTAINER = Path("/.dockerenv").exists()
DOCKER_NAMES = {"db", "ollama", "simulator", "host.docker.internal"}


class OutsideConnection(PermissionError):  # noqa: N818
    """An OSError on purpose: libraries handle it as a failed connection."""


def is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    address = _address(host)
    return address is not None and address.is_loopback


def is_local(host: str) -> bool:
    return is_loopback(host) or (IN_CONTAINER and host.lower() in DOCKER_NAMES)


def _address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def install(names: set[str]) -> None:
    """Refuse every connection and name lookup except to this computer and to `names`. It cannot be undone."""
    global _installed
    if _installed:
        return
    _installed = True
    names = {name.lower() for name in names}

    def check_name(host: Any) -> None:
        """Before a lookup: a DNS question alone already tells the outside something."""
        host = _text(host)
        if host is None or host.lower() in names or is_loopback(host) or _address(host):
            return  # an address needs no lookup; connecting to it is checked below
        _refuse(host)

    def check_target(target: Any) -> None:
        if target is None or isinstance(target, str | bytes):  # already connected, or a Unix socket
            return
        host = _text(target[0]) if isinstance(target, tuple) and target else ""
        if host and (is_loopback(host) or host.lower() in names or _is_docker_service(host)):
            return
        _refuse(host)

    def _is_docker_service(host: str) -> bool:
        address = _address(host)
        if address is None or not address.is_private or address.is_unspecified:
            return False
        for name in names - {"localhost"}:  # looked up each time: a restarted container has a new address
            if _address(name):
                continue
            try:
                found = socket.getaddrinfo(name, None)
            except OSError:
                continue
            if address in {_address(entry[4][0]) for entry in found}:
                return True
        return False

    def hook(event: str, args: tuple) -> None:
        if event in {"socket.connect", "socket.sendto", "socket.sendmsg"}:
            check_target(args[1])
        elif event in {"socket.getaddrinfo", "socket.gethostbyname"}:
            check_name(args[0])
        elif event == "socket.gethostbyaddr":  # asks DNS for the name of an address
            check_target((args[0],))
        elif event == "socket.getnameinfo":
            check_target(args[0])

    _guard_socket_methods(check_target)
    if sys.platform == "win32":
        _guard_windows_asyncio(check_target)
    sys.addaudithook(hook)
    log.info("private mode: only connections to this computer are allowed")


def _guard_socket_methods(check_target: Any) -> None:
    """connect(("example.com", 443)) asks DNS before Python raises the audit event, so look at the address earlier."""
    def guarded(method: Any, position: int) -> Any:
        def call(self: Any, *args: Any) -> Any:
            if len(args) > abs(position) - (position < 0):
                check_target(args[position])
            return method(self, *args)
        return call

    for name, position in {"connect": 0, "connect_ex": 0, "sendto": -1, "sendmsg": 3}.items():
        if hasattr(socket.socket, name):  # Windows has no sendmsg
            setattr(socket.socket, name, guarded(getattr(socket.socket, name), position))


def _guard_windows_asyncio(check_target: Any) -> None:
    """On Windows asyncio connects through its own native code, which raises no audit event."""
    from asyncio.windows_events import IocpProactor

    connect, sendto = IocpProactor.connect, IocpProactor.sendto

    def guarded_connect(self: Any, conn: Any, address: Any) -> Any:
        check_target(address)
        return connect(self, conn, address)

    def guarded_sendto(self: Any, conn: Any, buf: Any, flags: int = 0, addr: Any = None) -> Any:
        check_target(addr)
        return sendto(self, conn, buf, flags, addr)

    IocpProactor.connect, IocpProactor.sendto = guarded_connect, guarded_sendto


def _text(host: Any) -> str | None:
    if isinstance(host, bytes | bytearray):
        return bytes(host).decode("latin-1")
    return host if host is None else str(host)


def _refuse(host: Any) -> None:
    log.error("private mode refused a connection to %r", host)
    raise OutsideConnection(f"private mode: connection to {host!r} refused")
