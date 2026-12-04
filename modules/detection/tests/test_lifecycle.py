"""Alert hygiene (brief 3.4): dedup, hysteresis, cool-down, daily budget, suppression,
record gating and outages that must not look like sick cows (brief 4.4)."""

from dataclasses import replace
from datetime import date, timedelta

from barn_contracts import errors
from barn_detection.records import ReproEvent
from barn_detection.repository import Gap, Suppression
from tests.helpers import (
    COWS,
    FEVER,
    HEAT,
    NOW,
    RULES,
    TZ,
    alerts_of,
    engine,
    windows,
)


def hours(h):
    return timedelta(hours=h)


def heat_rows(*cows, factor=None, start=14):
    eps = []
    for i, cow in enumerate(cows):
        f = HEAT if factor is None else {**HEAT, "activity_index": factor[i]}
        eps.append((cow, NOW - hours(start), NOW + hours(24), f))
    return windows(episodes=eps)


def event(i, kind, days_ago, **details):
    d = (NOW.astimezone(TZ) - timedelta(days=days_ago)).date()
    return ReproEvent(i, kind, d, details)


# ------------------------------------------------------------------ dedup / refresh
def test_running_again_does_not_duplicate_or_spam_updates():
    eng, repo = engine(heat_rows("4112"))
    eng.run(NOW)
    first = dict(repo.alerts[1])
    for minute in range(1, 6):
        rep = eng.run(NOW + timedelta(minutes=minute))
        assert (rep.opened, rep.updated) == (0, 0)
    assert len(alerts_of(repo)) == 1 and repo.alerts[1]["updated_at"] == first["updated_at"]


def test_acknowledged_alert_is_kept_not_duplicated():
    eng, repo = engine(heat_rows("4112"))
    eng.run(NOW)
    repo.alerts[1]["status"] = "acknowledged"
    eng.run(NOW + hours(3))
    assert len(alerts_of(repo)) == 1 and repo.alerts[1]["status"] == "acknowledged"


# ------------------------------------------------------------------ hysteresis
def test_alert_survives_a_dip_then_resolves_after_the_clear_period():
    rows = windows(episodes=[("4112", NOW - hours(14), NOW, HEAT)])  # heat stops at NOW
    eng, repo = engine(rows)
    eng.run(NOW)
    assert repo.alerts[1]["status"] == "open"
    eng.run(NOW + hours(3))
    assert repo.alerts[1]["status"] == "open", "relaxed thresholds still hold: hysteresis"
    eng.run(NOW + hours(30))
    a = repo.alerts[1]
    assert a["status"] == "resolved" and a["closed_at"] == NOW + hours(30)


# ------------------------------------------------------------------ cool-down
def closed_alert(repo, hours_ago, status="resolved"):
    repo.alerts[99] = {
        "cow_id": "4112", "type": "possible_heat", "severity": "watch", "score": 3.0,
        "status": status, "dedup_key": "possible_heat:4112",
        "opened_at": NOW - hours(hours_ago + 6),
        "closed_at": NOW - hours(hours_ago), "updated_at": NOW - hours(hours_ago),
    }  # fmt: skip


def test_cooldown_blocks_a_quick_repeat_then_allows_it():
    eng, repo = engine(heat_rows("4112"))
    closed_alert(repo, 3)
    rep = eng.run(NOW)
    assert (rep.opened, rep.cooldown) == (0, 1)
    eng2, repo2 = engine(heat_rows("4112"))
    closed_alert(repo2, 13)  # heat cool-down is 12 h
    assert eng2.run(NOW).opened == 1


def test_false_alarm_doubles_the_cooldown():
    eng, repo = engine(heat_rows("4112"))
    closed_alert(repo, 13, status="false_alarm")  # 13 h is past 12 h but not past 24 h
    assert eng.run(NOW).cooldown == 1


