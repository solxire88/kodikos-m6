"""Seed files: generated ones are fresh, the mock manifest is valid, seeding is idempotent."""

from __future__ import annotations

import json
import re

import pytest
from tools import gen_seed
from tools.seed import SEED_DIR, apply_seed, password_hash, seed_files

from barn_contracts.validation import errors
from tests.conftest import ADMIN_PASSWORD


def test_generated_seed_files_are_up_to_date():
    for name, build in gen_seed.GENERATED.items():
        committed = (SEED_DIR / name).read_text(encoding="utf-8")
        assert committed == build(), f"seed/{name} is stale: run `make -C modules/db gen-seed`"


def test_seed_manifest_is_a_valid_model_manifest():
    sql = (SEED_DIR / "002_models.sql").read_text(encoding="utf-8")
    raw = re.search(r"'(\{.*\})'::jsonb", sql, re.S)
    assert raw, "manifest literal not found"
    manifest = json.loads(raw.group(1).replace("''", "'"))
    assert errors("model-manifest", manifest) == []


def test_no_secret_in_seed_files():
    for f in seed_files():
        text = f.read_text(encoding="utf-8")
        assert "scrypt$16384" not in text and "$2a$" not in text, f"{f.name} has a hash"


@pytest.mark.db
def test_seed_loads_the_dev_site(seeded_db):
    import psycopg

    with psycopg.connect(seeded_db) as conn:

        def one(sql: str):
            return conn.execute(sql).fetchone()[0]

        assert one("SELECT count(*) FROM cow WHERE site_id = 'site-dev'") == gen_seed.HERD_SIZE
        assert one("SELECT count(*) FROM camera") == 1
        assert one("SELECT count(*) FROM reader") == 2
        assert one("SELECT count(*) FROM zone WHERE reader_id IS NOT NULL") == 2
        assert one("SELECT count(DISTINCT cow_id) FROM cfg_v_tag_cow") == gen_seed.HERD_SIZE
        assert one("SELECT count(DISTINCT cow_id) FROM cfg_v_device_cow") == gen_seed.HERD_SIZE
        assert one("SELECT count(*) FROM agent_v_cow_summary WHERE parity >= 1") == 40
        assert one("SELECT count(*) FROM cow WHERE group_id IS NULL") == 0
        assert one("SELECT model_name FROM cfg_v_model_schedule") == "cow-behav"
        assert one("SELECT count(*) FROM cfg_v_signal_binding") == 6


def _verify(password: str, stored: str) -> bool:
    """Independent check of the API's format: scrypt$N$r$p$salt$dk (base64url, no padding)."""
    import base64
    import hashlib
    import hmac

    def unb64(text: str) -> bytes:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))

    algo, n, r, p, salt, expected = stored.split("$")
    want = unb64(expected)
    got = hashlib.scrypt(
        password.encode(), salt=unb64(salt), n=int(n), r=int(r), p=int(p), dklen=len(want)
    )
    return algo == "scrypt" and hmac.compare_digest(got, want)


def test_password_hash_format_matches_the_api():
    stored = password_hash("correct horse battery", salt=b"\x00" * 16)
    assert stored.startswith("scrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA$")
    assert _verify("correct horse battery", stored)
    assert not _verify("wrong", stored)
    assert password_hash("x") != password_hash("x"), "random salt"


@pytest.mark.db
def test_admin_password_is_stored_in_the_api_format(seeded_db):
    import psycopg

    with psycopg.connect(seeded_db) as conn:
        row = conn.execute(
            "SELECT role, password_hash FROM app_user WHERE username = 'admin'"
        ).fetchone()
    assert row is not None
    role, stored = row
    assert role == "admin"
    assert stored.startswith("scrypt$")
    assert _verify(ADMIN_PASSWORD, stored)


@pytest.mark.db
def test_seed_is_idempotent(seeded_db):
    import psycopg

    tables = ["cow", "cow_tag", "device", "device_assignment", "repro_event", "zone",
              "model_registry", "signal_binding", "model_schedule", "app_user"]  # fmt: skip
    count_sql = " UNION ALL ".join(f"SELECT '{t}', count(*) FROM {t}" for t in tables)
    with psycopg.connect(seeded_db) as conn:
        before = dict(conn.execute(count_sql).fetchall())
    apply_seed(seeded_db, admin_password="another-password")
    with psycopg.connect(seeded_db) as conn:
        after = dict(conn.execute(count_sql).fetchall())
        stored = conn.execute(
            "SELECT password_hash FROM app_user WHERE username = 'admin'"
        ).fetchone()[0]
        still_original = _verify(ADMIN_PASSWORD, stored)
    assert after == before
    assert still_original, "re-seeding must not overwrite an existing user"


@pytest.mark.db
def test_admin_user_is_skipped_without_a_password():
    import psycopg

    from barn_testkit.db import migrated_database, require_test_db

    with migrated_database(require_test_db()) as url:
        apply_seed(url)
        with psycopg.connect(url) as conn:
            assert conn.execute("SELECT count(*) FROM app_user").fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM cow").fetchone()[0] == gen_seed.HERD_SIZE
