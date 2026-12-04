"""cows and records: herd list, cow record, tags, record events and the timeline."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Path, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from barn_api.auth import Conn, User
from barn_api.db import audit
from barn_api.errors import ApiError
from barn_api.records import (
    COW_ID_PATTERN,
    ReproEvent,
    derive_repro,
    event_id,
    parse_event_id,
    table_for_kind,
)
from barn_contracts.http_models import (
    Cow,
    CowCreate,
    CowStatus,
    CowTag,
    CowTagCreate,
    RecordEvent,
    RecordEventCreate,
    RecordEventKind,
    TimelineEntry,
)

router = APIRouter()

CowId = Annotated[str, Path(pattern=COW_ID_PATTERN)]


class CowPage(BaseModel):
    items: list[dict[str, Any]]
    next_cursor: str | None = None


def like_pattern(q: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", q) + "%"


def require_cow(conn: psycopg.Connection[Any], site_id: str, cow_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT c.*, g.name AS group_name FROM cow c LEFT JOIN cow_group g ON g.id = c.group_id"
        " WHERE c.site_id = %s AND c.cow_id = %s",
        (site_id, cow_id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "error.cow.not_found", {"cow_id": cow_id})
    return row


def group_id_for(conn: psycopg.Connection[Any], site_id: str, name: str | None) -> int | None:
    if not name:
        return None
    row = conn.execute(
        "INSERT INTO cow_group (site_id, name) VALUES (%s, %s)"
        " ON CONFLICT (site_id, name) DO UPDATE SET name = EXCLUDED.name RETURNING id",
        (site_id, name),
    ).fetchone()
    return row["id"]


# ---------------------------------------------------------------- cows


@router.get("/cows", operation_id="listCows", tags=["cows"], response_model=CowPage)
def list_cows(
    user: User,
    conn: Conn,
    q: str | None = None,
    status: CowStatus | None = None,
    group: str | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT c.cow_id, c.farm_number, c.name, c.status, g.name AS "group",
               (SELECT count(*) FROM alert a WHERE a.site_id = c.site_id AND a.cow_id = c.cow_id
                  AND a.status IN ('open', 'acknowledged'))::int AS open_alerts,
               (SELECT t.tag_id FROM cow_tag t WHERE t.site_id = c.site_id
                  AND t.cow_id = c.cow_id AND t.valid_to IS NULL
                ORDER BY (t.tag_type = 'visual'), t.valid_from DESC LIMIT 1) AS active_tag
        FROM cow c LEFT JOIN cow_group g ON g.id = c.group_id
        WHERE c.site_id = %(site)s
          AND (%(status)s::text IS NULL OR c.status = %(status)s)
          AND (%(group)s::text IS NULL OR g.name = %(group)s)
          AND (%(q)s::text IS NULL OR c.farm_number ILIKE %(like)s OR c.name ILIKE %(like)s
               OR EXISTS (SELECT 1 FROM cow_tag t WHERE t.site_id = c.site_id
                          AND t.cow_id = c.cow_id AND t.tag_id ILIKE %(like)s))
          AND (%(cursor)s::text IS NULL OR c.cow_id > %(cursor)s)
        ORDER BY c.cow_id
        LIMIT %(limit)s
        """,
        {
            "site": user.site_id,
            "status": status.value if status else None,
            "group": group,
            "q": q or None,
            "like": like_pattern(q or ""),
            "cursor": cursor,
            "limit": limit + 1,
        },
    ).fetchall()
    more = len(rows) > limit
    items = rows[:limit]
    return {"items": items, "next_cursor": items[-1]["cow_id"] if more else None}


