"""Reader adapters: bytes from a reader in, raw tag reads out. One interface, two tag types.

Vendor protocols are not settled (brief 3.3: local availability is unverified), so the adapters
speak one documented line protocol and keep the tag-type rules in one place each. A real reader
whose protocol differs gets a new adapter class (or a converter in front of one); nothing
outside this file knows the wire format.

Line protocol (ASCII, one read per line, CR LF or LF):

    UHF,<EPC hex 8-64>,<rssi dBm>[,<antenna 1-64>]
    FDXB,<15 digits: country 3 + national 12>[,<antenna 1-64>]

Lines that do not parse are counted in `malformed` and skipped. Low-frequency readers give no
signal strength, so the FDX-B adapter reports a fixed, configurable `default_rssi_dbm`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

MAX_LINE = 256  # a longer line without a newline is noise, not a read
_HEX = re.compile(r"^[0-9A-Fa-f]{8,64}$")
_DIGITS15 = re.compile(r"^[0-9]{15}$")


@dataclass(frozen=True, slots=True)
class RawRead:
    ts: datetime
    tag_id: str
    tag_type: str  # uhf_epc | lf_fdx_b
    antenna: int
    rssi: float


class ReaderAdapter(Protocol):
    tag_type: str
    malformed: int

    def feed(self, data: bytes, now: datetime) -> list[RawRead]:
        """Accept a chunk of bytes (any split) and return the complete reads it finished."""
        ...


class _LineAdapter:
    tag_type = ""
    prefix = ""

    def __init__(self) -> None:
        self._buf = b""
        self.malformed = 0

    def feed(self, data: bytes, now: datetime) -> list[RawRead]:
        self._buf += data
        reads: list[RawRead] = []
        *lines, self._buf = self._buf.split(b"\n")
        if len(self._buf) > MAX_LINE:
            self._buf = b""
            self.malformed += 1
        for raw in lines:
            line = raw.strip(b"\r ").decode("ascii", errors="replace")
            if not line:
                continue
            try:
                reads.append(self.parse(line.split(","), now))
            except ValueError:
                self.malformed += 1
        return reads

    def parse(self, fields: list[str], now: datetime) -> RawRead:
        raise NotImplementedError

    @staticmethod
    def _antenna(text: str | None) -> int:
        antenna = int(text) if text else 1
        if not 1 <= antenna <= 64:
            raise ValueError("antenna")
        return antenna


class UhfAdapter(_LineAdapter):
    """UHF EPC tags: uppercase hex EPC and a measured RSSI."""

    tag_type = "uhf_epc"

    def parse(self, fields: list[str], now: datetime) -> RawRead:
        if fields[0] != "UHF" or len(fields) not in (3, 4) or not _HEX.match(fields[1]):
            raise ValueError("uhf frame")
        rssi = float(fields[2])
        if not -120 <= rssi <= 20:
            raise ValueError("rssi")
        return RawRead(
            now,
            fields[1].upper(),
            self.tag_type,
            self._antenna(fields[3] if len(fields) == 4 else None),
            rssi,
        )


class FdxbAdapter(_LineAdapter):
    """ISO 11784/11785 FDX-B (134.2 kHz): 15 digits, no signal strength."""

    tag_type = "lf_fdx_b"

    def __init__(self, default_rssi_dbm: float = -60.0) -> None:
        super().__init__()
        self.default_rssi_dbm = default_rssi_dbm

    def parse(self, fields: list[str], now: datetime) -> RawRead:
        if fields[0] != "FDXB" or len(fields) not in (2, 3) or not _DIGITS15.match(fields[1]):
            raise ValueError("fdxb frame")
        antenna = self._antenna(fields[2] if len(fields) == 3 else None)
        return RawRead(now, fields[1], self.tag_type, antenna, self.default_rssi_dbm)
