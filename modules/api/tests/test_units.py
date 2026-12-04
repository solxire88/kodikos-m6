"""Pure unit tests: no database, no network."""

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from barn_api import csv_import
from barn_api.doc_store import resolve, safe_filename, sniff_mime, store
from barn_api.errors import ApiError
from barn_api.records import ReproEvent, derive_repro, parse_event_id, table_for_kind
from barn_api.security import hash_password, issue_token, read_token, verify_password

# ---------------------------------------------------------------- security


def test_password_hash_round_trip():
    stored = hash_password("correct horse battery")
    assert stored.startswith("scrypt$")
    assert verify_password("correct horse battery", stored)
    assert not verify_password("wrong", stored)


@pytest.mark.parametrize("stored", ["", "plain", "bcrypt$1$2$3$4$5", "scrypt$x$8$1$aa$bb"])
def test_malformed_hash_never_verifies(stored):
    assert not verify_password("anything", stored)


def test_token_round_trip_and_expiry():
    token, exp = issue_token("s" * 32, 7, ttl_seconds=60, now=1_000)
    assert exp == 1_060
    assert read_token("s" * 32, token, now=1_030) == 7
    assert read_token("s" * 32, token, now=1_060) is None  # expired


@pytest.mark.parametrize(
    "mutate",
    [
        lambda t: t + "x",
        lambda t: "A" + t[1:],
        lambda t: t.split(".")[0],
        lambda t: "",
        lambda t: "é.é",
    ],
)
def test_tampered_token_rejected(mutate):
    token, _ = issue_token("s" * 32, 7, ttl_seconds=60, now=1_000)
    assert read_token("s" * 32, mutate(token), now=1_010) is None


def test_token_from_other_secret_rejected():
    token, _ = issue_token("a" * 32, 7, ttl_seconds=60, now=1_000)
    assert read_token("b" * 32, token, now=1_010) is None


# ---------------------------------------------------------------- documents


@pytest.mark.parametrize(
    ("data", "mime"),
    [
        (b"%PDF-1.7\n...", "application/pdf"),
        (b"\xff\xd8\xff\xe0rest", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\nrest", "image/png"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
        ("تقرير البيطري".encode(), "text/plain"),
        (b"MZ\x90\x00\x03", None),  # Windows executable
        (b"\x00\x01\x02", None),
        (b"\xff\xfe\xfd", None),  # not UTF-8
    ],
)
def test_sniff_mime(data, mime):
    assert sniff_mime(data) == mime


@pytest.mark.parametrize(
    ("name", "safe"),
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\x\\scan.jpg", "scan.jpg"),
        (".hidden", "hidden"),
        ("a\x00b\nc.txt", "abc.txt"),
        ("", "upload"),
        (None, "upload"),
    ],
)
def test_safe_filename(name, safe):
    assert safe_filename(name) == safe


def test_store_is_content_addressed_and_idempotent(tmp_path: Path):
    sha, rel = store(tmp_path, b"%PDF-1.7 hello")
    assert rel == f"{sha[:2]}/{sha[2:4]}/{sha}"
    assert (tmp_path / rel).read_bytes() == b"%PDF-1.7 hello"
    assert store(tmp_path, b"%PDF-1.7 hello") == (sha, rel)
    assert resolve(tmp_path, rel) == (tmp_path / rel).resolve()


def test_resolve_refuses_paths_outside_store(tmp_path: Path):
    (tmp_path / "outside.txt").write_text("secret")
    store_root = tmp_path / "store"
    store_root.mkdir()
    assert resolve(store_root, "../outside.txt") is None
    assert resolve(store_root, "missing/file") is None


# ---------------------------------------------------------------- records


def test_table_for_kind():
    assert table_for_kind("insemination") == "repro_event"
    assert table_for_kind("hoof_trim") == "health_event"
    assert table_for_kind("status_change") == "cow_status_event"
    with pytest.raises(ApiError):
        table_for_kind("milking")


def test_parse_event_id():
    assert parse_event_id("repro_event:12") == ("repro_event", 12)
    for bad in ("alert:1", "repro_event:x", "repro_event", "health_event:-1"):
        with pytest.raises(ApiError):
            parse_event_id(bad)


TODAY = date(2026, 12, 4)