@router.post("/cows", operation_id="createCow", tags=["cows"], status_code=201, response_model=Cow)
def create_cow(body: CowCreate, user: User, conn: Conn) -> dict[str, Any]:
    cow_id = body.farm_number.strip()
    if not re.fullmatch(COW_ID_PATTERN, cow_id):
        raise ApiError(422, "error.cow.farm_number_invalid", {"farm_number": body.farm_number})
    dam = None
    if body.dam_farm_number:
        dam = conn.execute(
            "SELECT cow_id FROM cow WHERE site_id = %s AND farm_number = %s",
            (user.site_id, body.dam_farm_number),
        ).fetchone()
    try:
        conn.execute(
            """
            INSERT INTO cow (site_id, cow_id, farm_number, name, birth_date, breed, sex,
                             dam_cow_id, dam_farm_number, sire, acquired_date, acquired_source,
                             status, group_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                user.site_id,
                cow_id,
                cow_id,
                body.name,
                body.birth_date,
                body.breed,
                body.sex.value if body.sex else "female",
                dam["cow_id"] if dam else None,
                body.dam_farm_number,
                body.sire,
                body.acquired_date,
                body.acquired_source,
                body.status.value,
                group_id_for(conn, user.site_id, body.group),
            ),
        )
    except psycopg.errors.UniqueViolation as exc:
        raise ApiError(409, "error.cow.exists", {"farm_number": cow_id}) from exc
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="cow.create",
        entity_type="cow",
        entity_id=cow_id,
    )
    conn.commit()
    return cow_record(conn, user.site_id, cow_id)


@router.get("/cows/{cow_id}", operation_id="getCow", tags=["cows"], response_model=Cow)
def get_cow(cow_id: CowId, user: User, conn: Conn) -> dict[str, Any]:
    return cow_record(conn, user.site_id, cow_id)


def cow_record(conn: psycopg.Connection[Any], site_id: str, cow_id: str) -> dict[str, Any]:
    cow = require_cow(conn, site_id, cow_id)
    events = conn.execute(
        """
        SELECT kind, event_date, details FROM repro_event r
        WHERE r.site_id = %s AND r.cow_id = %s
          AND NOT EXISTS (SELECT 1 FROM repro_event c WHERE c.corrects_event_id = r.id)
        """,
        (site_id, cow_id),
    ).fetchall()
    summary = derive_repro(
        [ReproEvent(e["kind"], e["event_date"], e["details"] or {}) for e in events],
        cow["status"],
        datetime.now(UTC).date(),
    )
    return {
        "cow_id": cow["cow_id"],
        "site_id": cow["site_id"],
        "farm_number": cow["farm_number"],
        "name": cow["name"],
        "birth_date": cow["birth_date"],
        "breed": cow["breed"],
        "sex": cow["sex"],
        "dam_farm_number": cow["dam_farm_number"],
        "sire": cow["sire"],
        "acquired_date": cow["acquired_date"],
        "acquired_source": cow["acquired_source"],
        "status": cow["status"],
        "group": cow["group_name"],
        "photo_document_id": cow["photo_document_id"],
        "parity": summary.parity,
        "days_in_milk": summary.days_in_milk,
        "repro_status": summary.repro_status,
        "expected_calving_date": summary.expected_calving_date,
        "capabilities": [],
        "created_at": cow["created_at"],
    }


# ---------------------------------------------------------------- tags

TAG_COLUMNS = "id, tag_id, tag_type, valid_from, valid_to"


@router.get(
    "/cows/{cow_id}/tags", operation_id="listCowTags", tags=["cows"], response_model=list[CowTag]
)
def list_tags(cow_id: CowId, user: User, conn: Conn) -> list[dict[str, Any]]:
    require_cow(conn, user.site_id, cow_id)
    return conn.execute(
        f"SELECT {TAG_COLUMNS} FROM cow_tag WHERE site_id = %s AND cow_id = %s"
        " ORDER BY valid_from DESC",
        (user.site_id, cow_id),
    ).fetchall()


def assign_tag(
    conn: psycopg.Connection[Any],
    site_id: str,
    cow_id: str,
    tag_id: str,
    tag_type: str,
    valid_from: datetime | None,
) -> dict[str, Any]:
    """Close the cow's active tag of the same type, then open the new one."""
    start = valid_from or datetime.now(UTC)
    try:
        conn.execute(
            "UPDATE cow_tag SET valid_to = %s WHERE site_id = %s AND cow_id = %s"
            " AND tag_type = %s AND valid_to IS NULL",
            (start, site_id, cow_id, tag_type),
        )
        return conn.execute(
            "INSERT INTO cow_tag (site_id, cow_id, tag_id, tag_type, valid_from)"
            f" VALUES (%s, %s, %s, %s, %s) RETURNING {TAG_COLUMNS}",
            (site_id, cow_id, tag_id, tag_type, start),
        ).fetchone()
    except psycopg.errors.UniqueViolation as exc:
        raise ApiError(409, "error.tag.in_use", {"tag_id": tag_id}) from exc
    except psycopg.errors.CheckViolation as exc:
        raise ApiError(409, "error.tag.overlap", {"tag_id": tag_id}) from exc


@router.post(
    "/cows/{cow_id}/tags",
    operation_id="addCowTag",
    tags=["cows"],
    status_code=201,
    response_model=CowTag,
)
def add_tag(cow_id: CowId, body: CowTagCreate, user: User, conn: Conn) -> dict[str, Any]:
    require_cow(conn, user.site_id, cow_id)
    tag = assign_tag(
        conn, user.site_id, cow_id, body.tag_id.strip(), body.tag_type.value, body.valid_from
    )
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="cow.tag_assign",
        entity_type="cow",
        entity_id=cow_id,
        details={"tag_id": tag["tag_id"], "tag_type": tag["tag_type"]},
    )
    conn.commit()
    return tag


