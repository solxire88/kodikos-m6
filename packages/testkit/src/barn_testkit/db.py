"""Throwaway Postgres databases with all modules/db migrations applied.

Requires the 'db' extra (psycopg) and a reachable TimescaleDB server. Set
TEST_DATABASE_URL to an admin URL, e.g. postgres://barn:barn@localhost:5432/postgres.
Tests should skip when it is not set: use `require_test_db()`.
"""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from barn_testkit.contracts import repo_root

_UP = re.compile(r"--\s*migrate:up\s*\n(.*?)(?=--\s*migrate:down|\Z)", re.S)
_DOWN = re.compile(r"--\s*migrate:down\s*\n(.*)\Z", re.S)


def migration_files() -> list[Path]:
    return sorted((repo_root() / "modules" / "db" / "migrations").glob("*.sql"))


def split_migration(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    up, down = _UP.search(text), _DOWN.search(text)
    if not up or not down:
        raise ValueError(f"{path.name}: needs '-- migrate:up' and '-- migrate:down' sections")
    return up.group(1), down.group(1)


def require_test_db() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        import pytest

        pytest.skip("TEST_DATABASE_URL not set (run `make up` and export it to run DB tests)")
    return url


def _with_db(url: str, dbname: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{dbname}"))


@contextmanager
def migrated_database(admin_url: str, apply_down_check: bool = False) -> Iterator[str]:
    """Create a fresh database, apply every up migration, yield its URL, then drop it."""
    import psycopg

    name = f"test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    url = _with_db(admin_url, name)
    try:
        with psycopg.connect(url, autocommit=True) as conn:
            for f in migration_files():
                up, _ = split_migration(f)
                conn.execute(up)
            if apply_down_check:
                for f in reversed(migration_files()):
                    _, down = split_migration(f)
                    conn.execute(down)
                for f in migration_files():
                    up, _ = split_migration(f)
                    conn.execute(up)
        yield url
    finally:
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
