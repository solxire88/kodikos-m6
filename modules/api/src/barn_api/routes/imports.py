"""records: CSV import of cows, tags, repro and health events.

All or nothing: rows are written inside one transaction, which is committed only when
`dry_run` is false and no row failed. A dry run does the same work and rolls it back,
so its report also catches database conflicts (duplicates, tags already in use).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Body

from barn_api.auth import Conn, User
from barn_api.csv_import import MAX_IMPORT_BYTES, ImportRow, RowError, decode, parse
from barn_api.db import audit
from barn_api.errors import ApiError
from barn_api.routes.cows import assign_tag, group_id_for, insert_event
from barn_contracts.http_models import ImportReport

router = APIRouter(tags=["records"])


class ImportKind(StrEnum):
    cows = "cows"
    tags = "tags"
    repro = "repro"
    health = "health"


def _cow_id(conn: psycopg.Connection[Any], site_id: str, farm_number: str) -> str | None:
    row = conn.execute(
        "SELECT cow_id FROM cow WHERE site_id = %s AND farm_number = %s", (site_id, farm_number)
    ).fetchone()
    return row["cow_id"] if row else None


def _apply_row(
    conn: psycopg.Connection[Any], kind: str, site_id: str, user_id: int, row: ImportRow
) -> RowError | None:
    v = row.values
    farm_number = v["farm_number"]

    if kind == "cows":
        dam = _cow_id(conn, site_id, v["dam_farm_number"]) if v.get("dam_farm_number") else None
        created = conn.execute(
            """
            INSERT INTO cow (site_id, cow_id, farm_number, name, birth_date, breed, sex,
                             dam_cow_id, dam_farm_number, sire, acquired_date, acquired_source,
                             status, group_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING RETURNING cow_id
            """,
            (
                site_id,
                farm_number,
                farm_number,
                v.get("name"),
                v.get("birth_date"),
                v.get("breed"),
                v.get("sex", "female"),
                dam,
                v.get("dam_farm_number"),
                v.get("sire"),
                v.get("acquired_date"),
                v.get("acquired_source"),
                v["status"],
                group_id_for(conn, site_id, v.get("group")),
            ),
        ).fetchone()
        if created is None:
            return RowError(
                row.row, "farm_number", "error.import.cow_exists", {"farm_number": farm_number}
            )
        return None

    cow_id = _cow_id(conn, site_id, farm_number)
    if cow_id is None:
        return RowError(
            row.row, "farm_number", "error.import.cow_not_found", {"farm_number": farm_number}
        )

    if kind == "tags":
        try:
            assign_tag(conn, site_id, cow_id, v["tag_id"], v["tag_type"], v.get("valid_from"))
        except ApiError as exc:
            return RowError(row.row, "tag_id", exc.key, {"tag_id": v["tag_id"]})
        return None

    table = "repro_event" if kind == "repro" else "health_event"
    duplicate = conn.execute(
        f"SELECT 1 FROM {table} WHERE site_id = %s AND cow_id = %s AND kind = %s"
        " AND event_date = %s",
        (site_id, cow_id, v["kind"], v["event_date"]),
    ).fetchone()
    if duplicate:
        return RowError(row.row, "event_date", "error.import.duplicate_event")
    insert_event(
        conn,
        site_id=site_id,
        cow_id=cow_id,
        author_id=user_id,
        kind=v["kind"],
        event_date=v["event_date"],
        details=v.get("details", {}),
        entry_source="import",
    )
    return None


@router.post("/imports/records", operation_id="importRecordsCsv", response_model=ImportReport)
def import_records(
    user: User,
    conn: Conn,
    kind: ImportKind,
    body: Annotated[bytes, Body(media_type="text/csv")],
    dry_run: bool = True,
) -> dict[str, Any]:
    if len(body) > MAX_IMPORT_BYTES:
        raise ApiError(413, "error.import.too_large", {"max_bytes": MAX_IMPORT_BYTES})
    text = decode(body)
    if text is None:
        raise ApiError(422, "error.import.encoding")

    parsed = parse(kind.value, text)
    errors = list(parsed.errors)
    rows_ok = 0
    for row in parsed.rows:
        try:
            with conn.transaction():  # savepoint: one bad row does not abort the others
                error = _apply_row(conn, kind.value, user.site_id, user.id, row)
                if error:
                    raise _RowFailed(error)
        except _RowFailed as failed:
            errors.append(failed.error)
            continue
        except (psycopg.errors.IntegrityError, psycopg.errors.DataError):
            errors.append(RowError(row.row, None, "error.import.db_rejected"))
            continue
        rows_ok += 1

    errors.sort(key=lambda e: e.row)
    committed = not dry_run and not errors
    if committed:
        audit(
            conn,
            site_id=user.site_id,
            user_id=user.id,
            action="records.import",
            entity_type="import",
            entity_id=kind.value,
            details={"rows_total": parsed.rows_total, "rows_ok": rows_ok},
        )
        conn.commit()
    else:
        conn.rollback()
    return {
        "kind": kind.value,
        "dry_run": dry_run,
        "rows_total": parsed.rows_total,
        "rows_ok": rows_ok,
        "errors": [e.as_contract() for e in errors],
    }


class _RowFailed(Exception):
    """Rolls back the row's savepoint while keeping its error for the report."""

    def __init__(self, error: RowError) -> None:
        super().__init__(error.key)
        self.error = error
