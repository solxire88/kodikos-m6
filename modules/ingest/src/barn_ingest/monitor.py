"""Device heartbeats, last-wills and component health, turned into data_gap rows (brief 4.4).

- A last-will or an `offline` status opens a gap at its time.
- Nothing arriving for `misses` heartbeat intervals opens a gap from the last heartbeat.
  Silence is measured on arrival time, so a device with a skewed clock or a fast replay of
  old data is not mistaken for a dead one.
- The next `online` or `degraded` heartbeat closes the gap at its time.
- A component reporting `down` on system.health opens a gap; `ok` or `degraded` closes it.

Reason keys are i18n keys under gap.reason.*. Device clock skew over the threshold is
flagged (brief 4.3) and reported in ingest's own health.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from barn_ingest.repository import Repository

log = logging.getLogger("barn_ingest.monitor")

DEFAULT_HEARTBEAT_S = 30


@dataclass
class DeviceState:
    last_hb: datetime | None = None  # event time of the newest heartbeat
    last_arrival: datetime | None = None  # when it arrived (wall clock live, event time replay)
    interval_s: int = DEFAULT_HEARTBEAT_S
    offline: bool = False
    gap_id: int | None = None
    opened: tuple[datetime, str, dict] | None = None  # how the current gap was opened


class Monitor:
    def __init__(self, repo: Repository, site_id: str, misses: int = 3, skew_warn_ms: int = 3000):
        self.repo = repo
        self.site_id = site_id
        self.misses = misses
        self.skew_warn_ms = skew_warn_ms
        self.devices: dict[str, DeviceState] = {}
        self.skewed: dict[str, int] = {}  # device -> last skew seen over the threshold (ms)
        self.gaps_opened = 0
        self.gaps_closed = 0

    def load(self) -> None:
        """Pick up gaps left open by a previous run, so they are closed, not duplicated."""
        for state in self.devices.values():
            state.gap_id = None
        open_now = self.repo.open_gaps(self.site_id)
        for scope, (gap_id, from_ts) in open_now.items():
            st = self.devices.setdefault(scope, DeviceState())
            st.gap_id = gap_id
            # Heartbeats older than the gap (a replay, a late buffer) must not close it.
            if st.last_hb is None or st.last_hb < from_ts:
                st.last_hb = from_ts
        # A gap opened in a transaction that was rolled back is opened again.
        for scope, st in self.devices.items():
            if st.offline and st.gap_id is None and st.opened is not None:
                self._open(scope, st, *st.opened)

    # ------------------------------------------------------------------ messages
    def on_status(self, p: dict[str, Any], ts: datetime, arrived: datetime | None = None) -> None:
        device = p["device_id"]
        st = self.devices.setdefault(device, DeviceState())
        skew = p.get("clock_skew_ms")
        if skew is not None:
            self.check_skew(device, skew)
        will = bool(p.get("last_will"))
        if st.last_hb is not None and ts <= st.last_hb and not will:
            return  # retained copy or out-of-order heartbeat: already handled
        if p["status"] == "offline":
            # A will payload is written when the device connects, so its ts can be older
            # than the last heartbeat: the gap starts at whichever is later.
            start = max(ts, st.last_hb) if st.last_hb else ts
            reason = "gap.reason.last_will" if will else "gap.reason.device_offline"
            params = {"device_kind": p["device_kind"]}
            if p.get("reason_key"):
                params["device_reason"] = p["reason_key"]
            self._open(device, st, start, reason, params)
            st.offline = True
            st.last_hb = start  # older heartbeats (retained, replayed) must not close the gap
            return
        st.last_hb = ts
        st.last_arrival = arrived or ts
        st.interval_s = int(p.get("heartbeat_interval_s") or DEFAULT_HEARTBEAT_S)
        st.offline = False
        self._close(device, st, ts)

    def on_health(self, p: dict[str, Any], ts: datetime) -> None:
        component = p["component"]
        st = self.devices.setdefault(component, DeviceState(interval_s=0))
        if st.last_hb is not None and ts <= st.last_hb:
            return
        st.last_hb = ts
        if p["status"] == "down":
            st.offline = True
            self._open(component, st, ts, "gap.reason.component_down", {})
        else:
            st.offline = False
            self._close(component, st, ts)

    def check_skew(self, device: str, skew_ms: int) -> None:
        if abs(skew_ms) > self.skew_warn_ms:
            if device not in self.skewed:
                log.warning("clock skew on %s: %d ms", device, skew_ms)
            self.skewed[device] = skew_ms
        else:
            self.skewed.pop(device, None)

    # ------------------------------------------------------------------ time
    def check_silence(self, now: datetime) -> None:
        for device, st in self.devices.items():
            if st.offline or st.gap_id is not None or st.last_arrival is None:
                continue
            if st.interval_s > 0 and now - st.last_arrival > timedelta(
                seconds=self.misses * st.interval_s
            ):
                params = {"missed": self.misses, "interval_s": st.interval_s}
                self._open(device, st, st.last_hb, "gap.reason.device_silent", params)

    # ------------------------------------------------------------------ gaps
    def _open(self, scope: str, st: DeviceState, at: datetime, reason: str, params: dict) -> None:
        if st.gap_id is not None:
            return
        st.gap_id = self.repo.open_gap(self.site_id, scope, at, reason, params)
        st.opened = (at, reason, params)
        self.gaps_opened += 1
        log.info("data gap opened: %s from %s (%s)", scope, at.isoformat(), reason)

    def _close(self, scope: str, st: DeviceState, at: datetime) -> None:
        if st.gap_id is None:
            return
        self.repo.close_gap(st.gap_id, at)
        st.gap_id = None
        self.gaps_closed += 1
        log.info("data gap closed: %s at %s", scope, at.isoformat())