# ------------------------------------------------------------------ budget
def test_daily_budget_keeps_the_strongest_and_never_exceeds_it():
    cows = COWS[:7]
    eng, repo = engine(heat_rows(*cows, factor=[1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 2.1]), budget=5)
    rep = eng.run(NOW)
    assert rep.opened == 5 and rep.budget_dropped == 2
    kept = {a["cow_id"] for a in alerts_of(repo)}
    assert kept == set(cows[2:]), "the two weakest were dropped"
    assert eng.run(NOW + hours(3)).opened == 0, "budget is per day, not per run"
    assert eng.health()["status"] in ("ok", "degraded")


def test_budget_resets_the_next_local_day():
    eng, repo = engine(heat_rows(*COWS[:3], start=60), budget=2)
    eng.run(NOW - hours(30))
    eng.run(NOW)
    assert len(alerts_of(repo)) == 3  # 2 yesterday, 1 today


# ------------------------------------------------------------------ suppression
def test_structured_mute_stops_alerts_for_that_cow_and_type():
    mute = [Suppression("4112", "possible_heat", NOW - hours(1), NOW + hours(24))]
    eng, repo = engine(heat_rows("4112", "4113"), mute=mute)
    rep = eng.run(NOW)
    assert [a["cow_id"] for a in alerts_of(repo)] == ["4113"] and rep.suppressed >= 1


# ------------------------------------------------------------------ record gating
def run_heat(events=None, status="lactating", mounting=None):
    eng, repo = engine(heat_rows("4112"), repro={"4112": events} if events else {})
    if status != "lactating":
        repo.cow_list = [
            c.__class__(c.cow_id, status if c.cow_id == "4112" else "lactating")
            for c in repo.cow_list
        ]
    if mounting:
        repo.mounting = mounting
    rep = eng.run(NOW)
    return rep, alerts_of(repo, "possible_heat")


def test_heat_needs_records_to_agree():
    _rep, heat = run_heat([event(1, "calving", 80), event(2, "heat_observed", 21)])
    assert len(heat) == 1
    ctx = {c["label"]["key"] for c in heat[0]["evidence"]["record_context"]}
    assert ctx == {"record.days_since_calving", "record.days_since_heat"}
    assert heat[0]["evidence"]["record_context"][1]["ref"] == {
        "type": "event",
        "id": "repro_event:2",
    }


def test_heat_blocked_when_pregnant_or_too_soon_or_off_cycle_or_dry():
    pregnant = [
        event(1, "calving", 200),
        event(2, "insemination", 90),
        event(3, "pregnancy_check", 50, result="positive"),
    ]
    for events, status in [
        (pregnant, "lactating"),
        ([event(1, "calving", 30)], "lactating"),  # inside the waiting period (45 d)
        ([event(1, "calving", 90), event(2, "heat_observed", 10)], "lactating"),  # off cycle
        ([event(1, "calving", 90), event(2, "heat_observed", 21)], "dry"),
    ]:
        rep, heat = run_heat(events, status)
        assert heat == [] and rep.gated >= 1, (events, status)


def test_a_corrected_record_replaces_the_wrong_one():
    wrong = event(2, "heat_observed", 10)  # off cycle
    fixed = ReproEvent(3, "heat_observed", wrong.event_date - timedelta(days=11), {}, corrects=2)
    _rep, heat = run_heat([event(1, "calving", 90), wrong, fixed])
    assert len(heat) == 1


def test_no_records_means_a_watch_with_a_note_not_a_warning():
    _rep, heat = run_heat(None, mounting={"4112": 6})  # strong evidence, but nothing on record
    [a] = heat
    assert a["severity"] == "watch"
    assert [c["label"]["key"] for c in a["evidence"]["record_context"]] == ["record.repro.missing"]
    assert "alert.reason.mounting_seen" in {r["key"] for r in a["evidence"]["reasons"]}


