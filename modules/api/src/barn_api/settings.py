"""Settings read from the environment (see .env.example)."""

from __future__ import annotations

import logging
import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("barn_api")

_PLACEHOLDER_SECRETS = {"", "change-me"}


def parse_agent_tokens(raw: str) -> dict[str, str]:
    """`name=token` pairs separated by commas. Empty tokens are ignored (tools stay off)."""
    tokens: dict[str, str] = {}
    for pair in raw.split(","):
        name, _, token = pair.strip().partition("=")
        if name.strip() and token.strip():
            tokens[token.strip()] = name.strip()
    return tokens


@dataclass(frozen=True)
class Settings:
    site_id: str
    database_url: str
    document_store: Path
    session_secret: str
    session_ttl_hours: int = 12
    cookie_secure: bool = False
    # token -> agent name, from AGENT_TOKENS="herd_insights=<token>,records=<token>"
    agent_tokens: Mapping[str, str] = field(default_factory=dict)
    # Orchestrator tool API (the /orchestrator/* routes proxy to it). The token must be one the
    # orchestrator maps to the `model_ops` agent (its AGENT_TOKEN_MODEL_OPS).
    orchestrator_url: str = ""
    orchestrator_token: str = ""
    # Where vision stored clips: a folder, or an S3 bucket when clip_s3_endpoint is set.
    clip_store: Path = Path("./storage/clips")
    clip_s3_endpoint: str = ""
    clip_s3_bucket: str = "barn-clips"
    clip_s3_access_key: str = ""
    clip_s3_secret_key: str = ""
    # The broker the live detections stream subscribes to; empty host switches the stream off.
    mqtt_host: str = ""
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""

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
            agent_tokens=parse_agent_tokens(os.environ.get("AGENT_TOKENS", "")),
            orchestrator_url=os.environ.get("ORCHESTRATOR_URL", "").rstrip("/"),
            orchestrator_token=os.environ.get("ORCHESTRATOR_TOKEN", ""),
            clip_store=Path(os.environ.get("CLIP_STORE", "./storage/clips")),
            clip_s3_endpoint=os.environ.get("CLIP_S3_ENDPOINT", ""),
            clip_s3_bucket=os.environ.get("CLIP_S3_BUCKET", "barn-clips"),
            clip_s3_access_key=os.environ.get("CLIP_S3_ACCESS_KEY", ""),
            clip_s3_secret_key=os.environ.get("CLIP_S3_SECRET_KEY", ""),
            mqtt_host=os.environ.get("MQTT_HOST", ""),
            mqtt_port=int(os.environ.get("MQTT_PORT", "1883")),
            mqtt_username=os.environ.get("MQTT_USERNAME", ""),
            mqtt_password=os.environ.get("MQTT_PASSWORD", ""),
        )
