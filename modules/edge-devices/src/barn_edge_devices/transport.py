"""Where a reader's bytes come from: a TCP socket (network readers, the simulator) or a serial port.

A source has one method, `read(timeout_s)`: bytes, or `b""` when nothing arrived in time. It raises
`ConnectionError` or `OSError` when the link is lost; `Reconnecting` then reopens it with backoff,
so a reader that is unplugged and plugged back in needs no restart.
"""

from __future__ import annotations

import contextlib
import logging
import socket
import time
from collections.abc import Callable
from typing import Protocol

log = logging.getLogger("barn_edge_devices")


class Source(Protocol):
    def read(self, timeout_s: float) -> bytes: ...
    def close(self) -> None: ...


class SourceClosed(Exception):
    """The reader ended the stream on purpose (the simulator does after one round of passes)."""


class TcpSource:
    def __init__(self, host: str, port: int, connect_timeout_s: float = 5.0) -> None:
        self._sock = socket.create_connection((host, port), timeout=connect_timeout_s)

    def read(self, timeout_s: float) -> bytes:
        self._sock.settimeout(timeout_s)
        try:
            data = self._sock.recv(4096)
        except TimeoutError:
            return b""
        if not data:
            raise SourceClosed
        return data

    def close(self) -> None:
        self._sock.close()


class SerialSource:
    def __init__(self, port: str, baud: int = 9600) -> None:
        import serial

        self._port = serial.Serial(port, baudrate=baud, timeout=0.1)

    def read(self, timeout_s: float) -> bytes:
        self._port.timeout = timeout_s
        return self._port.read(self._port.in_waiting or 1)

    def close(self) -> None:
        self._port.close()


class Reconnecting:
    """Wrap a source factory: on a lost link, close, wait (1 s doubling to 30 s), open again."""

    def __init__(
        self,
        open_source: Callable[[], Source],
        *,
        sleep: Callable[[float], None] = time.sleep,
        stop_on_close: bool = False,
    ) -> None:
        self._open, self._sleep, self._stop_on_close = open_source, sleep, stop_on_close
        self._source: Source | None = None
        self._delay = 1.0
        self.reconnects = 0

    def read(self, timeout_s: float) -> bytes:
        if self._source is None:
            try:
                self._source = self._open()
            except OSError as err:
                log.warning("reader unreachable (%s), retry in %.0f s", err, self._delay)
                self._sleep(min(self._delay, timeout_s) if timeout_s else 0)
                self._delay = min(self._delay * 2, 30.0)
                return b""
            self._delay = 1.0
        try:
            return self._source.read(timeout_s)
        except SourceClosed:
            self._drop()
            if self._stop_on_close:
                raise
            return b""
        except OSError as err:
            log.warning("reader link lost (%s)", err)
            self._drop()
            self.reconnects += 1
            return b""

    def _drop(self) -> None:
        if self._source is not None:
            with contextlib.suppress(OSError):
                self._source.close()
        self._source = None

    def close(self) -> None:
        self._drop()