# ---------------------------------------------------------------- record events

EVENTS_SQL = """
SELECT 'repro_event' AS tbl, id, kind, event_date, details, alert_id, corrects_event_id,
       author_id, entry_source, created_at
FROM repro_event WHERE site_id = %(site)s AND cow_id = %(cow)s
UNION ALL
SELECT 'health_event', id, kind, event_date, details, alert_id, corrects_event_id,
       author_id, entry_source, created_at
FROM health_event WHERE site_id = %(site)s AND cow_id = %(cow)s
UNION ALL
SELECT 'cow_status_event', s.id, 'status_change', s.effective_date,
       jsonb_build_object('status', s.status, 'group', g.name), NULL::bigint, NULL::bigint,
       s.author_id, s.entry_source, s.created_at
FROM cow_status_event s LEFT JOIN cow_group g ON g.id = s.group_id
WHERE s.site_id = %(site)s AND s.cow_id = %(cow)s
ORDER BY event_date DESC, created_at DESC
"""


def _event_out(row: dict[str, Any]) -> dict[str, Any]:
    corrects = row["corrects_event_id"]
    return {
        "event_id": event_id(row["tbl"], row["id"]),
        "kind": row["kind"],
        "event_date": row["event_date"],
        "details": row["details"] or {},
        "alert_id": row["alert_id"],
        "corrects_event_id": event_id(row["tbl"], corrects) if corrects else None,
        "author_id": row["author_id"] or 0,  # 0 = written by a system component
        "entry_source": row["entry_source"],
        "created_at": row["created_at"],
    }


def cow_events(conn: psycopg.Connection[Any], site_id: str, cow_id: str) -> list[dict[str, Any]]:
    return [_event_out(r) for r in conn.execute(EVENTS_SQL, {"site": site_id, "cow": cow_id})]


@router.get(
    "/cows/{cow_id}/events",
    operation_id="listCowEvents",
    tags=["records"],
    response_model=list[RecordEvent],
)
def list_events(
    cow_id: CowId, user: User, conn: Conn, kind: RecordEventKind | None = None
) -> list[dict[str, Any]]:
    require_cow(conn, user.site_id, cow_id)
    events = cow_events(conn, user.site_id, cow_id)
    return [e for e in events if kind is None or e["kind"] == kind.value]


def insert_event(
    conn: psycopg.Connection[Any],
    *,
    site_id: str,
    cow_id: str,
    author_id: int,
    kind: str,
    event_date: date,
    details: dict[str, Any],
    alert_id: int | None = None,
    corrects_event_id: str | None = None,
    entry_source: str = "manual",
) -> dict[str, Any]:
    table = table_for_kind(kind)
    corrects: int | None = None
    if corrects_event_id:
        corr_table, corrects = parse_event_id(corrects_event_id)
        exists = (
            table == corr_table
            and table != "cow_status_event"
            and conn.execute(
                f"SELECT 1 FROM {table} WHERE id = %s AND site_id = %s AND cow_id = %s",
                (corrects, site_id, cow_id),
            ).fetchone()
        )
        if not exists:
            raise ApiError(422, "error.event.bad_correction", {"event_id": corrects_event_id})

    try:
        if table == "cow_status_event":
            status = str(details.get("status", ""))
            if status not in {s.value for s in CowStatus}:
                raise ApiError(422, "error.event.bad_status", {"status": status})
            group_id = group_id_for(conn, site_id, details.get("group"))
            row = conn.execute(
                "INSERT INTO cow_status_event (site_id, cow_id, status, group_id, effective_date,"
                " author_id, entry_source) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (site_id, cow_id, status, group_id, event_date, author_id, entry_source),
            ).fetchone()
            conn.execute(
                "UPDATE cow SET status = %s, group_id = COALESCE(%s, group_id), updated_at = now()"
                " WHERE site_id = %s AND cow_id = %s",
                (status, group_id, site_id, cow_id),
            )
        else:
            row = conn.execute(
                f"INSERT INTO {table} (site_id, cow_id, kind, event_date, details, alert_id,"
                " corrects_event_id, author_id, entry_source)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    site_id,
                    cow_id,
                    kind,
                    event_date,
                    Jsonb(details),
                    alert_id,
                    corrects,
                    author_id,
                    entry_source,
                ),
            ).fetchone()
    except psycopg.errors.ForeignKeyViolation as exc:
        raise ApiError(422, "error.event.bad_reference") from exc
    return {"event_id": event_id(table, row["id"]), "table": table}


