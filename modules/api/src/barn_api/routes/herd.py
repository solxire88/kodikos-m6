"""herd: overview counts and the ranked attention list (home screen)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from barn_api.alerts import message, ranking, split_evidence
from barn_api.auth import Conn, User
from barn_api.system import system_status
from barn_contracts.http_models import HerdOverview

router = APIRouter(tags=["herd"])


@router.get("/herd/overview", operation_id="getHerdOverview", response_model=HerdOverview)
def herd_overview(request: Request, user: User, conn: Conn) -> dict[str, Any]:
    by_status = {
        r["status"]: r["n"]
        for r in conn.execute(
            "SELECT status, count(*) AS n FROM cow WHERE site_id = %s GROUP BY status",
            (user.site_id,),
        ).fetchall()
    }
    open_alerts = {
        r["severity"]: r["n"]
        for r in conn.execute(
            "SELECT severity, count(*) AS n FROM alert"
            " WHERE site_id = %s AND status = 'open' AND type <> 'system' GROUP BY severity",
            (user.site_id,),
        ).fetchall()
    }
    status = system_status(
        conn, user.site_id, datetime.now(UTC), request.app.state.settings.document_store
    )
    return {
        "site_id": user.site_id,
        "cows_total": sum(n for s, n in by_status.items() if s not in ("sold", "deceased")),
        "cows_by_status": by_status,
        # Cow alerts only: system alerts show on the status page, not in the herd counts.
        "open_alerts": {s: open_alerts.get(s, 0) for s in ("watch", "warn", "urgent")},
        "data_health": status["overall"],
        "simulated": status["simulated"],
        "active_gaps": status["active_gaps"],
    }


@router.get("/herd/attention", operation_id="getAttentionList")
def attention_list(
    user: User, conn: Conn, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> dict[str, Any]:
    """Open cow alerts, most severe first, then by detection's score. One row per alert."""
    rows = conn.execute(
        f"""
        SELECT a.id, a.cow_id, c.name AS cow_name, a.type, a.severity, a.score, a.title_key,
               a.title_params, a.evidence, a.opened_at, a.source
        FROM alert a JOIN cow c ON c.site_id = a.site_id AND c.cow_id = a.cow_id
        WHERE a.site_id = %s AND a.status = 'open' AND a.cow_id IS NOT NULL
        ORDER BY {ranking("a")}
        LIMIT %s
        """,
        (user.site_id, limit),
    ).fetchall()
    items = [
        {
            "rank": rank,
            "cow_id": r["cow_id"],
            "cow_name": r["cow_name"],
            "alert_id": r["id"],
            "alert_type": r["type"],
            "severity": r["severity"],
            "score": r["score"],
            "title": message(r["title_key"], r["title_params"]),
            "reasons": split_evidence(r["evidence"], r["id"])["reasons"],
            "opened_at": r["opened_at"],
            "source": r["source"],
        }
        for rank, r in enumerate(rows, start=1)
    ]
    return {"items": items}
