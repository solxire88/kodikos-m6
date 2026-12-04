"""Entry point: starts, logs its version and exits cleanly (skeleton)."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from barn_edge_devices import __version__

log = logging.getLogger("barn_edge_devices")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="barn-edge-devices")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    log.info("barn-edge-devices %s starting (skeleton, nothing to do yet)", __version__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
