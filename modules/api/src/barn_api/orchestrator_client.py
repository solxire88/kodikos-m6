"""Calls to the orchestrator's tool API (`GET|POST /tools/<tool>`), for the /orchestrator/* routes.

The API holds one token that the orchestrator maps to its `model_ops` agent. The routes only
read (list models, model health); changes still go through proposals and a person's approval.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from barn_api.errors import ApiError
from barn_api.settings import Settings

TIMEOUT_S = 5.0


def call_tool(settings: Settings, tool: str, params: dict[str, Any] | None = None) -> Any:
    """GET /tools/<tool>?<params>. Query values are JSON, which the orchestrator parses."""
    if not settings.orchestrator_url or not settings.orchestrator_token:
        raise ApiError(503, "orchestrator.not_configured")
    query = urllib.parse.urlencode({k: json.dumps(v) for k, v in (params or {}).items()})
    url = f"{settings.orchestrator_url}/tools/{tool}" + (f"?{query}" if query else "")
    req = urllib.request.Request(url, headers={"X-Agent-Token": settings.orchestrator_token})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as err:
        try:
            body = json.loads(err.read())
        except ValueError:
            body = {}
        key = str(body.get("key") or "orchestrator.error")
        if err.code == 404:
            raise ApiError(404, key) from err
        raise ApiError(502, "orchestrator.refused", {"upstream": key}) from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise ApiError(502, "orchestrator.unreachable") from err
