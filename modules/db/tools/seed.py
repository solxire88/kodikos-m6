"""Apply modules/db/seed/*.sql in order, in one transaction. Safe to run again.

The admin password is read from SEED_ADMIN_PASSWORD, hashed here in the format the API
verifies (scrypt, see password_hash below) and sent as a bound parameter. Neither the
password nor the hash is written to a file. Without SEED_ADMIN_PASSWORD the admin user
is skipped.

Usage (from modules/db): uv run python -m tools.seed [--url URL]
DATABASE_URL is used when --url is not given.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import sys
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"


# app_user.password_hash format, as modules/api verifies it:
#   scrypt$<N>$<r>$<p>$<salt b64url, no padding>$<derived key b64url, no padding>
SCRYPT_N, SCRYPT_R, SCRYPT_P, SCRYPT_DKLEN = 2**14, 8, 1, 32


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt if salt is not None else os.urandom(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(dk)}"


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
            " set_config('barn.seed_admin_password_hash', %s, true)",
            (admin_username or "admin", password_hash(admin_password) if admin_password else ""),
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
