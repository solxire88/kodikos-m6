"""Entry point: serves the API (only /api/v1/health in the skeleton)."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from barn_api import __version__

log = logging.getLogger("barn_api")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-api")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    parser.add_argument("--host", default=os.environ.get("API_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("API_PORT", "8000")))
    parser.add_argument(
        "--create-user",
        metavar="USERNAME",
        help="create a login for SITE_ID and exit (password from BARN_NEW_USER_PASSWORD)",
    )
    parser.add_argument("--role", choices=["staff", "admin"], default="staff")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if args.create_user:
        return create_user(args.create_user, args.role)
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    log.info("barn-api %s serving on %s:%s", __version__, args.host, args.port)
    import uvicorn

    uvicorn.run("barn_api.app:app", host=args.host, port=args.port, log_level="info")
    return 0


def create_user(username: str, role: str) -> int:
    """Bootstrap a login. The password comes from the environment, never the command line."""
    import psycopg

    from barn_api.security import hash_password

    password = os.environ.get("BARN_NEW_USER_PASSWORD", "")
    database_url = os.environ.get("DATABASE_URL", "")
    if len(password) < 10:
        print("BARN_NEW_USER_PASSWORD must be set to at least 10 characters", file=sys.stderr)
        return 2
    if not database_url:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    site_id = os.environ.get("SITE_ID", "site-dev")
    with psycopg.connect(database_url) as conn:
        try:
            conn.execute(
                "INSERT INTO app_user (site_id, username, password_hash, role)"
                " VALUES (%s, %s, %s, %s)",
                (site_id, username, hash_password(password), role),
            )
        except psycopg.errors.UniqueViolation:
            print(f"user {username!r} already exists", file=sys.stderr)
            return 1
    print(f"created {role} {username!r} for site {site_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
