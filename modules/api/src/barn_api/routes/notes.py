"""notes: per-cow free-text notes with revisions and soft delete.

Note text is untrusted data: stored and returned as is, never interpreted.
"""

from __future__ import annotations

from typing import Any

import psycopg
from fastapi import APIRouter, Response

from barn_api.auth import Conn, User
from barn_api.db import audit
from barn_api.errors import ApiError
from barn_api.routes.cows import CowId, require_cow
from barn_contracts.http_models import Note, NoteCreate, NoteRevision, NoteUpdate

router = APIRouter(tags=["notes"])

NOTE_COLUMNS = (
    "id, cow_id, author_id, created_at, updated_at, body, language, category, pinned,"
    " alert_id, agent_visible"
)


def _note_out(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "author_id": row["author_id"] or 0}


def _require_note(conn: psycopg.Connection[Any], site_id: str, note_id: int) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {NOTE_COLUMNS} FROM cow_note WHERE id = %s AND site_id = %s"
        " AND deleted_at IS NULL",
        (note_id, site_id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "error.note.not_found", {"note_id": note_id})
    return row


@router.get("/cows/{cow_id}/notes", operation_id="listCowNotes", response_model=list[Note])
def list_notes(cow_id: CowId, user: User, conn: Conn) -> list[dict[str, Any]]:
    require_cow(conn, user.site_id, cow_id)
    rows = conn.execute(
        f"SELECT {NOTE_COLUMNS} FROM cow_note WHERE site_id = %s AND cow_id = %s"
        " AND deleted_at IS NULL ORDER BY pinned DESC, created_at DESC",
        (user.site_id, cow_id),
    ).fetchall()
    return [_note_out(r) for r in rows]


@router.post(
    "/cows/{cow_id}/notes", operation_id="createCowNote", status_code=201, response_model=Note
)
def create_note(cow_id: CowId, body: NoteCreate, user: User, conn: Conn) -> dict[str, Any]:
    require_cow(conn, user.site_id, cow_id)
    try:
        row = conn.execute(
            "INSERT INTO cow_note (site_id, cow_id, author_id, body, language, category, pinned,"
            " alert_id, agent_visible) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
            f" RETURNING {NOTE_COLUMNS}",
            (
                user.site_id,
                cow_id,
                user.id,
                body.body,
                body.language.value if body.language else None,
                body.category.value,
                bool(body.pinned),
                body.alert_id,
                True if body.agent_visible is None else body.agent_visible,
            ),
        ).fetchone()
    except psycopg.errors.ForeignKeyViolation as exc:
        raise ApiError(422, "error.note.bad_alert", {"alert_id": body.alert_id}) from exc
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="note.create",
        entity_type="note",
        entity_id=row["id"],
        details={"cow_id": cow_id},
    )
    conn.commit()
    return _note_out(row)


@router.patch("/notes/{note_id}", operation_id="updateNote", response_model=Note)
def update_note(note_id: int, body: NoteUpdate, user: User, conn: Conn) -> dict[str, Any]:
    note = _require_note(conn, user.site_id, note_id)
    changes = body.model_dump(exclude_unset=True, mode="json")
    changes = {k: v for k, v in changes.items() if v is not None}
    if not changes:
        return _note_out(note)
    if "body" in changes and changes["body"] != note["body"]:
        conn.execute(
            "INSERT INTO cow_note_revision (note_id, previous_body, editor_id) VALUES (%s, %s, %s)",
            (note_id, note["body"], user.id),
        )
    row = conn.execute(
        "UPDATE cow_note SET body = COALESCE(%(body)s, body),"
        " category = COALESCE(%(category)s, category), pinned = COALESCE(%(pinned)s, pinned),"
        " agent_visible = COALESCE(%(agent_visible)s, agent_visible), updated_at = now()"
        f" WHERE id = %(id)s RETURNING {NOTE_COLUMNS}",
        {
            "body": changes.get("body"),
            "category": changes.get("category"),
            "pinned": changes.get("pinned"),
            "agent_visible": changes.get("agent_visible"),
            "id": note_id,
        },
    ).fetchone()
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="note.update",
        entity_type="note",
        entity_id=note_id,
        details={"fields": sorted(changes)},
    )
    conn.commit()
    return _note_out(row)


@router.delete("/notes/{note_id}", operation_id="deleteNote", status_code=204)
def delete_note(note_id: int, user: User, conn: Conn) -> Response:
    _require_note(conn, user.site_id, note_id)
    conn.execute("UPDATE cow_note SET deleted_at = now() WHERE id = %s", (note_id,))
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="note.delete",
        entity_type="note",
        entity_id=note_id,
    )
    conn.commit()
    return Response(status_code=204)


@router.get(
    "/notes/{note_id}/revisions",
    operation_id="listNoteRevisions",
    response_model=list[NoteRevision],
)
def list_revisions(note_id: int, user: User, conn: Conn) -> list[dict[str, Any]]:
    _require_note(conn, user.site_id, note_id)
    rows = conn.execute(
        "SELECT id, note_id, previous_body, editor_id, edited_at FROM cow_note_revision"
        " WHERE note_id = %s ORDER BY edited_at DESC, id DESC",
        (note_id,),
    ).fetchall()
    return [{**r, "editor_id": r["editor_id"] or 0} for r in rows]