# ------------------------------------------------------------------ calving watch
def test_calving_watch_only_near_the_expected_date():
    calving_up = {"activity_index": 1.8}
    rows = windows(episodes=[("4120", NOW - hours(14), NOW + hours(24), calving_up),
                             ("4121", NOW - hours(14), NOW + hours(24), calving_up)])  # fmt: skip
    near = [event(1, "insemination", 281), event(2, "pregnancy_check", 240, result="positive")]
    far = [event(3, "insemination", 150), event(4, "pregnancy_check", 110, result="positive")]
    eng, repo = engine(rows, repro={"4120": near, "4121": far})
    eng.run(NOW)
    [a] = alerts_of(repo, "calving_watch")
    assert a["cow_id"] == "4120"
    assert a["evidence"]["record_context"][0]["label"]["key"] == "record.calving.expected"


# ------------------------------------------------------------------ outages are not illness
def test_camera_outage_is_a_system_alert_and_no_cow_alerts():
    gap = Gap(
        "cam1", NOW - timedelta(minutes=3), None, "gap.reason.last_will", {"device_kind": "camera"}
    )
    eng, repo = engine(windows(), gap_list=[gap], kinds={"cam1": "camera"})
    rep = eng.run(NOW)
    [a] = alerts_of(repo)
    assert (a["type"], a["cow_id"], a["title_key"]) == (
        "system",
        None,
        "alert.system.camera_offline",
    )
    assert a["dedup_key"] == "system:cam1" and rep.system_opened == 1
    repo.gap_list = [Gap("cam1", NOW - timedelta(minutes=3), NOW + timedelta(minutes=2))]
    rep = eng.run(NOW + timedelta(minutes=3))
    assert rep.system_resolved == 1 and repo.alerts[1]["status"] == "resolved"


def test_reader_outage_hides_feeding_but_raises_no_cow_alert():
    start = NOW - hours(7)
    rows = [w for w in windows() if not (w.signal == "feeding_min" and w.start >= start)]
    gap = Gap("reader-feed-1", start, None)
    eng, repo = engine(rows, gap_list=[gap], kinds={"reader-feed-1": "reader"})
    eng.run(NOW)
    assert {a["type"] for a in alerts_of(repo)} == {"system"}


def test_dead_reader_with_no_marker_is_still_infrastructure_not_illness():
    """Zero feeding for the whole herd where cows normally eat (brief 4.4)."""
    start = NOW - hours(12)
    rows = [
        replace(w, value=0.0) if w.signal == "feeding_min" and w.start >= start else w
        for w in windows()
    ]
    eng, repo = engine(rows)
    eng.run(NOW)
    assert {a["type"] for a in alerts_of(repo)} == {"system"}
    assert alerts_of(repo)[0]["title_key"] == "alert.system.reader_silent"


def test_one_dead_wearable_is_not_an_alert_but_many_are_one_alert():
    kinds = {f"wear-{c}": "wearable" for c in COWS}
    one = [Gap("wear-4100", NOW - hours(2), None)]
    eng, repo = engine(windows(), gap_list=one, kinds=kinds)
    eng.run(NOW)
    assert alerts_of(repo) == []
    many = [Gap(f"wear-{c}", NOW - hours(2), None) for c in COWS[:20]]
    eng2, repo2 = engine(windows(), gap_list=many, kinds=kinds)
    eng2.run(NOW)
    assert [a["dedup_key"] for a in alerts_of(repo2)] == ["system:wearables"]


# ------------------------------------------------------------------ outputs follow the contract
def test_own_health_message_follows_the_contract():
    eng, _repo = engine(heat_rows("4112"))
    eng.run(NOW)
    msg = eng.health()
    assert errors("system.health.v1", msg) == [] and msg["component"] == "detection"
    assert {c["name"] for c in msg["checks"]} >= {"db", "run_rules", "budget"}


def test_alert_evidence_is_the_shape_the_api_reads():
    eng, repo = engine(windows(episodes=[("4124", NOW - hours(36), NOW + hours(12), FEVER)]))
    eng.run(NOW)
    [a] = alerts_of(repo, "possible_illness")
    assert set(a["evidence"]) == {"items", "reasons", "record_context"}
    assert a["title_key"] == "alert.illness.title" and a["rule_version"] == RULES["version"]
    assert a["source"] == "sim" and a["score"] > 0 and date  # score ranks the attention list
