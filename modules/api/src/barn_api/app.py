"""FastAPI application (skeleton): only the health route exists yet.

Routes must follow contracts/http/openapi.yaml. Base path: /api/v1.
"""

from __future__ import annotations

from fastapi import FastAPI

from barn_api import __version__

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    app = FastAPI(title="Barn Management API", version=__version__, docs_url=f"{API_PREFIX}/docs")

    @app.get(f"{API_PREFIX}/health", operation_id="health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    return app


app = create_app()
