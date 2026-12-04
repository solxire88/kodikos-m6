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
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    log.info("barn-api %s serving on %s:%s", __version__, args.host, args.port)
    import uvicorn

    uvicorn.run("barn_api.app:app", host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
