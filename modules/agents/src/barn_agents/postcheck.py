"""Post-check: agent text may only contain numbers and cow IDs that appear in tool output.

Brief 3.5: "a post-check rejects any number or cow ID in an agent's text that is absent from its
tool output". Two more rules make it citable: every citation marker `[S1]` must point at a
source the run actually read, and a sentence with a figure in it must carry a marker.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_ARABIC_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?")
_MARKER = re.compile(r"\[S(\d+)\]")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_ID = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*")
_SENTENCES = re.compile(r"(?<=[.!?؟])\s+|\n+")


@dataclass(frozen=True)
class Violation:
    kind: str  # number | date | cow_id | citation.unknown | citation.missing | citation.none
    value: str

    def __str__(self) -> str:
        return f"{self.kind}:{self.value}"


def normalise(text: str) -> str:
    """Western digits, no thousands separators."""
    return _THOUSANDS.sub("", text.translate(_ARABIC_INDIC))


def fmt(value: float | int) -> str:
    """The one way a number is written: whole numbers without a decimal point."""
    if isinstance(value, bool):
        return str(int(value))
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")


class Allowed:
    """Numbers, dates and ID-like tokens found anywhere in tool results.

    A date counts as one value (`2026-12-02`), so its parts do not make `12` or `2` allowed.
    """

    def __init__(self) -> None:
        self.dates: set[str] = set()
        self.numbers: set[str] = set()
        self.ids: set[str] = set()

    @classmethod
    def from_results(cls, results: list[Any]) -> Allowed:
        allowed = cls()
        for r in results:
            allowed._add(r)
        return allowed

    def _add(self, node: Any) -> None:
        if isinstance(node, bool) or node is None:
            return
        if isinstance(node, int | float):
            self.numbers.add(fmt(node))
        elif isinstance(node, str):
            text = normalise(node)
            self.dates.update(d[:10] for d in _DATE.findall(text))
            text = _DATE.sub(" ", text)
            self.numbers.update(_NUMBER.findall(text))
            self.ids.update(_ID.findall(text))
        elif isinstance(node, dict):
            for k, v in node.items():
                self._add(k)
                self._add(v)
        elif isinstance(node, list):
            for v in node:
                self._add(v)


def check(text: str, allowed: Allowed, sources: set[int]) -> list[Violation]:
    """Violations in `text`; empty means it passes. `sources` are the valid marker numbers."""
    text = normalise(text)
    found: list[Violation] = []

    markers = [int(m) for m in _MARKER.findall(text)]
    found += [
        Violation("citation.unknown", f"S{n}") for n in dict.fromkeys(markers) if n not in sources
    ]
    if not markers:
        found.append(Violation("citation.none", ""))

    bare = _MARKER.sub("", text)
    dates = [d[:10] for d in _DATE.findall(bare)]
    found += [Violation("date", d) for d in dict.fromkeys(dates) if d not in allowed.dates]
    bare = _DATE.sub(" ", bare)
    ids = [i for i in dict.fromkeys(_ID.findall(bare)) if i not in allowed.ids]
    found += [Violation("cow_id", i) for i in ids]
    # Digits inside an unknown ID are reported once, as the ID.
    leftovers = _ID.sub(" ", bare)
    numbers = dict.fromkeys(_NUMBER.findall(leftovers))
    found += [Violation("number", n) for n in numbers if n not in allowed.numbers]

    for sentence in _SENTENCES.split(text):
        if _NUMBER.search(_MARKER.sub("", sentence)) and not _MARKER.search(sentence):
            found.append(Violation("citation.missing", sentence.strip()[:60]))
    return found
