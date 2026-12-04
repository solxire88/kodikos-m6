"""documents: upload, metadata, soft delete and authenticated download.

Files are stored content-addressed (SHA-256) under DOCUMENT_STORE. The type is read
from the bytes; the client's declared content type is ignored.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse

from barn_api.auth import Conn, User
from barn_api.db import audit
from barn_api.doc_store import MAX_DOCUMENT_BYTES, resolve, safe_filename, sniff_mime, store
from barn_api.errors import ApiError
from barn_api.routes.cows import CowId, require_cow
from barn_contracts.http_models import (
    Document,
    DocumentCategory,
    DocumentUpdate,
    Language,
    ReferenceDocument,
)

router = APIRouter(tags=["documents"])

DOC_COLUMNS = (
    "id, cow_id, uploader_id, uploaded_at, filename, mime_type, size_bytes, sha256, category,"
    " document_date, language, alert_id, agent_visible, extraction_status"
)
REFERENCE_COLUMNS = (
    "id, uploader_id, uploaded_at, filename, mime_type, size_bytes, sha256, language,"
    " agent_visible, extraction_status"
)
_READ_CHUNK = 1024 * 1024


def _require_doc(
    conn: psycopg.Connection[Any], site_id: str, document_id: int, *, reference: bool | None = False
) -> dict[str, Any]:
    """A live document of the site. `reference` False: cow documents only; None: either kind.

    Reference-library documents (category 'reference', no cow) have their own endpoints, so the
    cow-document ones answer 404 for them.
    """
    row = conn.execute(
        f"SELECT {DOC_COLUMNS}, storage_path FROM cow_document"
        " WHERE id = %s AND site_id = %s AND deleted_at IS NULL"
        + ("" if reference is None else " AND (category = 'reference') = %s"),
        (document_id, site_id) if reference is None else (document_id, site_id, reference),
    ).fetchone()
    if row is None:
        raise ApiError(404, "error.document.not_found", {"document_id": document_id})
    return row


def _doc_out(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k != "storage_path"}


def _read_limited(upload: UploadFile) -> bytes:
    parts: list[bytes] = []
    total = 0
    while chunk := upload.file.read(_READ_CHUNK):
        total += len(chunk)
        if total > MAX_DOCUMENT_BYTES:
            raise ApiError(413, "error.document.too_large", {"max_bytes": MAX_DOCUMENT_BYTES})
        parts.append(chunk)
    return b"".join(parts)


@router.get(
    "/cows/{cow_id}/documents", operation_id="listCowDocuments", response_model=list[Document]
)
def list_documents(cow_id: CowId, user: User, conn: Conn) -> list[dict[str, Any]]:
    require_cow(conn, user.site_id, cow_id)
    return conn.execute(
        f"SELECT {DOC_COLUMNS} FROM cow_document WHERE site_id = %s AND cow_id = %s"
        " AND deleted_at IS NULL ORDER BY uploaded_at DESC",
        (user.site_id, cow_id),
    ).fetchall()


@router.post(
    "/cows/{cow_id}/documents",
    operation_id="uploadCowDocument",
    status_code=201,
    response_model=Document,
)
def upload_document(
    cow_id: CowId,
    request: Request,
    user: User,
    conn: Conn,
    file: Annotated[UploadFile, File()],
    category: Annotated[DocumentCategory, Form()],
    document_date: Annotated[date | None, Form()] = None,
    language: Annotated[Language | None, Form()] = None,
    alert_id: Annotated[int | None, Form()] = None,
    agent_visible: Annotated[bool, Form()] = True,
) -> dict[str, Any]:
    require_cow(conn, user.site_id, cow_id)
    data = _read_limited(file)
    if not data:
        raise ApiError(422, "error.document.empty")
    mime = sniff_mime(data)
    if mime is None:
        raise ApiError(415, "error.document.type_not_allowed")

    sha, rel = store(request.app.state.settings.document_store, data)
    try:
        row = conn.execute(
            "INSERT INTO cow_document (site_id, cow_id, uploader_id, filename, mime_type,"
            " size_bytes, sha256, storage_path, category, document_date, language, alert_id,"
            " agent_visible) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            f" RETURNING {DOC_COLUMNS}",
            (
                user.site_id,
                cow_id,
                user.id,
                safe_filename(file.filename),
                mime,
                len(data),
                sha,
                rel,
                category.value,
                document_date,
                language.value if language else None,
                alert_id,
                agent_visible,
            ),
        ).fetchone()
    except psycopg.errors.ForeignKeyViolation as exc:
        raise ApiError(422, "error.document.bad_alert", {"alert_id": alert_id}) from exc
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="document.upload",
        entity_type="document",
        entity_id=row["id"],
        details={"cow_id": cow_id, "sha256": sha, "size_bytes": len(data)},
    )
    conn.commit()
    return row


@router.get("/documents/{document_id}", operation_id="getDocument", response_model=Document)
def get_document(document_id: int, user: User, conn: Conn) -> dict[str, Any]:
    return _doc_out(_require_doc(conn, user.site_id, document_id))


@router.patch("/documents/{document_id}", operation_id="updateDocument", response_model=Document)
def update_document(
    document_id: int, body: DocumentUpdate, user: User, conn: Conn
) -> dict[str, Any]:
    doc = _require_doc(conn, user.site_id, document_id)
    changes = body.model_dump(exclude_unset=True, mode="json")
    if not changes:
        return _doc_out(doc)
    if changes.get("category") is None:
        changes.pop("category", None)  # NOT NULL column
    if changes.get("agent_visible") is None:
        changes.pop("agent_visible", None)
    allowed = ("category", "document_date", "language", "agent_visible")
    sets = ", ".join(f"{k} = %({k})s" for k in allowed if k in changes)
    if not sets:
        return _doc_out(doc)
    row = conn.execute(
        f"UPDATE cow_document SET {sets} WHERE id = %(id)s RETURNING {DOC_COLUMNS}",
        {**{k: changes[k] for k in allowed if k in changes}, "id": document_id},
    ).fetchone()
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="document.update",
        entity_type="document",
        entity_id=document_id,
        details={"fields": sorted(changes)},
    )
    conn.commit()
    return row


@router.delete("/documents/{document_id}", operation_id="deleteDocument", status_code=204)
def delete_document(document_id: int, user: User, conn: Conn) -> Response:
    doc = _require_doc(conn, user.site_id, document_id, reference=None)
    if doc["category"] == "reference" and user.role != "admin":
        raise ApiError(403, "error.reference.forbidden")
    conn.execute("UPDATE cow_document SET deleted_at = now() WHERE id = %s", (document_id,))
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="document.delete",
        entity_type="document",
        entity_id=document_id,
    )
    conn.commit()
    return Response(status_code=204)


@router.get(
    "/documents/{document_id}/content",
    operation_id="downloadDocument",
    response_class=FileResponse,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
def download_document(document_id: int, request: Request, user: User, conn: Conn) -> FileResponse:
    doc = _require_doc(conn, user.site_id, document_id, reference=None)
    path = resolve(request.app.state.settings.document_store, doc["storage_path"])
    if path is None:
        raise ApiError(404, "error.document.file_missing", {"document_id": document_id})
    return FileResponse(
        path,
        media_type=doc["mime_type"],
        filename=doc["filename"],
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.get(
    "/reference-documents",
    operation_id="listReferenceDocuments",
    response_model=list[ReferenceDocument],
)
def list_reference_documents(user: User, conn: Conn) -> list[dict[str, Any]]:
    return conn.execute(
        f"SELECT {REFERENCE_COLUMNS} FROM cow_document WHERE site_id = %s"
        " AND category = 'reference' AND deleted_at IS NULL ORDER BY filename, id",
        (user.site_id,),
    ).fetchall()


@router.post(
    "/reference-documents",
    operation_id="uploadReferenceDocument",
    status_code=201,
    response_model=ReferenceDocument,
)
def upload_reference_document(
    request: Request,
    user: User,
    conn: Conn,
    file: Annotated[UploadFile, File()],
    language: Annotated[Language | None, Form()] = None,
) -> dict[str, Any]:
    """The library is shared by the whole farm and read by the agents: admin only."""
    if user.role != "admin":
        raise ApiError(403, "error.reference.forbidden")
    data = _read_limited(file)
    if not data:
        raise ApiError(422, "error.document.empty")
    mime = sniff_mime(data)
    if mime is None:
        raise ApiError(415, "error.document.type_not_allowed")

    sha, rel = store(request.app.state.settings.document_store, data)
    row = conn.execute(
        "INSERT INTO cow_document (site_id, cow_id, uploader_id, filename, mime_type, size_bytes,"
        " sha256, storage_path, category, language)"
        " VALUES (%s, NULL, %s, %s, %s, %s, %s, %s, 'reference', %s)"
        f" RETURNING {REFERENCE_COLUMNS}",
        (
            user.site_id,
            user.id,
            safe_filename(file.filename),
            mime,
            len(data),
            sha,
            rel,
            language.value if language else None,
        ),
    ).fetchone()
    audit(
        conn,
        site_id=user.site_id,
        user_id=user.id,
        action="reference_document.upload",
        entity_type="document",
        entity_id=row["id"],
        details={"sha256": sha, "size_bytes": len(data)},
    )
    conn.commit()
    return row
