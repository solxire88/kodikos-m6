"""barn-simulator command line. Environment variables give defaults (see .env.example)."""

from __future__ import annotations

import argparse
import dataclasses
import logging
import os
import sys
from datetime import UTC, datetime, timedelta

from barnsim import __version__
from barnsim import messages as m
from barnsim.engine import Simulator
from barnsim.herd import build_herd
from barnsim.records import export_records
from barnsim.runner import MODES, run
from barnsim.scenario import Scenario, builtin_scenarios, load_scenario
from barnsim.sinks import JsonlSink, MqttSink, Sink
from barnsim.timeutil import floor_minute, parse_duration, parse_ts

log = logging.getLogger("barnsim")
LIVE_WARMUP = timedelta(hours=2)


def _scenario(args: argparse.Namespace) -> Scenario:
    sc = load_scenario(args.scenario)
    changes: dict = {}
    if args.seed is not None:
        changes["seed"] = args.seed
    if os.environ.get("SITE_ID"):
        changes["site_id"] = os.environ["SITE_ID"]
    return dataclasses.replace(sc, **changes) if changes else sc


def _sink(args: argparse.Namespace, sim: Simulator) -> Sink:
    if args.dry_run:
        return JsonlSink(args.dry_run)
    will = m.health(datetime.now(UTC), sim.site, "down", [{"name": "mqtt", "status": "down"}])
    return MqttSink(
        host=os.environ.get("MQTT_HOST", "localhost"),
        port=int(os.environ.get("MQTT_PORT", "1883")),
        username=os.environ.get("MQTT_USERNAME"),
        password=os.environ.get("MQTT_PASSWORD"),
        will_topic=sim.topics.health("simulator"),
        will_payload=will,
    )


def _validator():
    from barn_contracts import errors

    def validate(payload: dict) -> list[str]:
        return errors(payload["schema"], payload)

    return validate


def cmd_run(args: argparse.Namespace) -> int:
    sc = _scenario(args)
    anchor = floor_minute(parse_ts(args.anchor) if args.anchor else datetime.now(UTC))
    if args.mode == "live":
        sim = Simulator(sc, anchor, start=anchor, warmup=LIVE_WARMUP)
    else:
        sim = Simulator(sc, anchor)
    duration = parse_duration(args.duration) if args.duration else None
    log.info(
        "barn-simulator %s: scenario=%s seed=%d mode=%s anchor=%s%s",
        __version__,
        sc.scenario_id,
        sc.seed,
        args.mode,
        m.iso(anchor),
        f" dry-run={args.dry_run}" if args.dry_run else "",
    )
    counts = run(
        sim,
        _sink(args, sim),
        args.mode,
        duration=duration,
        wait=not args.no_wait,
        validate=_validator() if args.validate else None,
    )
    log.info("done: %d messages %s", sum(counts.values()), dict(sorted(counts.items())))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    sc = _scenario(args)
    for path in export_records(build_herd(sc.herd_size, sc.herd_seed), args.out, seed=sc.seed):
        print(path)
    return 0


def cmd_scenarios(_: argparse.Namespace) -> int:
    for name in builtin_scenarios():
        sc = load_scenario(name)
        print(f"{name}: {len(sc.events)} scripted events, {sc.backfill_days:g}-day backfill")
    return 0


def build_parser() -> argparse.ArgumentParser:
    env = os.environ.get
    parser = argparse.ArgumentParser(prog="barn-simulator", description=__doc__)
    parser.add_argument("--version", action="store_true", help="print version and exit")
    sub = parser.add_subparsers(dest="command")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--scenario",
        default=env("SIM_SCENARIO", "demo"),
        help="built-in name or YAML path (default: demo)",
    )
    seed = env("SIM_SEED")
    common.add_argument(
        "--seed", type=int, default=int(seed) if seed else None, help="override the scenario seed"
    )

    p_run = sub.add_parser("run", parents=[common], help="publish simulated data")
    p_run.add_argument("--mode", choices=MODES, default=env("SIM_MODE", "demo"))
    p_run.add_argument("--anchor", help="ISO time where live starts (default: now)")
    p_run.add_argument("--duration", help="stop live after e.g. 30m (default: run forever)")
    p_run.add_argument(
        "--dry-run",
        metavar="FILE",
        default=env("SIM_DRY_RUN_FILE") or None,
        help="write JSON lines to FILE instead of MQTT",
    )
    p_run.add_argument("--no-wait", action="store_true", help="do not pace live to the clock")
    p_run.add_argument(
        "--validate", action="store_true", help="validate every message against contracts/"
    )
    p_run.set_defaults(func=cmd_run)

    p_exp = sub.add_parser(
        "export-records", parents=[common], help="write herd CSVs for POST /imports/records"
    )
    p_exp.add_argument("--out", default="records", help="output directory")
    p_exp.set_defaults(func=cmd_export)

    p_sc = sub.add_parser("scenarios", help="list built-in scenarios")
    p_sc.set_defaults(func=cmd_scenarios)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    if args.command is None:  # container default: `run` with environment settings
        args = parser.parse_args(["run", *argv])
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:
        log.error("%s", exc)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