def _ev(kind, d, **details):
    return ReproEvent(kind, d, details)


def test_repro_open_after_calving():
    s = derive_repro([_ev("calving", date(2026, 10, 1))], "lactating", TODAY)
    assert (s.parity, s.days_in_milk, s.repro_status) == (1, 64, "open")


def test_repro_inseminated_then_due_for_check():
    events = [_ev("calving", date(2026, 6, 1)), _ev("insemination", date(2026, 11, 20))]
    assert derive_repro(events, "lactating", TODAY).repro_status == "inseminated"
    events[1] = _ev("insemination", date(2026, 10, 1))
    assert derive_repro(events, "lactating", TODAY).repro_status == "due_for_check"


def test_repro_pregnant_sets_expected_calving():
    events = [
        _ev("insemination", date(2026, 9, 1)),
        _ev("pregnancy_check", date(2026, 10, 10), result="positive"),
    ]
    s = derive_repro(events, "dry", TODAY)
    assert s.repro_status == "pregnant"
    assert s.expected_calving_date == date(2027, 6, 11)
    assert s.days_in_milk is None  # only for lactating cows


def test_repro_negative_check_is_open_and_old_inseminations_ignored():
    events = [
        _ev("insemination", date(2025, 1, 1)),
        _ev("calving", date(2026, 3, 1)),
        _ev("insemination", date(2026, 9, 1)),
        _ev("pregnancy_check", date(2026, 10, 10), result="negative"),
    ]
    assert derive_repro(events, "lactating", TODAY).repro_status == "open"


def test_repro_none_for_sold():
    assert derive_repro([], "sold", TODAY).repro_status is None


# ---------------------------------------------------------------- CSV import


def test_parse_cows_ok_with_bom_and_semicolons():
    text = csv_import.decode(
        "\ufefffarm_number;status;name;birth_date;group\n"
        "4127;Lactating;Daisy;12/03/2021;A\n\n"
        "4128;heifer;;2023-05-01;\n".encode()
    )
    result = csv_import.parse("cows", text)
    assert result.errors == []
    assert result.rows_total == 2
    first, second = result.rows
    assert first.row == 2 and second.row == 4
    assert first.values == {
        "farm_number": "4127",
        "status": "lactating",
        "name": "Daisy",
        "birth_date": date(2021, 3, 12),
        "group": "A",
    }
    assert "name" not in second.values


def test_parse_reports_missing_columns():
    result = csv_import.parse("tags", "farm_number,tag_id\n1,E200\n")
    assert [(e.row, e.column, e.key) for e in result.errors] == [
        (1, "tag_type", "error.import.missing_column")
    ]
    assert result.rows == []


def test_parse_row_errors_use_message_keys():
    result = csv_import.parse(
        "cows", "farm_number,status,birth_date,sex\n,dry,2021-13-01,x\n5,flying,,\n"
    )
    found = {(e.row, e.column, e.key) for e in result.errors}
    assert found == {
        (2, "farm_number", "error.import.required"),
        (2, "birth_date", "error.import.bad_date"),
        (2, "sex", "error.import.bad_value"),
        (3, "status", "error.import.bad_value"),
    }
    assert all(e.as_contract()["message"]["key"].startswith("error.") for e in result.errors)


def test_parse_events_put_extra_columns_in_details():
    result = csv_import.parse(
        "repro", "farm_number,kind,event_date,sire,result\n4127,insemination,2026-11-02,HOL-77,\n"
    )
    assert result.errors == []
    assert result.rows[0].values["details"] == {"sire": "HOL-77"}
    bad = csv_import.parse("health", "farm_number,kind,event_date\n4127,insemination,2026-11-02\n")
    assert bad.errors[0].key == "error.import.bad_value"


def test_parse_tag_timestamp_is_utc_aware():
    result = csv_import.parse(
        "tags", "farm_number,tag_id,tag_type,valid_from\n4127,E2001,UHF_EPC,2026-11-01T08:00:00\n"
    )
    assert result.rows[0].values["valid_from"] == datetime(2026, 11, 1, 8, tzinfo=UTC)
    assert result.rows[0].values["tag_type"] == "uhf_epc"


def test_decode_rejects_non_utf8():
    assert csv_import.decode("farm_number".encode("utf-16")) is None
