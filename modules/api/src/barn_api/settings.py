"""Settings read from the environment (see .env.example)."""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("barn_api")

_PLACEHOLDER_SECRETS = {"", "change-me"}


@dataclass(frozen=True)
class Settings:
    site_id: str
    database_url: str
    document_store: Path
    session_secret: str
    session_ttl_hours: int = 12
    cookie_secure: bool = False

    @classmethod
    def from_env(cls) -> Settings:
        secret = os.environ.get("SESSION_SECRET", "")
        if secret in _PLACEHOLDER_SECRETS:
            # Sessions still work, but they end when the process restarts.
            log.warning("SESSION_SECRET is not set; using a random secret for this process")
            secret = secrets.token_urlsafe(32)
        return cls(
            site_id=os.environ.get("SITE_ID", "site-dev"),
            database_url=os.environ.get("DATABASE_URL", ""),
            document_store=Path(os.environ.get("DOCUMENT_STORE", "./storage/documents")),
            session_secret=secret,
            session_ttl_hours=int(os.environ.get("SESSION_TTL_HOURS", "12")),
            cookie_secure=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
        )
