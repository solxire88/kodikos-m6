#!/usr/bin/env python3
"""Print the module status board (docs/plan/BOARD.md).

Usage: python3 scripts/board.py [--status "in progress"] [--wave 1]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BOARD = Path(__file__).resolve().parent.parent / "docs" / "plan" / "BOARD.md"
COLORS = {
    "not started": "\033[90m",
    "in progress": "\033[33m",
    "ready for integration": "\033[36m",
    "done": "\033[32m",
}


def rows() -> tuple[list[str], list[list[str]]]:
    lines: list[str] = []
    for ln in BOARD.read_text(encoding="utf-8").splitlines():
        if ln.startswith("|"):
            lines.append(ln)
        elif lines:
            break  # only the first table (the module board)
    header = [c.strip() for c in lines[0].strip("|").split("|")]
    body = [[c.strip().strip("`") for c in ln.strip("|").split("|")] for ln in lines[2:]]
    return header, body


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status")
    ap.add_argument("--wave")
    args = ap.parse_args()
    header, body = rows()
    idx = {h: i for i, h in enumerate(header)}
    if args.status:
        body = [r for r in body if r[idx["status"]] == args.status]
    if args.wave:
        body = [r for r in body if r[idx["wave"]] == args.wave]
    widths = [
        max(len(header[i]), *(len(r[i]) for r in body)) if body else len(header[i])
        for i in range(len(header))
    ]
    tty = sys.stdout.isatty()
    print("  ".join(h.ljust(w) for h, w in zip(header, widths, strict=True)))
    print("  ".join("-" * w for w in widths))
    for r in body:
        line = "  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True))
        color = COLORS.get(r[idx["status"]], "") if tty else ""
        print(f"{color}{line}\033[0m" if color else line)
    counts: dict[str, int] = {}
    for r in body:
        counts[r[idx["status"]]] = counts.get(r[idx["status"]], 0) + 1
    print("\n" + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