@router.post(
    "/cows/{cow_id}/events",
    operation_id="createCowEvent",
    tags=["records"],
    status_code=201,
    response_model=RecordEvent,
)
def create_event(cow_id: CowId, body: RecordEventCreate, user: User, conn: Conn) -> dict[str, Any]:
    require_cow(conn, user.site_id, cow_id)
    created = insert_event(
        conn,
        site_id=user.site_id,
        cow_id=cow_id,
        author_id=user.id,
        kind=body.kind.value,
        event_date=body.event_date,
        details=body.details or {},
        alert_id=body.alert_id,
        corrects_event_id=body.corrects_event_id,
    )
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="record.create",
        entity_type="record_event",
        entity_id=created["event_id"],
        details={"cow_id": cow_id, "kind": body.kind.value},
    )
    conn.commit()
    return next(
        e for e in cow_events(conn, user.site_id, cow_id) if e["event_id"] == created["event_id"]
    )


# ---------------------------------------------------------------- timeline


@router.get(
    "/cows/{cow_id}/timeline",
    operation_id="getCowTimeline",
    tags=["cows"],
    response_model=list[TimelineEntry],
)
def timeline(
    cow_id: CowId,
    user: User,
    conn: Conn,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
) -> list[dict[str, Any]]:
    require_cow(conn, user.site_id, cow_id)
    site = user.site_id
    entries: list[dict[str, Any]] = []
    for e in cow_events(conn, site, cow_id):
        entries.append(
            {
                "ts": datetime.combine(e["event_date"], time.min, UTC),
                "kind": "record_event",
                "title": {"key": f"timeline.event.{e['kind']}"},
                "ref": {"type": "event", "id": e["event_id"]},
            }
        )
    for a in conn.execute(
        "SELECT id, opened_at, title_key, title_params FROM alert"
        " WHERE site_id = %s AND cow_id = %s",
        (site, cow_id),
    ):
        entries.append(
            {
                "ts": a["opened_at"],
                "kind": "alert",
                "title": {"key": a["title_key"], "params": a["title_params"] or None},
                "ref": {"type": "alert", "id": str(a["id"])},
            }
        )
    for n in conn.execute(
        "SELECT id, created_at, category FROM cow_note"
        " WHERE site_id = %s AND cow_id = %s AND deleted_at IS NULL",
        (site, cow_id),
    ):
        entries.append(
            {
                "ts": n["created_at"],
                "kind": "note",
                "title": {"key": f"timeline.note.{n['category']}"},
                "ref": {"type": "note", "id": str(n["id"])},
            }
        )
    for d in conn.execute(
        "SELECT id, uploaded_at, category, filename FROM cow_document"
        " WHERE site_id = %s AND cow_id = %s AND deleted_at IS NULL",
        (site, cow_id),
    ):
        entries.append(
            {
                "ts": d["uploaded_at"],
                "kind": "document",
                "title": {
                    "key": f"timeline.document.{d['category']}",
                    "params": {"filename": d["filename"]},
                },
                "ref": {"type": "document", "id": str(d["id"])},
            }
        )

    def in_range(ts: datetime) -> bool:
        return (from_ is None or ts >= _aware(from_)) and (to is None or ts <= _aware(to))

    return sorted((e for e in entries if in_range(e["ts"])), key=lambda e: e["ts"], reverse=True)


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
