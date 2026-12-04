"""One detection run: features, baselines, rules, alert lifecycle, system alerts.

`run(as_of)` is a pure function of the database as of that moment, so the same code serves
the live loop (as_of = now) and a historical replay (as_of stepping through the past).
An LLM, a note or a document is never consulted here; only structured data.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Any

from barn_detection import __version__
from barn_detection import records as rec
from barn_detection.config import Settings
from barn_detection.ml import MlScorer, Prediction
from barn_detection.repository import AlertRow, Repository
from barn_detection.rules import (
    RuleResult,
    evidence_items,
    holds_persistently,
    iso,
    reasons,
    relaxed_holds,
    severity,
)
from barn_detection.signals import Signals

log = logging.getLogger("barn_detection")

SEVERITY_RANK = {"watch": 1, "warn": 2, "urgent": 3}
CAUSE_TITLES = {
    "camera": "alert.system.camera_offline",
    "reader": "alert.system.reader_offline",
    "env_sensor": "alert.system.sensor_offline",
}
UPDATE_EVERY = timedelta(minutes=60)
RULE_LABEL = {
    "possible_heat": "heat",
    "possible_illness": "illness",
    "possible_lameness": "lameness",
}


@dataclass
class Candidate:
    cow_id: str
    rule: str
    result: RuleResult
    severity: str
    score: float
    evidence: dict[str, Any]


@dataclass
class RunReport:
    as_of: datetime
    opened: int = 0
    updated: int = 0
    resolved: int = 0
    system_opened: int = 0
    system_resolved: int = 0
    suppressed: int = 0
    gated: int = 0  # records said no
    cooldown: int = 0
    yielded: int = 0
    budget_dropped: int = 0
    candidates: int = 0
    cows: int = 0
    ml_scored: int = 0  # cows the model scored (shadow)
    ml_flagged: dict[str, int] = field(default_factory=dict)  # sick label -> cows
    ml_agree: int = 0  # flagged cows where a rule also has a candidate for the same label
    ml_error: bool = False
    timings_ms: dict[str, float] = field(default_factory=dict)


class Engine:
    def __init__(
        self, settings: Settings, rules: dict[str, Any], repo: Repository, publish=None,
        scorer: MlScorer | None = None,
    ) -> None:  # fmt: skip
        self.s = settings
        self.rules = rules
        self.repo = repo
        self.publish = publish
        self.scorer = scorer
        self.sig = Signals(rules, settings.coverage_min)
        self.version = str(rules["version"])
        self.lc = rules["lifecycle"]
        self.budget = settings.daily_budget or int(self.lc["daily_budget"])
        self._loaded = False
        self._last_full: datetime | None = None
        self.last: RunReport | None = None
        self.db_ok = True
        self.budget_dropped_today = 0
        self.last_predictions: list[Prediction] = []

    # ------------------------------------------------------------------ one run
    def run(self, as_of: datetime) -> RunReport:
        as_of = as_of.astimezone(UTC)
        rep = RunReport(as_of)
        t = time.perf_counter()

        def lap(name: str) -> None:
            nonlocal t
            now = time.perf_counter()
            rep.timings_ms[name] = round((now - t) * 1000, 1)
            t = now

        try:
            t1 = as_of.replace(second=0, microsecond=0)
            self._features(t1)
            lap("features")
            self._windows(t1)
            lap("windows")
            self._rules(as_of, t1, rep)
            lap("rules")
            self.repo.commit()
            self.db_ok = True
        except Exception:
            self.db_ok = False
            self.repo.rollback()
            self._loaded = False  # reload windows from the database next time
            raise
        self.last = rep
        return rep

    # ------------------------------------------------------------------ features and windows
    def _history_start(self, t1: datetime) -> datetime:
        return t1 - timedelta(days=int(self.rules["baseline"]["days"]) + 2)

    def _features(self, t1: datetime) -> None:
        t_hist = self._history_start(t1)
        source = self.repo.site_source()
        have = self.repo.feature_range(t_hist, t1)
        rebuild = timedelta(hours=float(self.lc["rebuild_h"]))
        full = self._last_full is None or t1 - self._last_full >= timedelta(minutes=15)
        spans: list[tuple[datetime, datetime]] = []
        if have is None:
            spans.append((t_hist, t1))
        else:
            lo, hi = have
            if lo > t_hist + timedelta(days=1):
                spans.append((t_hist, lo))
            back = rebuild if full else timedelta(minutes=30)
            spans.append((max(t_hist, min(hi, t1) - back), t1))
        for a, b in spans:
            for c0, c1 in _day_chunks(a, b):
                self.repo.build_features(c0, c1, source)
        if full:
            self._last_full = t1
        self._build_from = min(a for a, _ in spans)

    def _windows(self, t1: datetime) -> None:
        t_hist = self._history_start(t1)
        if not self._loaded:
            start = self.sig.floor(t_hist)
        else:
            start = self.sig.floor(self._build_from) - self.sig.window
        self.sig.load(self.repo.window_rows(start, t1))
        self.sig.forget_before(self.sig.floor(t_hist) - timedelta(days=1))
        self._loaded = True

    # ------------------------------------------------------------------ rules and lifecycle
    def _rules(self, as_of: datetime, t1: datetime, rep: RunReport) -> None:
        sig, repo = self.sig, self.repo
        cows = {c.cow_id: c for c in repo.cows()}
        rep.cows = len(cows)
        active = repo.alerts_active()
        recent = repo.alerts_since(self._history_start(t1))
        self._flag_days(recent, as_of)
        blackout = self._blackout(t1)
        events = repo.repro_events()
        muted = repo.suppressions(as_of)
        mounting = self._mounting(as_of)
        today_local = as_of.astimezone(sig.tz).date()

        by_key = {a.dedup_key: a for a in active}
        candidates: dict[tuple[str, str], Candidate] = {}
        for cow_id, cow in cows.items():
            for name, rule in self.rules["rules"].items():
                if _is_muted(muted, cow_id, name):
                    rep.suppressed += 1
                    continue
                gate = None
                if name == "possible_heat":
                    gate = rec.heat_gate(
                        events.get(cow_id, []), cow.status, today_local, rule["records"]
                    )
                elif name == "calving_watch":
                    gate = rec.calving_gate(events.get(cow_id, []), today_local, rule)
                mount = name == "possible_heat" and self._mounting_seen(rule, mounting, cow_id)
                result = holds_persistently(sig, name, rule, cow_id, as_of, mount)
                if result is None:
                    continue
                if gate is not None and not gate.allowed:
                    rep.gated += 1
                    continue
                sev = severity(rule, result)
                if gate is not None and gate.cap:
                    sev = min(sev, gate.cap, key=SEVERITY_RANK.__getitem__)
                ev = {
                    "items": evidence_items(rule, result),
                    "reasons": reasons(rule, result),
                    "record_context": gate.context if gate is not None else [],
                }
                candidates[(cow_id, name)] = Candidate(cow_id, name, result, sev, result.score, ev)
        rep.candidates = len(candidates)
        rule_hits = {(cow, RULE_LABEL[name]) for cow, name in candidates if name in RULE_LABEL}

        # a rule that yields to another does not fire next to it (fever beats lameness)
        for cow_id, name in list(candidates):
            for other in self.rules["rules"][name].get("yields_to", []):
                if (cow_id, other) in candidates or f"{other}:{cow_id}" in by_key:
                    del candidates[(cow_id, name)]
                    rep.yielded += 1
                    break

        # existing alerts: refresh, keep (hysteresis) or resolve
        for key, alert in by_key.items():
            if alert.type == "system" or alert.cow_id is None:
                continue
            rule = self.rules["rules"].get(alert.type)
            cand = candidates.pop((alert.cow_id, alert.type), None)
            if rule is None or alert.cow_id not in cows:
                continue
            if cand is not None:
                self._refresh(alert, cand, as_of, rep)
            elif not relaxed_holds(sig, alert.type, rule, alert.cow_id, as_of):
                repo.update_alert(
                    alert.id, {"status": "resolved", "closed_at": as_of, "updated_at": as_of}
                )
                rep.resolved += 1
                log.info("alert %s resolved: %s", alert.id, key)

        # new alerts: cool-down, then the daily budget, ranked by severity and score
        fresh = []
        for cand in candidates.values():
            if self._cooling_down(cand, recent, as_of):
                rep.cooldown += 1
            else:
                fresh.append(cand)
        fresh.sort(key=lambda c: (-SEVERITY_RANK[c.severity], -c.score, c.cow_id))
        day_start = datetime.combine(today_local, datetime.min.time(), sig.tz).astimezone(UTC)
        used = sum(1 for a in recent if a.type != "system" and a.opened_at >= day_start)
        for cand in fresh:
            exempt = self.lc.get("urgent_bypasses_budget") and cand.severity == "urgent"
            if used >= self.budget and not exempt:
                rep.budget_dropped += 1
                log.warning("daily alert budget (%d) reached; dropped %s for cow %s",
                            self.budget, cand.rule, cand.cow_id)  # fmt: skip
                continue
            self._open(cand, as_of)
            used += 1
            rep.opened += 1
        self.budget_dropped_today = rep.budget_dropped

        self._shadow_predict(as_of, list(cows), rule_hits, rep)
        self._system_alerts(as_of, t1, blackout, by_key, rep)

    # ------------------------------------------------------------------ ML (shadow)
    def _shadow_predict(
        self, as_of: datetime, cows: list[str], rule_hits: set[tuple[str, str]], rep: RunReport
    ) -> None:
        """Predict labels with the model, log them, count them. Never changes an alert, and a
        failure here never stops the rules."""
        if self.scorer is None:
            return
        try:
            preds = self.scorer.predict(self.sig, as_of, cows)
            rep.ml_scored = len(preds)
            for p in preds:
                if p.label != "healthy":
                    rep.ml_flagged[p.label] = rep.ml_flagged.get(p.label, 0) + 1
                    rep.ml_agree += (p.cow_id, p.label) in rule_hits
            self.scorer.log_shadow(preds)
            self.last_predictions = preds
        except Exception:
            rep.ml_error = True
            log.exception("ML scoring failed; rules are unaffected")

    def predict_labels(self, as_of: datetime) -> list[Prediction]:
        """Features and windows as of `as_of`, then the model's labels. Opens no alert."""
        if self.scorer is None:
            raise RuntimeError("no model loaded (ML_MODE=off or no model in ml/model)")
        as_of = as_of.astimezone(UTC)
        t1 = as_of.replace(second=0, microsecond=0)
        self._features(t1)
        self._windows(t1)
        self.repo.commit()
        return self.scorer.predict(self.sig, as_of, [c.cow_id for c in self.repo.cows()])

    def _open(self, cand: Candidate, as_of: datetime) -> None:
        rule = self.rules["rules"][cand.rule]
        alert_id = self.repo.insert_alert({
            "cow_id": cand.cow_id, "type": cand.rule, "severity": cand.severity,
            "score": cand.score, "title_key": rule["title_key"],
            "title_params": {"cow_id": cand.cow_id}, "evidence": cand.evidence,
            "rule_version": self.version, "dedup_key": f"{cand.rule}:{cand.cow_id}",
            "source": self.repo.site_source(), "opened_at": as_of,
        })  # fmt: skip
        log.info("alert %s opened: %s cow %s %s score %.1f", alert_id, cand.rule, cand.cow_id,
                 cand.severity, cand.score)  # fmt: skip

    def _refresh(self, alert: AlertRow, cand: Candidate, as_of: datetime, rep: RunReport) -> None:
        sev = max(alert.severity, cand.severity, key=SEVERITY_RANK.__getitem__)
        changed = sev != alert.severity or abs(cand.score - alert.score) >= 1.0
        stale = alert.updated_at is None or as_of - alert.updated_at >= UPDATE_EVERY
        if changed or stale:
            fields = {"severity": sev, "score": cand.score, "evidence": cand.evidence}
            self.repo.update_alert(alert.id, {**fields, "updated_at": as_of})
            rep.updated += 1

    def _cooling_down(self, cand: Candidate, recent: list[AlertRow], as_of: datetime) -> bool:
        hours = float(self.rules["rules"][cand.rule].get("cooldown_h", 0))
        factor = float(self.lc.get("false_alarm_cooldown_factor", 1))
        for a in recent:
            if a.cow_id == cand.cow_id and a.type == cand.rule and a.closed_at is not None:
                h = hours * (factor if a.status == "false_alarm" else 1)
                if as_of - a.closed_at < timedelta(hours=h):
                    return True
        return False

    def _flag_days(self, alerts: list[AlertRow], as_of: datetime) -> None:
        """Days with an alert are left out of that cow's baseline (brief 3.4)."""
        flagged: dict[str, set] = {}
        for a in alerts:
            if a.cow_id is None or a.type == "system":
                continue
            day = self.sig.local_day(a.opened_at)
            last = self.sig.local_day(a.closed_at or as_of)
            while day <= last:
                flagged.setdefault(a.cow_id, set()).add(day)
                day += timedelta(days=1)
        self.sig.set_flagged(flagged)

    # ------------------------------------------------------------------ infrastructure
    def _blackout(self, t1: datetime) -> bool:
        """Feed-fence reader suspected dead: most cows have zero feeding in a window where
        they normally eat. Infrastructure, not herd illness (brief 4.4): those windows are not
        used for any cow. Returns True when the latest complete window is affected."""
        sig = self.sig
        if "feeding_min" not in sig.specs:
            return False
        cfg = self.rules["herd"]
        frac, floor = float(cfg["blackout_zero_fraction"]), float(cfg.get("blackout_min_median", 5))
        sig.blackout.clear()
        last = sig.floor(t1) - sig.window
        hit_last = False
        for i in range(2 * sig.windows_per_day()):
            start = last - i * sig.window
            vals, usual = [], []
            for (cow, signal), series in sig.values.items():
                if (
                    signal != "feeding_min"
                    or start not in series
                    or series[start][1] < sig.coverage_min
                ):
                    continue
                vals.append(series[start][0])
                base = sig.baseline(cow, signal, start)
                if base is not None:
                    usual.append(base.median)
            if len(vals) < int(cfg["min_cows"]) or not usual or median(usual) < floor:
                continue
            if sum(1 for v in vals if v <= 0) / len(vals) >= frac:
                sig.blackout.add(("feeding_min", start))
                hit_last = hit_last or i == 0
        if sig.blackout:
            sig.invalidate()
        return hit_last

    def _mounting(self, as_of: datetime) -> dict[str, int]:
        cfg = self.rules["rules"].get("possible_heat", {}).get("mounting")
        if not cfg:
            return {}
        return self.repo.mounting_frames(
            as_of - timedelta(hours=float(cfg["hours"])), as_of, float(cfg["min_confidence"])
        )

    def _mounting_seen(self, rule: dict, counts: dict[str, int], cow_id: str) -> bool:
        cfg = rule.get("mounting")
        return bool(cfg) and counts.get(cow_id, 0) >= int(cfg["min_frames"])

    def _system_alerts(
        self, as_of: datetime, t1: datetime, silent: bool, by_key: dict[str, AlertRow],
        rep: RunReport,
    ) -> None:  # fmt: skip
        sys_cfg = self.rules["system"]
        near = self.repo.gaps(as_of - timedelta(minutes=1), as_of + timedelta(minutes=1))
        gaps = [g for g in near if g.from_ts <= as_of and (g.to_ts is None or g.to_ts > as_of)]
        kinds = self.repo.device_kinds(as_of - timedelta(days=7))
        wanted: dict[str, tuple[str, str, dict, list]] = {}
        wearables_out = 0
        for g in gaps:
            kind = kinds.get(g.scope, "component")
            if kind == "wearable":
                wearables_out += 1
                continue
            if kind != "component" and kind not in sys_cfg["device_kinds"]:
                continue
            title = CAUSE_TITLES.get(kind, "alert.system.component_down")
            sev = "watch" if kind == "env_sensor" else "warn"
            params = {"scope": g.scope, "since": iso(g.from_ts)}
            why = [{"key": g.reason_key, "params": g.reason_params}]
            wanted[f"system:{g.scope}"] = (title, sev, params, why)
        total_wear = sum(1 for k in kinds.values() if k == "wearable")
        if total_wear and wearables_out / total_wear >= float(sys_cfg["wearable_outage_fraction"]):
            params = {"scope": "wearables", "count": wearables_out}
            wanted["system:wearables"] = ("alert.system.wearables_offline", "warn", params, [])
        if silent and not any(k.startswith("system:reader") for k in wanted):
            readers = self.repo.feed_readers()
            scope = readers[0] if readers else "feed-fence"
            why = [{"key": "alert.reason.feed_zero_herd", "params": {}}]
            wanted.setdefault(
                f"system:{scope}", ("alert.system.reader_silent", "warn", {"scope": scope}, why)
            )
        source = self.repo.site_source()
        for key, (title, sev, params, why) in wanted.items():
            alert = by_key.get(key)
            if alert is None:
                self.repo.insert_alert({
                    "cow_id": None, "type": "system", "severity": sev, "score": 1.0,
                    "title_key": title, "title_params": params,
                    "evidence": {"items": [], "reasons": why, "record_context": []},
                    "rule_version": self.version, "dedup_key": key, "source": source,
                    "opened_at": as_of,
                })  # fmt: skip
                rep.system_opened += 1
                log.warning("system alert: %s %s", title, params)
        for key, alert in by_key.items():
            if alert.type == "system" and key not in wanted:
                self.repo.update_alert(
                    alert.id, {"status": "resolved", "closed_at": as_of, "updated_at": as_of}
                )
                rep.system_resolved += 1

    # ------------------------------------------------------------------ own health
    def health(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(UTC)
        rep = self.last
        checks: list[dict[str, Any]] = [{"name": "db", "status": "ok" if self.db_ok else "down"}]
        if rep is not None:
            for name, ms in rep.timings_ms.items():
                checks.append({"name": f"run_{name}", "status": "ok", "value": ms, "unit": "ms"})
            checks.append({"name": "budget", "unit": "count", "value": rep.budget_dropped,
                           "status": "degraded" if rep.budget_dropped else "ok"})  # fmt: skip
            checks.append({"name": "cows", "status": "ok", "value": rep.cows, "unit": "count"})
            if self.scorer is not None:
                checks.append({"name": "ml_scored", "status": "degraded" if rep.ml_error else "ok",
                               "value": rep.ml_scored, "unit": "count"})  # fmt: skip
                checks.append({"name": "ml_flagged", "status": "ok",
                               "value": sum(rep.ml_flagged.values()), "unit": "count"})  # fmt: skip
        status = (
            "down"
            if not self.db_ok
            else ("degraded" if any(c["status"] == "degraded" for c in checks) else "ok")
        )
        return {
            "schema": "system.health.v1",
            "ts": now.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "site_id": self.s.site_id, "source": "real", "component": "detection",
            "version": __version__, "status": status, "checks": checks,
        }  # fmt: skip


def _is_muted(muted: list, cow_id: str, rule: str) -> bool:
    return any(m.cow_id == cow_id and m.alert_type in (rule, "*", "all") for m in muted)


def _day_chunks(a: datetime, b: datetime):
    while a < b:
        nxt = min(b, a + timedelta(days=1))
        yield a, nxt
        a = nxt
