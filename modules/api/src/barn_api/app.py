"""FastAPI application.

Routes follow contracts/http/openapi.yaml. Base path: /api/v1. Every route except
/health and /auth/login needs a session.
"""

from __future__ import annotations

from fastapi import FastAPI

from barn_api import __version__
from barn_api.errors import install_error_handlers
from barn_api.routes import (
    agent_tools,
    alerts,
    auth,
    clips,
    config,
    cows,
    detections,
    documents,
    herd,
    imports,
    notes,
    orchestrator,
    proposals,
    series,
    system,
)
from barn_api.settings import Settings

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Barn Management API", version=__version__, docs_url=f"{API_PREFIX}/docs")
    app.state.settings = settings or Settings.from_env()
    install_error_handlers(app)

    @app.get(f"{API_PREFIX}/health", operation_id="health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    for module in (
        auth,
        config,
        cows,
        detections,
        imports,
        notes,
        documents,
        herd,
        series,
        alerts,
        clips,
        orchestrator,
        proposals,
        agent_tools,
        system,
    ):
        app.include_router(module.router, prefix=API_PREFIX)

    return app


app = create_app()
