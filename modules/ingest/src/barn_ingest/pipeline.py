"""The ingest pipeline: validated MQTT messages in, idempotent rows and data gaps out.

Transport-free: the MQTT runner, the JSONL replay and the tests all drive it through
handle() / flush() / tick(). Rows are buffered and written per table on flush(); if the
database fails, the batch is kept and retried, and the caller does not acknowledge the
messages, so the broker redelivers them.
"""

from __future__ import annotations

import json
import logging
from collections import Counter, deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from barn_ingest import __version__
from barn_ingest.binding import Binder, HeldFrame
from barn_ingest.config import Settings
from barn_ingest.identity import Identity
from barn_ingest.monitor import Monitor
from barn_ingest.plausibility import plausible
from barn_ingest.repository import TABLES, Repository
from barn_ingest.validation import Accepted, parse

log = logging.getLogger("barn_ingest")

Publish = Callable[[str, dict[str, Any]], None]


def parse_ts(text: str) -> datetime:
    return datetime.fromisoformat(text)


class Ingestor:
    def __init__(self, settings: Settings, repo: Repository, publish: Publish | None = None):
        self.s = settings
        self.repo = repo
        self.publish = publish
        self.binder = Binder(settings.bind_window_s, settings.hold_s, settings.binding_half_life_s)
        self.monitor = Monitor(repo, settings.site_id, settings.heartbeat_misses,
                               settings.clock_skew_warn_ms)  # fmt: skip
        self.identity = Identity(repo.load_directory(settings.site_id))
        self.monitor.load()
        self._last_gap_sync: datetime | None = None
        self._buffers: dict[str, list[dict[str, Any]]] = {t: [] for t in TABLES}
        self._truth_seen: deque[str] = deque(maxlen=50_000)
        self._truth_set: set[str] = set()
        self.accepted: Counter[str] = Counter()
        self.rejected: Counter[str] = Counter()
        self.written: Counter[str] = Counter()
        self.duplicates: Counter[str] = Counter()
        self.unknown_tags: Counter[str] = Counter()
        self.latest_ts: datetime | None = None  # newest event time seen
        self.lag_s: float | None = None  # wall clock minus event time of the last message
        self.db_ok = True
        self.mqtt_ok: bool | None = None
        self._last_directory: datetime | None = None
        self._last_health: datetime | None = None

    # ------------------------------------------------------------------ input
    def handle(self, topic: str, raw: bytes, received: datetime | None = None) -> bool:
        """Validate and route one message. `received` is the wall clock in live mode."""
        result = parse(topic, raw, self.s.site_id)
        if not isinstance(result, Accepted):
            self.rejected[result.reason] += 1
            log.warning("rejected %s on %s: %s", result.reason, topic, result.detail)
            return False
        p = result.payload
        ts = parse_ts(p["ts"])
        self.accepted[result.schema] += 1
        if self.latest_ts is None or ts > self.latest_ts:
            self.latest_ts = ts
        own = p.get("component") == "ingest"
        if received is not None and not own:
            self.lag_s = (received - ts).total_seconds()
            ahead_ms = int((ts - received).total_seconds() * 1000)
            device = p.get("device_id") or p.get("reader_id") or p.get("cam_id")
            if device and ahead_ms > self.s.clock_skew_warn_ms:
                self.monitor.check_skew(device, ahead_ms)  # future-dated: device clock ahead
        getattr(self, "_on_" + result.schema.split(".v")[0].replace(".", "_"))(p, ts, received)
        return True

    def _on_reader_event(self, p: dict, ts: datetime, received: datetime | None) -> None:
        cow = self.identity.tag_cow(p["tag_id"], ts)
        if cow is None:
            self.unknown_tags[p["tag_id"]] += 1
        self._buffers["reader_event"].append({
            "site_id": p["site_id"], "ts": ts, "source": p["source"],
            "reader_id": p["reader_id"], "antenna": p["antenna"], "tag_id": p["tag_id"],
            "tag_type": p["tag_type"], "rssi": p["rssi"], "read_count": p.get("read_count") or 1,
            "seq": p.get("seq"), "cow_id": cow,
        })  # fmt: skip
        zone = self.identity.reader_zones.get(p["reader_id"])
        if cow is not None and zone is not None:
            self.binder.add_read(ts, zone, cow, received)

    def _on_cow_observation(self, p: dict, ts: datetime, received: datetime | None) -> None:
        model, shadow = p["model"], bool(p.get("shadow", False))
        rows = [
            {
                "site_id": p["site_id"], "ts": ts, "source": p["source"], "cam_id": p["cam_id"],
                "frame_seq": p["frame_seq"], "track_id": t["track_id"],
                "model_name": model["name"], "model_version": model["version"], "shadow": shadow,
                "bbox": [float(v) for v in t["bbox"]], "det_p": t.get("det_p"),
                "zone": t.get("zone"), "posture": t["posture"]["label"],
                "posture_p": t["posture"]["p"], "behaviour": t["behaviour"]["label"],
                "behaviour_p": t["behaviour"]["p"], "cow_id": t.get("cow_id"),
                "id_method": t.get("id_method"), "id_confidence": t.get("id_confidence", 0.0),
            }
            for t in p["tracks"]
        ]  # fmt: skip
        self.binder.add_frame(HeldFrame(ts, p["cam_id"], rows, received))

    def _on_sensor_reading(self, p: dict, ts: datetime, received: datetime | None) -> None:
        cow = self.identity.device_cow(p["device_id"], ts)
        for r in p["readings"]:
            self._buffers["sensor_reading"].append({
                "site_id": p["site_id"], "ts": ts, "source": p["source"],
                "device_id": p["device_id"], "cow_id": cow, "metric": r["metric"],
                "value": r["value"], "unit": r["unit"], "window_s": r.get("window_s"),
                "quality": r.get("quality", "ok"),
                "plausible": plausible(r["metric"], r["value"], r.get("window_s")),
            })  # fmt: skip

    def _on_device_status(self, p: dict, ts: datetime, received: datetime | None) -> None:
        details = {k: p[k] for k in ("reason_key", "reason_params", "heartbeat_interval_s",
                                     "uptime_s", "fw_version") if k in p}  # fmt: skip
        self._buffers["device_status"].append({
            "site_id": p["site_id"], "ts": ts, "source": p["source"],
            "device_id": p["device_id"], "device_kind": p["device_kind"], "status": p["status"],
            "last_will": bool(p.get("last_will", False)), "battery_pct": p.get("battery_pct"),
            "clock_skew_ms": p.get("clock_skew_ms"), "details": details,
        })  # fmt: skip
        self.monitor.on_status(p, ts, received)

    def _on_system_health(self, p: dict, ts: datetime, received: datetime | None) -> None:
        self._buffers["system_health"].append({
            "site_id": p["site_id"], "ts": ts, "source": p.get("source", "real"),
            "component": p["component"], "status": p["status"], "version": p.get("version"),
            "checks": p.get("checks", []),
        })  # fmt: skip
        if p["component"] != "ingest":  # our own gaps would never close while we are down
            self.monitor.on_health(p, ts)

    def _on_sim_truth(self, p: dict, ts: datetime, received: datetime | None) -> None:
        # sim_truth has no unique key in the DB contract and ingest may not read it, so
        # redelivery is filtered here (bounded memory; a restart can let a repeat through).
        key = json.dumps(p, sort_keys=True)
        if key in self._truth_set:
            self.duplicates["sim_truth"] += 1
            return
        if len(self._truth_seen) == self._truth_seen.maxlen:
            self._truth_set.discard(self._truth_seen[0])
        self._truth_seen.append(key)
        self._truth_set.add(key)
        self._buffers["sim_truth"].append({
            "site_id": p["site_id"], "ts": ts, "scenario_id": p["scenario_id"],
            "kind": p["kind"], "cow_id": p.get("cow_id"), "payload": p,
        })  # fmt: skip

    # ------------------------------------------------------------------ output
    def pending(self) -> int:
        return sum(len(b) for b in self._buffers.values())

    def flush(self, wall: datetime | None = None, force: bool = False) -> bool:
        """Write everything due. Returns False (and keeps the batch) if the database failed."""
        self._buffers["track_obs"].extend(self.binder.release(wall, force=force))
        written: Counter[str] = Counter()
        duplicates: Counter[str] = Counter()
        try:
            for table, rows in self._buffers.items():
                for i in range(0, len(rows), self.s.batch_size):
                    chunk = rows[i : i + self.s.batch_size]
                    added = self.repo.insert(table, chunk)
                    written[table] += added
                    duplicates[table] += len(chunk) - added
            self.repo.commit()
            self.written.update(written)
            self.duplicates.update(duplicates)
        except Exception as exc:
            if not self._recover() or self.repo.is_transient(exc):
                log.warning("database write failed (%s); keeping %d rows for retry",
                            exc, self.pending())  # fmt: skip
                self.db_ok = False
                return False
            log.warning("bad rows in batch (%s); writing row by row", exc)
            if not self._write_row_by_row():
                return False
        self.db_ok = True
        for rows in self._buffers.values():
            rows.clear()
        return True

    def _recover(self) -> bool:
        """Roll back the failed transaction (reconnecting if needed)."""
        try:
            self.repo.rollback()
            self.monitor.load()  # gap ids from the failed transaction are gone
            return True
        except Exception as exc:
            log.warning("database still unavailable: %s", exc)
            return False

    def _write_row_by_row(self) -> bool:
        """Isolate poison rows: each row in its own savepoint; bad ones are dead-lettered."""
        written: Counter[str] = Counter()
        duplicates: Counter[str] = Counter()
        rejected = 0
        try:
            for table, rows in self._buffers.items():
                for row in rows:
                    try:
                        with self.repo.savepoint():
                            added = self.repo.insert(table, [row])
                    except Exception as exc:
                        if self.repo.is_transient(exc):
                            raise
                        rejected += 1
                        log.error("row rejected by the database (%s): %s %s", exc, table,
                                  {k: row.get(k) for k in ("ts", "device_id", "reader_id",
                                                           "cam_id", "metric")})  # fmt: skip
                        continue
                    written[table] += added
                    duplicates[table] += 1 - added
            self.repo.commit()
            self.written.update(written)
            self.duplicates.update(duplicates)
            if rejected:
                self.rejected["db_rejected"] += rejected
        except Exception as exc:
            log.warning("database write failed (%s); keeping rows for retry", exc)
            self.db_ok = False
            self._recover()
            return False
        return True

    def finish(self) -> bool:
        """End of a replay or shutdown: decide every held read and frame, then write."""
        return self.flush(force=True)

    def tick(self, now: datetime, idle: bool = True) -> None:
        """Periodic work. `now` is the wall clock live, or the latest event time in replay.
        Silence is only judged when the backlog is drained (idle), so a queue replayed after
        a restart does not look like dead devices."""
        if idle:
            self.monitor.check_silence(now)
        if self._last_directory is None:
            self._last_directory = now  # loaded in __init__
        elif self._due(self._last_directory, now, self.s.directory_refresh_s):
            self._last_directory = now
            try:  # pick up tags and wearables assigned since (API writes cow_tag)
                self.identity = Identity(self.repo.load_directory(self.s.site_id))
            except Exception:
                log.exception("could not refresh tag and device assignments")
        # Another process can open gaps in the database (a replay, a second writer). Pick them
        # up, otherwise this one never sees them and never closes them.
        if self._last_gap_sync is None:
            self._last_gap_sync = now
        elif self._due(self._last_gap_sync, now, self.s.directory_refresh_s):
            self._last_gap_sync = now
            try:
                self.monitor.load()
            except Exception:
                log.exception("could not refresh open data gaps")
        if self.publish is not None and self._due(self._last_health, now,
                                                  self.s.health_interval_s):  # fmt: skip
            self._last_health = now
            self.publish(f"barn/{self.s.site_id}/health/ingest/v1", self.health(now))

    @staticmethod
    def _due(last: datetime | None, now: datetime, every_s: float) -> bool:
        return last is None or now - last >= timedelta(seconds=every_s)

    # ------------------------------------------------------------------ health
    def health(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(UTC)
        checks: list[dict[str, Any]] = [
            {"name": "db", "status": "ok" if self.db_ok else "down"},
            {"name": "lag", "status": "ok" if (self.lag_s or 0) < 60 else "degraded",
             "value": round(self.lag_s, 3) if self.lag_s is not None else None, "unit": "s"},
            {"name": "rejected", "status": "ok", "value": sum(self.rejected.values()),
             "unit": "count", "params": dict(self.rejected)},
            {"name": "clock_skew", "status": "degraded" if self.monitor.skewed else "ok",
             "value": len(self.monitor.skewed), "unit": "count"},
            {"name": "identity", "status": "ok",
             "value": self.binder.stats.bound, "unit": "count",
             "params": {"ambiguous": self.binder.stats.ambiguous,
                        "no_track": self.binder.stats.no_track,
                        "unknown_tags": len(self.unknown_tags)}},
        ]  # fmt: skip
        if self.mqtt_ok is not None:
            checks.insert(0, {"name": "mqtt", "status": "ok" if self.mqtt_ok else "down"})
        if self.monitor.skewed:
            checks[-2]["message_key"] = "health.ingest.clock_skew"
        if not self.db_ok:
            checks[1 if self.mqtt_ok is not None else 0]["message_key"] = "health.ingest.db_down"
        worst = "ok"
        for c in checks:
            if c["status"] == "down":
                worst = "down"
            elif c["status"] == "degraded" and worst == "ok":
                worst = "degraded"
        return {
            "schema": "system.health.v1",
            "ts": now.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "site_id": self.s.site_id,
            "source": "real",
            "component": "ingest",
            "version": __version__,
            "status": worst,
            "checks": checks,
        }

    def summary(self) -> dict[str, Any]:
        return {
            "accepted": dict(self.accepted),
            "rejected": dict(self.rejected),
            "written": dict(self.written),
            "duplicates": dict(self.duplicates),
            "unknown_tags": len(self.unknown_tags),
            "binding": vars(self.binder.stats),
            "gaps_opened": self.monitor.gaps_opened,
            "gaps_closed": self.monitor.gaps_closed,
            "clock_skew_devices": sorted(self.monitor.skewed),
        }
