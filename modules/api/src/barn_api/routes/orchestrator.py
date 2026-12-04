"""orchestrator: read-only view of the model registry for the web app (proxy to the tool API).

The orchestrator is the only thing that knows model state, health and drift. These routes ask it
(with the API's own `model_ops` token) and reshape the answer to the contract. No change is made
here: a model action is a proposal that a person approves (`/proposals`).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from barn_api.auth import User
from barn_api.errors import ApiError
from barn_api.orchestrator_client import call_tool
from barn_api.settings import Settings

router = APIRouter(tags=["orchestrator"])


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


@router.get("/orchestrator/models", operation_id="listModels")
def list_models(request: Request, user: User) -> list[dict[str, Any]]:
    body = call_tool(_settings(request), "list_models")
    out = []
    for m in body.get("models", []):
        item = {k: m[k] for k in ("model", "state", "capabilities", "bound_signals") if k in m}
        item.setdefault("bound_signals", [])
        out.append(item)
    return out


@router.get("/orchestrator/models/{name}/{version}/health", operation_id="getModelHealth")
def model_health(
    request: Request,
    user: User,
    name: str,
    version: str,
    window_h: Annotated[int, Query(ge=1, le=24 * 30)] = 24,
) -> dict[str, Any]:
    body = call_tool(
        _settings(request),
        "model_health",
        {"model": {"name": name, "version": version}, "window_h": window_h},
    )
    return {k: body[k] for k in ("model", "counters", "watchdog", "window") if k in body}


@router.get("/orchestrator/comparisons/{comparison_id}", operation_id="getComparison")
def get_comparison(comparison_id: str, user: User) -> dict[str, Any]:
    # The orchestrator computes a comparison when asked (compare_models) and keeps none.
    raise ApiError(404, "orchestrator.comparison_unknown")
