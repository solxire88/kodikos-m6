"""Reader simulator: speaks the adapters' line protocol over TCP, so no hardware is needed.

`passes` makes the bytes of cows walking past (a burst of duplicate reads per pass, as a real
reader gives). `serve` offers them on a TCP port; `read_tcp` is the matching client. Serial
ports use the same bytes: add a source that reads from `pyserial` (not a dependency yet).
"""

from __future__ import annotations

import random
import socket
import socketserver
import threading
import time
from collections.abc import Callable, Iterator


def frame(kind: str, tag: str, rssi: float, antenna: int) -> bytes:
    if kind == "uhf":
        return f"UHF,{tag},{rssi:.1f},{antenna}\r\n".encode("ascii")
    return f"FDXB,{tag},{antenna}\r\n".encode("ascii")


def passes(
    kind: str, tags: list[str], *, seed: int = 0, reads_per_pass: tuple[int, int] = (3, 8)
) -> Iterator[list[bytes]]:
    """One list of frames per cow pass: the same tag repeated, RSSI wobbling a little."""
    rng = random.Random(seed)
    for tag in tags:
        antenna = rng.randint(1, 2)
        base = rng.uniform(-70, -50)
        count = rng.randint(*reads_per_pass)
        yield [frame(kind, tag, base + rng.uniform(-3, 3), antenna) for _ in range(count)]


def serve(
    kind: str,
    tags: list[str],
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    seed: int = 0,
    gap_s: float = 0.0,
) -> tuple[socketserver.ThreadingTCPServer, int]:
    """Start a simulator. Each client gets every pass once, then the connection closes."""

    class Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            for burst in passes(kind, tags, seed=seed):
                for chunk in burst:
                    self.request.sendall(chunk)
                    if gap_s:
                        time.sleep(gap_s)

    server = socketserver.ThreadingTCPServer((host, port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def read_tcp(
    host: str, port: int, on_bytes: Callable[[bytes], None], *, timeout_s: float = 5.0
) -> None:
    """Connect and hand every received chunk to `on_bytes` until the reader closes."""
    with socket.create_connection((host, port), timeout=timeout_s) as conn:
        while data := conn.recv(4096):
            on_bytes(data)
