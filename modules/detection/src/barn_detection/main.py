"""barn-detection: features, baselines, rules and alerts.

barn-detection run                      live: evaluate every RUN_INTERVAL_S seconds
barn-detection once [--at ISO]          one evaluation at a moment (default now)
barn-detection replay --from A --to B   evaluate the past, step by step (demo, evaluation)
barn-detection features --from A --to B rebuild cow_feature_1min for a range
barn-detection predict [--at ISO]       LightGBM labels per cow (healthy/heat/illness/lameness),
                                        no alert is opened; --all also lists healthy cows
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import signal
import sys
import threading
from datetime import UTC, datetime, timedelta

from barn_detection import __version__
from barn_detection.config import Settings, load_rules
from barn_detection.engine import Engine
from barn_detection.ml import load_scorer
from barn_detection.repository import PgRepository

log = logging.getLogger("barn_detection")


def parse_time(text: str) -> datetime:
    ts = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def make_publisher(settings: Settings):
    """Publish system.health.v1 on MQTT when a broker is configured; otherwise log only."""
    if not settings.mqtt_host:
        return None
    import paho.mqtt.client as mqtt
    from paho.mqtt.enums import CallbackAPIVersion

    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id="barn-detection")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
    client.reconnect_delay_set(1, 30)
    client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=30)
    client.loop_start()

    def publish(payload: dict) -> None:
        topic = f"barn/{settings.site_id}/health/detection/v1"
        client.publish(topic, json.dumps(payload, separators=(",", ":")), qos=1, retain=True)

    return publish


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="barn-detection", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )  # fmt: skip
    parser.add_argument("--version", action="store_true", help="print version and exit")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("run", help="live loop")
    once = sub.add_parser("once", help="one evaluation")
    once.add_argument("--at", type=parse_time)
    replay = sub.add_parser("replay", help="evaluate a past range")
    replay.add_argument("--from", dest="start", type=parse_time, required=True)
    replay.add_argument("--to", dest="end", type=parse_time, required=True)
    replay.add_argument("--step-h", type=float, default=3.0, help="hours between evaluations")
    predict = sub.add_parser("predict", help="predict labels with the model (shadow, no alerts)")
    predict.add_argument("--at", type=parse_time)
    predict.add_argument("--all", action="store_true", help="include cows predicted healthy")
    feats = sub.add_parser("features", help="rebuild features")
    feats.add_argument("--from", dest="start", type=parse_time, required=True)
    feats.add_argument("--to", dest="end", type=parse_time, required=True)
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0
    if args.cmd is None:
        parser.print_help()
        return 0
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s %(message)s"
    )
    settings = Settings.from_env()
    if not settings.database_url:
        parser.error("DATABASE_URL is not set")
    rules = load_rules(settings.rules_file)
    repo = PgRepository(settings.database_url, settings.site_id, rules)

    if args.cmd == "features":
        n = 0
        t = args.start
        while t < args.end:
            nxt = min(args.end, t + timedelta(days=1))
            n += repo.build_features(t, nxt, repo.site_source())
            repo.commit()
            t = nxt
        print(json.dumps({"rows": n}))
        return 0

    publisher = make_publisher(settings) if args.cmd == "run" else None
    scorer = (
        load_scorer(settings.ml_model_dir, settings.ml_shadow_log)
        if settings.ml_mode == "shadow"
        else None
    )
    engine = Engine(settings, rules, repo, scorer=scorer)
    if args.cmd == "predict":
        if scorer is None:
            parser.error("no model: set ML_MODE=shadow and train one (ml/train.py)")
        preds = engine.predict_labels(args.at or datetime.now(UTC))
        shown = [p for p in preds if args.all or p.label != "healthy"]
        shown.sort(key=lambda p: (-p.probability, p.cow_id))
        print(json.dumps({"model": scorer.model.version, "scored": len(preds),
                          "predictions": [p.to_dict() for p in shown]}, indent=2))  # fmt: skip
        return 0
    if args.cmd == "once":
        rep = engine.run(args.at or datetime.now(UTC))
        print(json.dumps(rep.__dict__, default=str, indent=2))
        return 0
    if args.cmd == "replay":
        t = args.start
        total = {"opened": 0, "resolved": 0, "system_opened": 0}
        while t <= args.end:
            rep = engine.run(t)
            for k in total:
                total[k] += getattr(rep, k)
            t += timedelta(hours=args.step_h)
        print(json.dumps(total))
        return 0

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    log.info(
        "barn-detection %s starting for %s (rules %s)",
        __version__,
        settings.site_id,
        engine.version,
    )
    while not stop.is_set():
        try:
            engine.run(datetime.now(UTC))
        except Exception:
            log.exception("run failed; retrying")
            with contextlib.suppress(Exception):
                repo.close()
            try:
                repo = PgRepository(settings.database_url, settings.site_id, rules)
                engine.repo = repo
            except Exception:
                log.exception("database still unavailable")
        if publisher is not None:
            publisher(engine.health())
        stop.wait(settings.interval_s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
