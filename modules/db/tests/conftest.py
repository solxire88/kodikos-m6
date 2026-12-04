"""Shared fixtures: one migrated and seeded throwaway database per test session."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from tools.seed import apply_seed

from barn_testkit.db import migrated_database, require_test_db

ADMIN_PASSWORD = "test-only-password"  # throwaway test databases only


@pytest.fixture(scope="session")
def seeded_db() -> Iterator[str]:
    """URL of a fresh database with every migration and seed file applied."""
    admin = require_test_db()
    with migrated_database(admin) as url:
        apply_seed(url, admin_password=ADMIN_PASSWORD)
        yield url
