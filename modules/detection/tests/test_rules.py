"""Brief 3.4: personal baseline + herd correction + explainable rules."""

from datetime import timedelta

from barn_detection.config import MODULE_ROOT, load_rules
from barn_detection.signals import Signals, WindowRow
from tests.helpers import (
    COWS,
    DAY0,
    FEVER,
    HEAT,
    LAME,
    NOW,
    RULES,
    alerts_of,
    engine,
    windows,
)


def hours(h):
    return timedelta(hours=h)


def test_healthy_herd_raises_nothing():
    eng, repo = engine()
    for step in range(0, 48, 3):  # every window for two days
        eng.run(NOW - hours(48) + hours(step))
    assert alerts_of(repo) == []


def test_possible_heat_has_evidence_and_ranks_by_severity():
    rows = windows(episodes=[("4112", NOW - hours(14), NOW + hours(12), HEAT)])
    eng, repo = engine(rows)
    eng.run(NOW)
    [heat] = alerts_of(repo, "possible_heat")
    assert heat["cow_id"] == "4112" and heat["dedup_key"] == "possible_heat:4112"
    assert heat["severity"] in ("watch", "warn") and heat["rule_version"] == RULES["version"]
    items = {i["signal"]: i for i in heat["evidence"]["items"]}
    assert "activity_index" in items
    act = items["activity_index"]
    assert act["value"] > act["baseline_high"] > act["baseline_low"]
    assert act["z"] >= 2.0 and 0.6 <= act["coverage"] <= 1.0
    assert act["label"]["key"] == "evidence.activity_index_up"
    assert {r["key"] for r in heat["evidence"]["reasons"]} >= {"alert.reason.activity_index_up"}
    assert alerts_of(repo, "possible_illness") == alerts_of(repo, "possible_lameness") == []


def test_fever_is_urgent_with_temperature_and_wins_over_lameness():
    rows = windows(episodes=[("4124", NOW - hours(36), NOW + hours(12), FEVER)])
    eng, repo = engine(rows)
    for step in range(0, 37, 3):
        eng.run(NOW - hours(36) + hours(step))
    [ill] = alerts_of(repo, "possible_illness")
    assert ill["cow_id"] == "4124" and ill["severity"] == "urgent"
    assert "body_temp_c" in {i["signal"] for i in ill["evidence"]["items"]}
    assert alerts_of(repo, "possible_lameness") == [], "fever explains the same signals"


def test_lameness_is_a_slow_change_not_a_few_hours():
    rows = windows(episodes=[("4109", NOW - hours(60), NOW + hours(12), LAME)])
    eng, repo = engine(rows)
    eng.run(NOW - hours(54))  # 6 h in: far too little to call it lameness
    assert alerts_of(repo, "possible_lameness") == []
    eng.run(NOW)
    [lame] = alerts_of(repo, "possible_lameness")
    assert lame["cow_id"] == "4109"


def test_hot_day_for_the_whole_herd_flags_nobody():
    """Herd correction (brief 3.4): a hot day or ration change moves every cow."""
    hot = [((NOW - hours(30), NOW + hours(12)), {"activity_index": 1.5, "feeding_min": 0.7})]
    eng, repo = engine(windows(herd_shift=hot))
    for step in range(0, 31, 3):
        eng.run(NOW - hours(30) + hours(step))
    assert alerts_of(repo) == []


def test_one_noisy_window_is_not_an_alert():
    spike = [("4115", NOW - hours(6), NOW - hours(3), HEAT)]  # a single 3 h window
    eng, repo = engine(windows(episodes=spike))
    eng.run(NOW)
    assert alerts_of(repo) == []


def test_missing_data_is_not_zero():
    """A wearable and reader outage must never look like a sick cow (brief 4.4)."""
    gone = [(c, NOW - hours(30), NOW + hours(1)) for c in COWS]
    eng, repo = engine(windows(drop=gone))
    eng.run(NOW)
    assert alerts_of(repo) == []


def test_low_coverage_windows_never_count():
    thin = [("4112", NOW - hours(14), NOW + hours(12), 0.3)]
    rows = windows(episodes=[("4112", NOW - hours(14), NOW + hours(12), HEAT)], low_coverage=thin)
    eng, repo = engine(rows)
    eng.run(NOW)
    assert alerts_of(repo) == []


def test_no_baseline_without_enough_days():
    short = [
        w
        for w in windows(episodes=[("4112", NOW - hours(14), NOW + hours(12), HEAT)])
        if w.start >= NOW - timedelta(days=3)
    ]  # 3 days of history, min is 5
    eng, repo = engine(short)
    eng.run(NOW)
    assert alerts_of(repo) == []


def test_baseline_ignores_flagged_days():
    sig = Signals(RULES, 0.6)
    start = DAY0 + timedelta(days=10, hours=6)
    rows = [
        WindowRow("4100", "feeding_min", start - timedelta(days=k), 90.0 if k <= 7 else 40.0, 1.0)
        for k in range(1, 12)
    ]
    sig.load(rows)
    assert sig.baseline("4100", "feeding_min", start).median == 90.0
    sig.set_flagged({"4100": {sig.local_day(start - timedelta(days=k)) for k in range(1, 7)}})
    assert sig.baseline("4100", "feeding_min", start).median == 40.0  # flagged days left out


def test_rules_file_is_valid_and_versioned():
    rules = load_rules(MODULE_ROOT / "rules" / "rules.v0.yaml")
    assert rules["version"].startswith("v") and set(rules["rules"]) >= {
        "possible_heat", "possible_illness", "possible_lameness", "calving_watch"}  # fmt: skip
