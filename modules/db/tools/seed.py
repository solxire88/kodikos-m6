"""Apply modules/db/seed/*.sql in order, in one transaction. Safe to run again.

The admin password is read from SEED_ADMIN_PASSWORD and sent to the database as a bound
parameter, then hashed there with bcrypt (pgcrypto). It is never written to a file.
Without SEED_ADMIN_PASSWORD the admin user is skipped.

Usage (from modules/db): uv run python -m tools.seed [--url URL]
DATABASE_URL is used when --url is not given.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"


def seed_files() -> list[Path]:
    return sorted(SEED_DIR.glob("[0-9][0-9][0-9]_*.sql"))


def apply_seed(
    url: str, admin_username: str | None = None, admin_password: str | None = None
) -> list[str]:
    """Apply every seed file. Returns the file names applied."""
    import psycopg

    applied: list[str] = []
    with psycopg.connect(url) as conn:  # one transaction: all or nothing
        conn.execute(
            "SELECT set_config('barn.seed_admin_username', %s, true),"
            " set_config('barn.seed_admin_password', %s, true)",
            (admin_username or "admin", admin_password or ""),
        )
        for f in seed_files():
            conn.execute(f.read_text(encoding="utf-8"))
            applied.append(f.name)
    return applied


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default=os.environ.get("DATABASE_URL"))
    args = parser.parse_args()
    if not args.url:
        print("set DATABASE_URL or pass --url", file=sys.stderr)
        return 2
    password = os.environ.get("SEED_ADMIN_PASSWORD")
    for name in apply_seed(args.url, os.environ.get("SEED_ADMIN_USERNAME"), password):
        print(f"seed {name}")
    if not password:
        print("admin user skipped: SEED_ADMIN_PASSWORD not set")
    return 0


if __name__ == "__main__":
    sys.exit(main())
