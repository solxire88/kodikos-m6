"""CSV records import: parsing and row validation (no database work here).

Formats (header row required, comma, semicolon or tab separated, UTF-8):

- cows:   farm_number, status, [name, birth_date, breed, sex, group, dam_farm_number,
          sire, acquired_date, acquired_source]
- tags:   farm_number, tag_id, tag_type, [valid_from]
- repro:  farm_number, kind, event_date, [any other column goes into details]
- health: farm_number, kind, event_date, [any other column goes into details]

Dates are YYYY-MM-DD or DD/MM/YYYY. Row numbers are spreadsheet rows (the header is row 1).
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from barn_api.records import HEALTH_KINDS, REPRO_KINDS

MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 20_000

COW_STATUSES = frozenset({"lactating", "dry", "heifer", "sold", "deceased"})
SEXES = frozenset({"female", "male"})
TAG_TYPES = frozenset({"uhf_epc", "lf_fdx_b", "lf_hdx", "visual"})

REQUIRED: dict[str, tuple[str, ...]] = {
    "cows": ("farm_number", "status"),
    "tags": ("farm_number", "tag_id", "tag_type"),
    "repro": ("farm_number", "kind", "event_date"),
    "health": ("farm_number", "kind", "event_date"),
}
OPTIONAL: dict[str, tuple[str, ...]] = {
    "cows": (
        "name",
        "birth_date",
        "breed",
        "sex",
        "group",
        "dam_farm_number",
        "sire",
        "acquired_date",
        "acquired_source",
    ),
    "tags": ("valid_from",),
    "repro": (),
    "health": (),
}
DATE_COLUMNS = frozenset({"birth_date", "acquired_date", "event_date"})


@dataclass(frozen=True)
class RowError:
    row: int
    column: str | None
    key: str
    params: dict[str, Any] = field(default_factory=dict)

    def as_contract(self) -> dict[str, Any]:
        message: dict[str, Any] = {"key": self.key}
        if self.params:
            message["params"] = self.params
        return {"row": self.row, "column": self.column, "message": message}


@dataclass(frozen=True)
class ImportRow:
    row: int
    values: dict[str, Any]


@dataclass
class ParseResult:
    rows: list[ImportRow] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    rows_total: int = 0


def decode(data: bytes) -> str | None:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return datetime.strptime(value, "%d/%m/%Y").date()


def _parse_timestamp(value: str) -> datetime:
    ts = datetime.fromisoformat(value)
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def _dialect(text: str) -> type[csv.Dialect] | csv.Dialect:
    header = text.splitlines()[0] if text else ""
    try:
        return csv.Sniffer().sniff(header, delimiters=",;\t")
    except csv.Error:
        return csv.excel


def parse(kind: str, text: str) -> ParseResult:
    result = ParseResult()
    reader = csv.reader(io.StringIO(text), _dialect(text))
    header_row = next(reader, None)
    if header_row is None:
        result.errors.append(RowError(1, None, "error.import.empty"))
        return result
    header = [h.strip().lower() for h in header_row]
    missing = [c for c in REQUIRED[kind] if c not in header]
    for column in missing:
        result.errors.append(RowError(1, column, "error.import.missing_column"))
    if missing:
        return result

    for line_no, raw in enumerate(reader, start=2):
        if not any(cell.strip() for cell in raw):
            continue
        result.rows_total += 1
        if result.rows_total > MAX_IMPORT_ROWS:
            result.errors.append(
                RowError(line_no, None, "error.import.too_many_rows", {"max": MAX_IMPORT_ROWS})
            )
            break
        cells = {h: (raw[i].strip() if i < len(raw) else "") for i, h in enumerate(header) if h}
        row, errors = _validate(kind, line_no, cells)
        if errors:
            result.errors.extend(errors)
        else:
            result.rows.append(row)
    return result


def _validate(kind: str, line_no: int, cells: dict[str, str]) -> tuple[ImportRow, list[RowError]]:
    errors: list[RowError] = []
    values: dict[str, Any] = {}

    def bad(column: str, key: str, **params: Any) -> None:
        errors.append(RowError(line_no, column, key, params))

    for column in REQUIRED[kind]:
        if not cells.get(column):
            bad(column, "error.import.required")

    known = set(REQUIRED[kind]) | set(OPTIONAL[kind])
    for column, value in cells.items():
        if not value:
            continue
        if column in known:
            if column in DATE_COLUMNS:
                try:
                    values[column] = _parse_date(value)
                except ValueError:
                    bad(column, "error.import.bad_date", value=value)
            elif column == "valid_from":
                try:
                    values[column] = _parse_timestamp(value)
                except ValueError:
                    bad(column, "error.import.bad_timestamp", value=value)
            else:
                values[column] = value
        elif kind in ("repro", "health"):
            values.setdefault("details", {})[column] = value

    allowed: dict[str, frozenset[str]] = {
        "status": COW_STATUSES if kind == "cows" else frozenset(),
        "sex": SEXES,
        "tag_type": TAG_TYPES,
        "kind": REPRO_KINDS if kind == "repro" else HEALTH_KINDS,
    }
    for column, choices in allowed.items():
        value = values.get(column)
        if value is None or not choices:
            continue
        normalised = str(value).lower()
        if normalised not in choices:
            bad(column, "error.import.bad_value", value=str(value))
        else:
            values[column] = normalised

    return ImportRow(line_no, values), errors
