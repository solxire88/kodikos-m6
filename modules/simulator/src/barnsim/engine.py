"""The simulation engine: steps minute by minute and yields messages in time order.

Per cow and minute it picks an activity (eating at the feed fence, lying, standing,
walking, milking) from the daily rhythm, the cow's personality, weather and latent
states, then derives what each device would have sent: feed-fence and gate reads,
wearable summaries, camera frames (live window only), heartbeats, plus ground truth.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from barnsim import messages as m
from barnsim.herd import SimCow, build_herd
from barnsim.plan import (
    Effects,
    Episode,
    FaultWindow,
    WeatherPlan,
    combined_effects,
    plan_episodes,
    plan_faults,
)
from barnsim.scenario import Scenario
from barnsim.timeutil import SITE_TZ, floor_minute, local_day, local_hour

MINUTE = timedelta(minutes=1)
NO_EFFECTS = Effects()
FENCE_POSITIONS = 40
CAMERA_POSITIONS = 24  # the dome camera sees only part of the feed fence
MILKING_SESSIONS = ((5, 0), (16, 30))  # site-local start times
MILKING_SPACING = timedelta(seconds=45)
GATE_TRACK_WINDOW = timedelta(seconds=4)
ACTIVITY_INDEX = {"lying": 3, "eating": 18, "standing": 12, "walking": 55, "milking": 35}


def _bump(hour: float, centre: float, width: float) -> float:
    d = min(abs(hour - centre), 24 - abs(hour - centre))
    return math.exp(-0.5 * (d / width) ** 2)


def eat_rate(hour: float) -> float:
    """Chance per minute that a standing cow starts a feed visit (feed delivery peaks)."""
    return (
        0.008
        + 0.06 * _bump(hour, 6.75, 1.2)
        + 0.06 * _bump(hour, 17.75, 1.2)
        + 0.025 * _bump(hour, 12, 1.5)
    )


def lie_rate(hour: float) -> float:
    """Chance per minute that a standing cow lies down (more at night)."""
    return 0.018 + 0.05 * _bump(hour, 1, 3)


def lying_bout_minutes(hour: float) -> float:
    return 45 + 35 * _bump(hour, 1, 3)


@dataclass
class CowState:
    rng: random.Random
    read_rng: random.Random
    activity: str = "standing"
    position: int = 0
    track_id: int | None = None
    effects: Effects = NO_EFFECTS
    act_sum: float = 0.0
    lying_min: int = 0
    rum_min: int = 0
    minutes: int = 0


@dataclass
class _Transitions:
    """Timed one-off messages (truth and status changes), consumed in order."""

    items: list[tuple[datetime, int, str, dict[str, Any], bool]] = field(default_factory=list)
    pos: int = 0


class Simulator:
    def __init__(
        self,
        scenario: Scenario,
        anchor: datetime,
        start: datetime | None = None,
        warmup: timedelta = timedelta(0),
    ):
        self.sc = scenario
        self.anchor = floor_minute(anchor)
        self.start = floor_minute(start or self.anchor - timedelta(days=scenario.backfill_days))
        self.warmup = warmup  # simulated silently before start so cows are not all standing
        self.site = scenario.site_id
        self.topics = m.Topics(self.site)
        self.herd: list[SimCow] = build_herd(scenario.herd_size, scenario.herd_seed)
        self.episodes: list[Episode] = plan_episodes(self.herd, scenario, self.start, self.anchor)
        self.faults: list[FaultWindow] = plan_faults(self.herd, scenario, self.start, self.anchor)
        self.weather = WeatherPlan(scenario, self.start, self.anchor)
        r = scenario.rates
        self.camera_from = self.anchor - timedelta(hours=r.camera_backfill_hours)
        self.heartbeats_from = self.anchor
        self._cow_eps: dict[str, list[Episode]] = defaultdict(list)
        for ep in self.episodes:
            self._cow_eps[ep.cow_id].append(ep)
        self._faults_by_type: dict[str, list[FaultWindow]] = defaultdict(list)
        for f in self.faults:
            self._faults_by_type[f.type].append(f)
        self._state = {
            c.cow_id: CowState(
                rng=random.Random(f"behaviour:{scenario.seed}:{c.cow_id}"),
                read_rng=random.Random(f"reads:{scenario.seed}:{c.cow_id}"),
                position=c.slot,
            )
            for c in self.herd
        }
        self._cam_rng = random.Random(f"camera:{scenario.seed}")
        self._seq = 0
        self._read_seq: dict[str, int] = defaultdict(int)
        self._frame_seq = 0
        self._next_track = 1
        self._gate_tracks: list[tuple[datetime, int, str]] = []  # (pass time, track id, cow)
        self._milking: dict[int, dict[str, datetime]] = {}
        self._transitions = self._plan_transitions()

    # ------------------------------------------------------------------ public
    def messages(self, end: datetime | None = None) -> Iterator[m.Message]:
        """All messages from self.start until end (forever when end is None), in order."""
        t = self.start - self.warmup
        while t < self.start:
            self._minute(t)  # advance behaviour state only; nothing is emitted
            t += MINUTE
        yield from sorted(self._startup(t))
        while end is None or t < end:
            batch = self._minute(t)
            batch.sort()
            for msg in batch:
                if end is None or msg.at < end:  # window-end readings may land on `end`
                    yield msg
            t += MINUTE

    def shutdown(self, at: datetime) -> list[m.Message]:
        """What the broker would deliver when the simulated devices vanish: every device
        offline (last-will) and simulator health down, all retained. Stopping must never
        leave a stale 'online' behind (brief 4.4)."""
        hb = self.sc.rates.heartbeat_interval_s
        out = []
        for device_id, kind in self.devices():
            payload = m.device_status(
                at,
                self.site,
                device_id,
                kind,
                "offline",
                heartbeat_s=hb,
                last_will=True,
                reason_key="health.simulator.stopped",
            )
            out.append(self._msg(at, self._status_topic(device_id, kind), payload, True))
        down = m.health(at, self.site, "down", [{"name": "simulator", "status": "down"}])
        out.append(self._msg(at, self.topics.health("simulator"), down, True))
        return out

    def devices(self) -> list[tuple[str, str]]:
        """(device_id, device_kind) of every simulated device."""
        sc = self.sc
        return [
            (sc.feed_reader, "reader"),
            (sc.gate_reader, "reader"),
            (sc.cam_id, "camera"),
            (sc.env_sensor, "env_sensor"),
            *[(c.device_id, "wearable") for c in self.herd],
        ]

    # ------------------------------------------------------------------ helpers
    def _msg(self, at: datetime, topic: str, payload: dict, retain: bool = False) -> m.Message:
        self._seq += 1
        return m.Message(at, self._seq, topic, payload, retain)

    def _fault(self, kind: str, target: str, ts: datetime) -> FaultWindow | None:
        for f in self._faults_by_type.get(kind, ()):
            if f.target == target and f.active(ts):
                return f
        return None

    def _dead(self, device_id: str, ts: datetime) -> bool:
        return any(
            self._fault(k, device_id, ts) is not None
            for k in ("reader_dead", "camera_dead", "wearable_dropout")
        )

    def _skewed(self, device_id: str, ts: datetime) -> datetime:
        f = self._fault("clock_drift", device_id, ts)
        return ts + timedelta(milliseconds=f.magnitude or 0) if f else ts

    def _status_topic(self, device_id: str, kind: str) -> str:
        if kind == "reader":
            return self.topics.reader_status(device_id)
        return self.topics.device_status(device_id)

    def _kind(self, device_id: str) -> str:
        return dict(self.devices())[device_id]

    def _milk_times(self, ts: datetime) -> dict[str, datetime]:
        day = local_day(ts)
        if day not in self._milking:
            local_date = ts.astimezone(SITE_TZ).date()
            times: dict[str, datetime] = {}
            lactating = [c.cow_id for c in self.herd if c.lactating]
            for i, (hh, mm) in enumerate(MILKING_SESSIONS):
                order = list(lactating)
                random.Random(f"milking:{self.sc.seed}:{day}:{i}").shuffle(order)
                begin = datetime(
                    local_date.year, local_date.month, local_date.day, hh, mm, tzinfo=SITE_TZ
                )
                for k, cow_id in enumerate(order):
                    times[f"{cow_id}:{i}"] = begin + k * MILKING_SPACING
            self._milking = {day: times}  # keep one day only
        return self._milking[day]

    # ------------------------------------------------------------------ planning
    def _plan_transitions(self) -> _Transitions:
        sc, out = self.sc, _Transitions()
        truth = self.topics.truth()

        def add(at: datetime, topic: str, payload: dict, retain: bool = False) -> None:
            if at >= self.start:
                out.items.append((at, len(out.items), topic, payload, retain))

        for ep in self.episodes:
            for at, state in ((ep.start, ep.state), (ep.end, "healthy")):
                add(
                    at,
                    truth,
                    m.truth(
                        at,
                        self.site,
                        sc.scenario_id,
                        sc.seed,
                        "state_change",
                        cow_id=ep.cow_id,
                        state=state,
                        onset_ts=m.iso(ep.start),
                        expected_end_ts=m.iso(ep.end),
                    ),
                )
            if ep.scripted:
                add(
                    ep.start,
                    truth,
                    m.truth(
                        ep.start,
                        self.site,
                        sc.scenario_id,
                        sc.seed,
                        "scripted_event",
                        cow_id=ep.cow_id,
                        event=ep.scripted,
                    ),
                )
        for f in self.faults:
            fault = {"type": f.type, "target": f.target}
            if f.magnitude is not None:
                fault["magnitude"] = f.magnitude
            for at, kind in ((f.start, "fault_injected"), (f.end, "fault_cleared")):
                add(at, truth, m.truth(at, self.site, sc.scenario_id, sc.seed, kind, fault=fault))
            if f.scripted:
                add(
                    f.start,
                    truth,
                    m.truth(
                        f.start,
                        self.site,
                        sc.scenario_id,
                        sc.seed,
                        "scripted_event",
                        event=f.scripted,
                    ),
                )
            if f.type in ("reader_dead", "camera_dead", "wearable_dropout"):
                kind = self._kind(f.target)
                reason = {
                    "reader_dead": "health.reader.silent",
                    "camera_dead": "health.camera.no_frames",
                    "wearable_dropout": "health.wearable.no_data",
                }[f.type]
                topic = self._status_topic(f.target, kind)
                hb = sc.rates.heartbeat_interval_s
                add(
                    f.start,
                    topic,
                    m.device_status(
                        f.start,
                        self.site,
                        f.target,
                        kind,
                        "offline",
                        heartbeat_s=hb,
                        last_will=True,
                        reason_key=reason,
                    ),
                    True,
                )
                add(
                    f.end,
                    topic,
                    m.device_status(f.end, self.site, f.target, kind, "online", heartbeat_s=hb),
                    True,
                )
        out.items.sort(key=lambda x: (x[0], x[1]))
        return out

    def _startup(self, t: datetime) -> list[m.Message]:
        sc, out = self.sc, []
        hb = sc.rates.heartbeat_interval_s
        for device_id, kind in self.devices():
            status = "offline" if self._dead(device_id, t) else "online"
            payload = m.device_status(
                t, self.site, device_id, kind, status, heartbeat_s=hb, last_will=status == "offline"
            )
            out.append(self._msg(t, self._status_topic(device_id, kind), payload, True))
        out.append(self._msg(t, self.topics.health("simulator"), self._health(t), True))
        for ep in self.episodes:  # states already running when the stream starts
            if ep.start < t < ep.end:
                out.append(
                    self._msg(
                        t,
                        self.topics.truth(),
                        m.truth(
                            t,
                            self.site,
                            sc.scenario_id,
                            sc.seed,
                            "state_change",
                            cow_id=ep.cow_id,
                            state=ep.state,
                            onset_ts=m.iso(ep.start),
                            expected_end_ts=m.iso(ep.end),
                        ),
                    )
                )
        tr = self._transitions
        while tr.pos < len(tr.items) and tr.items[tr.pos][0] < t:
            tr.pos += 1
        return out

    def _health(self, t: datetime) -> dict:
        mode = "live" if t >= self.anchor else "backfill"
        return m.health(
            t,
            self.site,
            "ok",
            [
                {"name": "mqtt", "status": "ok"},
                {"name": "mode_" + mode, "status": "ok"},
            ],
        )

    # ------------------------------------------------------------------ one minute
    def _minute(self, t: datetime) -> list[m.Message]:
        sc, out = self.sc, []
        nxt = t + MINUTE
        tr = self._transitions
        while tr.pos < len(tr.items) and tr.items[tr.pos][0] < nxt:
            at, _, topic, payload, retain = tr.items[tr.pos]
            out.append(self._msg(at, topic, payload, retain))
            tr.pos += 1

        hour = local_hour(t)
        weather = self.weather.at(t)
        milk = self._milk_times(t)
        rates = (eat_rate(hour), lie_rate(hour), lying_bout_minutes(hour))
        feed_dead = self._dead(sc.feed_reader, t)
        gate_dead = self._dead(sc.gate_reader, t)
        for cow in self.herd:
            st = self._state[cow.cow_id]
            eps = [e for e in self._cow_eps.get(cow.cow_id, ()) if e.active(t)]
            st.effects = combined_effects(eps, t) if eps else NO_EFFECTS
            milk_at = None
            if cow.lactating:
                for i in range(len(MILKING_SESSIONS)):
                    at = milk.get(f"{cow.cow_id}:{i}")
                    if at is not None and abs(at - t) <= timedelta(minutes=10):
                        milk_at = at
            self._step(cow, st, rates, weather.stress, milk_at is not None)
            if milk_at is not None and t <= milk_at < nxt and not gate_dead:
                out.append(self._gate_read(cow, st, milk_at))
            if st.activity == "eating" and not feed_dead:
                out.extend(self._feed_reads(cow, st, t))
            self._accumulate(cow, st, weather.stress)

        if self._boundary(nxt, sc.rates.wearable_interval_s):
            for cow in self.herd:
                msg = self._wearable(cow, self._state[cow.cow_id], nxt, hour, weather.stress)
                if msg is not None:
                    out.append(msg)
        if self._boundary(nxt, sc.rates.env_interval_s) and not self._dead(sc.env_sensor, t):
            w = self.weather.at(nxt)
            out.append(
                self._msg(
                    nxt,
                    self.topics.reading(sc.env_sensor),
                    m.sensor_reading(
                        self._skewed(sc.env_sensor, nxt),
                        self.site,
                        sc.env_sensor,
                        "env_sensor",
                        [
                            {"metric": "ambient_temp_c", "value": w.temp_c, "unit": "degC"},
                            {"metric": "ambient_rh_pct", "value": w.rh_pct, "unit": "pct"},
                            {"metric": "thi", "value": w.thi, "unit": "index"},
                        ],
                    ),
                )
            )
        if t >= self.camera_from and not self._dead(sc.cam_id, t):
            out.extend(self._frames(t))
        if t >= self.heartbeats_from:
            out.extend(self._heartbeats(t))
        return out

    @staticmethod
    def _boundary(ts: datetime, interval_s: int) -> bool:
        return int(ts.timestamp()) % interval_s == 0

    def _step(
        self,
        cow: SimCow,
        st: CowState,
        rates: tuple[float, float, float],
        stress: float,
        milking: bool,
    ) -> None:
        p, fx, rng = cow.personality, st.effects, st.rng
        eat, lie, bout = rates
        if milking:
            if st.activity != "milking":
                st.track_id = None
            st.activity = "milking"
            return
        if st.activity == "eating":
            if rng.random() < 1 / (p.meal_minutes * fx.meal):
                st.activity, st.track_id = "standing", None
            return
        if st.activity == "lying":
            if rng.random() < fx.lying**-0.5 / bout:
                st.activity = "standing"
            return
        pe = eat * p.feed_drive * fx.feed * (1 - 0.2 * stress)
        pl = lie * p.lying_drive * fx.lying * (1 - 0.1 * stress)
        r = rng.random()
        if r < pe:
            st.activity = "eating"
            st.position = (cow.slot + rng.randint(-3, 3)) % FENCE_POSITIONS
            st.track_id = self._next_track
            self._next_track += 1
        elif r < pe + pl:
            st.activity = "lying"
        else:
            st.activity = "walking" if rng.random() < min(0.9, 0.2 * fx.walk) else "standing"

    def _accumulate(self, cow: SimCow, st: CowState, stress: float) -> None:
        p, fx, rng = cow.personality, st.effects, st.rng
        level = ACTIVITY_INDEX[st.activity] * p.activity / 45
        if st.activity != "lying":
            level *= fx.activity**0.5
        st.act_sum += max(0.0, level + rng.gauss(0, 2))
        st.lying_min += st.activity == "lying"
        if st.activity in ("lying", "standing"):
            chance = p.rumination / 60 * fx.rumination * (1 - 0.2 * stress)
            st.rum_min += rng.random() < chance
        st.minutes += 1

    # ------------------------------------------------------------------ devices
    def _feed_reads(self, cow: SimCow, st: CowState, t: datetime) -> list[m.Message]:
        sc, rng, out = self.sc, st.read_rng, []
        interval = sc.rates.read_interval_s
        miss = self._fault("rfid_missed_reads", sc.feed_reader, t)
        dup = self._fault("rfid_duplicate_reads", sc.feed_reader, t)
        miss_p = sc.rates.baseline_miss_rate + ((miss.magnitude or 0.3) if miss else 0.0)
        for k in range(max(1, 60 // interval)):
            at = t + timedelta(seconds=k * interval + rng.uniform(0, min(3, interval - 1)))
            if rng.random() < miss_p:
                continue
            self._read_seq[sc.feed_reader] += 1
            payload = m.reader_event(
                self._skewed(sc.feed_reader, at),
                self.site,
                sc.feed_reader,
                1 + st.position * 4 // FENCE_POSITIONS,
                cow.tag_id,
                max(-90.0, min(-30.0, rng.gauss(-58, 6))),
                rng.randint(3, 12),
                self._read_seq[sc.feed_reader],
            )
            out.append(self._msg(at, self.topics.read(sc.feed_reader), payload))
            if dup and rng.random() < (dup.magnitude or 0.1):
                out.append(self._msg(at, self.topics.read(sc.feed_reader), dict(payload)))
        return out

    def _gate_read(self, cow: SimCow, st: CowState, at: datetime) -> m.Message:
        sc = self.sc
        self._read_seq[sc.gate_reader] += 1
        track = self._next_track
        self._next_track += 1
        self._gate_tracks.append((at, track, cow.cow_id))
        payload = m.reader_event(
            self._skewed(sc.gate_reader, at),
            self.site,
            sc.gate_reader,
            1,
            cow.tag_id,
            max(-90.0, min(-30.0, st.read_rng.gauss(-50, 4))),
            st.read_rng.randint(1, 3),
            self._read_seq[sc.gate_reader],
        )
        return self._msg(at, self.topics.read(sc.gate_reader), payload)

    def _wearable(
        self, cow: SimCow, st: CowState, at: datetime, hour: float, stress: float
    ) -> m.Message | None:
        minutes, act, lying, rum = st.minutes, st.act_sum, st.lying_min, st.rum_min
        st.minutes, st.act_sum, st.lying_min, st.rum_min = 0, 0.0, 0, 0
        if minutes == 0 or self._dead(cow.device_id, at - MINUTE):
            return None  # missing is not zero: a dropout sends nothing
        p, fx = cow.personality, st.effects
        day_offset = random.Random(f"temp:{self.sc.seed}:{cow.cow_id}:{local_day(at)}").gauss(
            0, 0.05 * p.noise
        )
        temp = (
            p.body_temp_c
            + 0.25 * math.sin((hour - 11) / 24 * 2 * math.pi)
            + fx.temp
            + 0.4 * stress
            + day_offset
            + st.rng.gauss(0, 0.08 * p.noise)
        )
        window = self.sc.rates.wearable_interval_s
        readings = [
            {
                "metric": "activity_index",
                "value": round(act / minutes, 1),
                "unit": "index",
                "window_s": window,
            },
            {"metric": "lying_min", "value": lying, "unit": "min", "window_s": window},
            {"metric": "rumination_min", "value": rum, "unit": "min", "window_s": window},
            {"metric": "body_temp_c", "value": round(temp, 2), "unit": "degC", "window_s": 0},
        ]
        payload = m.sensor_reading(
            self._skewed(cow.device_id, at), self.site, cow.device_id, "wearable", readings
        )
        return self._msg(at, self.topics.reading(cow.device_id), payload)

    def _frames(self, t: datetime) -> list[m.Message]:
        sc, rng, out = self.sc, self._cam_rng, []
        fps = sc.rates.camera_fps
        n = max(1, round(60 * fps))
        eaters = [
            (c, self._state[c.cow_id])
            for c in self.herd
            if self._state[c.cow_id].activity == "eating"
            and self._state[c.cow_id].position < CAMERA_POSITIONS
        ]
        self._gate_tracks = [g for g in self._gate_tracks if g[0] >= t - GATE_TRACK_WINDOW]
        switch = self._fault("track_id_switch", sc.cam_id, t)
        for i in range(n):
            at = t + timedelta(seconds=i / fps)
            tracks: list[dict[str, Any]] = []
            for _cow, st in eaters:
                if rng.random() < 0.03:
                    continue  # detector miss
                x = 0.02 + st.position * 0.04
                behaviour = ("eating", rng.uniform(0.7, 0.95))
                if rng.random() < 0.03:
                    behaviour = ("none", rng.uniform(0.4, 0.6))  # label flicker
                if st.effects.mount and rng.random() < st.effects.mount:
                    behaviour = ("mounting", rng.uniform(0.5, 0.8))
                tracks.append(
                    self._track(
                        st.track_id or 0,
                        [x, 0.08, x + 0.035, 0.4],
                        "feed_alley",
                        "standing",
                        behaviour,
                        rng,
                    )
                )
            for passed, track_id, _cow_id in self._gate_tracks:
                offset = (at - passed).total_seconds()
                if abs(offset) <= GATE_TRACK_WINDOW.total_seconds():
                    x = 0.85 + offset * 0.02
                    tracks.append(
                        self._track(
                            track_id,
                            [x - 0.05, 0.55, x + 0.05, 0.95],
                            "gate",
                            "standing",
                            ("walking", rng.uniform(0.7, 0.9)),
                            rng,
                        )
                    )
            if switch and len(tracks) >= 2:
                tracks[0]["track_id"], tracks[1]["track_id"] = (
                    tracks[1]["track_id"],
                    tracks[0]["track_id"],
                )
            self._frame_seq += 1
            payload = m.observation(
                self._skewed(sc.cam_id, at),
                self.site,
                sc.cam_id,
                self._frame_seq,
                tracks,
                rng.randint(40, 150),
            )
            out.append(self._msg(at, self.topics.obs(sc.cam_id), payload))
        return out

    @staticmethod
    def _track(
        track_id: int,
        bbox: list[float],
        zone: str,
        posture: str,
        behaviour: tuple[str, float],
        rng: random.Random,
    ) -> dict[str, Any]:
        return {
            "track_id": track_id,
            "bbox": [round(min(1.0, max(0.0, v)), 4) for v in bbox],
            "det_p": round(rng.uniform(0.8, 0.99), 3),
            "zone": zone,
            "posture": {"label": posture, "p": round(rng.uniform(0.85, 0.98), 3)},
            "behaviour": {"label": behaviour[0], "p": round(behaviour[1], 3)},
        }

    def _heartbeats(self, t: datetime) -> list[m.Message]:
        sc, out = self.sc, []
        hb = sc.rates.heartbeat_interval_s
        for s in range(0, 60, hb):
            at = t + timedelta(seconds=s)
            if not self._boundary(at, hb):
                continue
            for device_id, kind in self.devices():
                if self._dead(device_id, at):
                    continue
                drift = self._fault("clock_drift", device_id, at)
                battery = None
                if kind == "wearable":
                    days = (at - self.start) / timedelta(days=1)
                    battery = round(max(5.0, 100 - 0.25 * days), 1)
                payload = m.device_status(
                    self._skewed(device_id, at),
                    self.site,
                    device_id,
                    kind,
                    "online",
                    heartbeat_s=hb,
                    uptime_s=int((at - self.start).total_seconds()),
                    battery_pct=battery,
                    clock_skew_ms=int(drift.magnitude or 0) if drift else None,
                )
                out.append(self._msg(at, self._status_topic(device_id, kind), payload, True))
            if at.second == 0:
                out.append(self._msg(at, self.topics.health("simulator"), self._health(at), True))
        return out
