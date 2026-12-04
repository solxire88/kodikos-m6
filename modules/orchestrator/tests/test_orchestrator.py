import copy
import io
import json
from datetime import UTC, datetime
from urllib.parse import urlencode

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from barn_contracts import load_schema
from barn_orchestrator import comparison
from barn_orchestrator.api import make_app
from barn_orchestrator.demo import build, load_manifest, observation
from barn_orchestrator.registry import Registry, RegistryError
from barn_orchestrator.service import Orchestrator, model_ref

BASE = ("cow-behaviour", "1.0.0")
CAND = ("cow-behaviour", "1.1.0")
WINDOW = {"from": "2026-12-04T00:00:00Z", "to": "2026-12-04T12:00:00Z"}
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def registry_with_two() -> Registry:
    reg = Registry()
    for v in ("1.0.0", "1.1.0"):
        reg.register(load_manifest(v))
        reg.transition(("cow-behaviour", v), "shadow", "t")
    return reg


def frame(seq, tracks, model=BASE):
    return {
        "schema": "cow.observation.v1",
        "ts": "2026-12-04T11:00:00Z",
        "site_id": "site-dev",
        "source": "sim",
        "cam_id": "cam1",
        "frame_seq": seq,
        "model": model_ref(model),
        "tracks": [
            {
                "track_id": i,
                "bbox": b,
                "det_p": 0.9,
                "posture": {"label": p, "p": 0.9},
                "behaviour": {"label": bh, "p": 0.9},
            }
            for i, (b, p, bh) in enumerate(tracks)
        ],
    }


COW_A = ([0.1, 0.1, 0.3, 0.4], "standing", "eating")
COW_B = ([0.5, 0.5, 0.7, 0.8], "lying", "none")


# --- registry ---


def test_a_model_is_registered_only_with_a_valid_manifest():
    reg = Registry()
    bad = {**load_manifest("1.0.0"), "capabilities": []}
    with pytest.raises(RegistryError) as err:
        reg.register(bad)
    assert err.value.key == "manifest.invalid" and reg.models == {}
    reg.register(load_manifest("1.0.0"))
    with pytest.raises(RegistryError, match=r"model.exists"):
        reg.register(load_manifest("1.0.0"))


def test_state_machine_refuses_jumps():
    reg = Registry()
    reg.register(load_manifest("1.0.0"))
    with pytest.raises(RegistryError, match=r"model.bad_transition"):
        reg.transition(BASE, "live", "t")  # registered -> live is not allowed
    reg.transition(BASE, "shadow", "t")
    reg.transition(BASE, "canary", "t")
    reg.transition(BASE, "live", "t")


def test_promote_retires_the_old_live_model_and_rebinds_every_signal():
    reg = registry_with_two()
    reg.apply("promote", BASE, {}, "t")
    assert set(reg.bindings.values()) == {BASE}
    reg.apply("promote", CAND, {}, "t")
    assert reg.models[BASE].state == "retired" and reg.models[CAND].state == "live"
    assert set(reg.bindings.values()) == {CAND}
    assert reg.authoritative("posture") == CAND
    assert len(reg.bindings) == 4  # one authoritative model per signal


def test_rollback_restores_the_previous_version():
    reg = registry_with_two()
    reg.apply("promote", BASE, {}, "t")
    reg.apply("promote", CAND, {}, "t")
    reg.apply("rollback", CAND, {}, "t")
    assert (reg.models[BASE].state, reg.models[CAND].state) == ("live", "disabled")
    assert set(reg.bindings.values()) == {BASE}
    with pytest.raises(RegistryError, match=r"rollback.not_live"):
        reg.apply("rollback", CAND, {}, "t")


def test_rollback_without_a_previous_version_is_refused():
    reg = registry_with_two()
    reg.apply("promote", BASE, {}, "t")
    with pytest.raises(RegistryError, match=r"rollback.no_previous"):
        reg.apply("rollback", BASE, {}, "t")


def test_disable_drops_bindings_and_schedules():
    reg = registry_with_two()
    reg.apply("promote", BASE, {}, "t")
    reg.apply("schedule", BASE, {"schedule": {"cam_id": "cam1", "fps": 2}}, "t")
    reg.apply("disable", BASE, {}, "t")
    assert reg.bindings == {} and not reg.schedules[0].enabled


def test_a_binding_needs_a_capability_and_a_live_model():
    reg = registry_with_two()
    with pytest.raises(RegistryError, match=r"binding.not_live"):
        reg.bind("posture", BASE, "t")
    reg.apply("promote", BASE, {}, "t")
    with pytest.raises(RegistryError, match=r"binding.not_a_capability"):
        reg.bind("keypoints", BASE, "t")


def test_schedule_respects_model_max_fps_and_the_cpu_budget():
    reg = registry_with_two()
    reg.cpu_budget = 0.3  # 40 ms/frame: 5 fps = 0.2 cores
    with pytest.raises(RegistryError, match=r"fps_above_model_max"):
        reg.add_schedule(BASE, "cam1", None, 9, "t")
    reg.add_schedule(BASE, "cam1", None, 5, "t")
    with pytest.raises(RegistryError, match=r"over_budget"):
        reg.add_schedule(CAND, "cam2", None, 5, "t")
    assert reg.schedules[0].mode == "shadow"


def test_every_change_is_audited():
    reg = registry_with_two()
    reg.apply("promote", BASE, {}, "user:ann")
    actions = [a["action"] for a in reg.audit]
    assert actions.count("model.register") == 2 and "signal.bind" in actions
    assert all(a["actor"] and a["entity_id"] for a in reg.audit)


# --- comparison ---


def test_identical_models_agree_completely():
    frames = [frame(i, [COW_A, COW_B]) for i in range(5)]
    cand = [frame(i, [COW_A, COW_B], CAND) for i in range(5)]
    per = {
        s["signal"]: s
        for s in comparison.compare(frames, cand, ["detection", "posture", "behaviour.eating"])
    }
    assert all(s["agreement"] == 1.0 and s["n_frames"] == 5 for s in per.values())
    assert per["detection"]["baseline_rate"] == 2.0 and per["posture"]["baseline_rate"] == 0.5


def test_a_flipped_posture_and_a_missed_cow_lower_agreement():
    base = [frame(i, [COW_A, COW_B]) for i in range(4)]
    flipped = ([0.5, 0.5, 0.7, 0.8], "standing", "none")
    cand = [frame(0, [COW_A, flipped], CAND)] + [frame(i, [COW_A], CAND) for i in range(1, 4)]
    per = {s["signal"]: s for s in comparison.compare(base, cand, ["detection", "posture"])}
    assert per["detection"]["agreement"] == pytest.approx((1 + 3 * 0.5) / 4)
    assert per["posture"]["agreement"] == pytest.approx(0.8)  # 4 of 5 pairs agree


def test_only_aligned_frames_count_and_nothing_aligned_gives_no_signals():
    base = [frame(i, [COW_A]) for i in range(3)]
    cand = [frame(i + 10, [COW_A], CAND) for i in range(3)]
    assert comparison.compare(base, cand, ["detection"]) == []


def test_only_signals_both_models_declare_are_compared():
    a, b = load_manifest("1.0.0"), load_manifest("1.1.0")
    b = {**b, "capabilities": ["detection", "posture"]}
    assert comparison.common_signals(a, b) == ["detection", "posture"]


def test_compare_models_uses_the_window_and_returns_a_stable_id():
    orch = build(frames=40)
    params = {"baseline": model_ref(BASE), "candidate": model_ref(CAND), "window": WINDOW}
    first = orch.compare_models(params)
    assert first == orch.compare_models(params) and first["per_signal"]
    empty = orch.compare_models(
        {**params, "window": {"from": "2026-01-01T00:00:00Z", "to": "2026-01-02T00:00:00Z"}}
    )
    assert empty["per_signal"] == [] and empty["comparison_id"] != first["comparison_id"]
    only = orch.compare_models({**params, "signals": ["posture"]})
    assert [s["signal"] for s in only["per_signal"]] == ["posture"]


# --- watchdog and health ---


def fresh():
    orch = Orchestrator(clock=lambda: NOW)
    for v in ("1.0.0", "1.1.0"):
        orch.registry.register(load_manifest(v))
        orch.registry.transition(("cow-behaviour", v), "shadow", "t")
    orch.registry.apply("promote", BASE, {}, "t")
    return orch


def test_three_crashes_in_a_row_disable_the_model_at_once():
    orch = fresh()
    for _ in range(2):
        orch.record_model_error(model_ref(BASE))
    assert orch.registry.models[BASE].state == "live"
    orch.record_model_error(model_ref(BASE))
    assert orch.registry.models[BASE].state == "disabled"
    assert orch.model_health({"model": model_ref(BASE)})["watchdog"] == "tripped"
    assert orch.registry.audit[-1]["actor"] == "system"
    assert orch.registry.audit[-1]["details"]["reason"] == "watchdog.repeated_errors"


def test_a_good_frame_resets_the_crash_count():
    orch = fresh()
    orch.record_model_error(model_ref(BASE))
    orch.record_model_error(model_ref(BASE))
    orch.record_observation(frame(0, [COW_A]))
    orch.record_model_error(model_ref(BASE))
    assert orch.registry.models[BASE].state == "live"


def test_nonsense_output_disables_the_model_and_is_not_stored():
    orch = fresh()
    crowd = frame(0, [([0.1, 0.1, 0.2, 0.2], "standing", "eating")] * 61)
    assert orch.record_observation(crowd) is False
    assert orch.registry.models[BASE].state == "disabled" and orch.observations == {}


def test_a_zero_area_box_and_an_undeclared_signal_trip_the_watchdog():
    orch = fresh()
    orch.record_observation(frame(0, [([0.3, 0.3, 0.3, 0.5], "standing", "eating")], CAND))
    assert orch.registry.models[CAND].state == "disabled"
    narrow = load_manifest("1.0.0") | {"name": "narrow", "capabilities": ["detection"]}
    orch.registry.register(narrow)
    orch.registry.transition(("narrow", "1.0.0"), "shadow", "t")
    orch.record_observation(frame(1, [COW_A], ("narrow", "1.0.0")))
    assert orch.registry.models[("narrow", "1.0.0")].state == "disabled"


def test_observations_of_unknown_or_disabled_models_are_ignored_and_bad_ones_rejected():
    orch = fresh()
    assert orch.record_observation(frame(0, [COW_A], ("nope", "1.0.0"))) is False
    with pytest.raises(RegistryError, match=r"observation.invalid"):
        orch.record_observation({"schema": "cow.observation.v1"})


def test_health_counters_and_drift():
    orch = build(frames=60)
    h = orch.model_health({"model": model_ref(CAND), "window_h": 24})
    c = h["counters"]
    assert c["frames"] == 60 and c["errors"] == 0 and 60 <= c["mean_latency_ms"] <= 110
    assert 0.8 <= c["mean_det_p"] <= 0.97 and c["drift_score"] < 0.05
    orch.rfid_present = 3
    assert (
        orch.model_health({"model": model_ref(BASE)})["counters"]["cow_count_vs_rfid_ratio"] == 1.0
    )


def test_replay_check_flags_output_outside_the_manifest():
    orch = fresh()
    orch.record_observation(frame(0, [COW_A], CAND))
    ok = orch.run_replay_check({"model": model_ref(CAND)})
    assert (ok["manifest_valid"], ok["contract_valid"], ok["clips_checked"]) == (True, True, 1)
    orch.observations[CAND].append(frame(1, [([0.3, 0.3, 0.2, 0.2], "standing", "eating")], CAND))
    bad = orch.run_replay_check({"model": model_ref(CAND)})
    assert bad["contract_valid"] is False and bad["failures"][0]["key"] == "replay.frame_failed"


# --- proposals ---


def proposal(orch, action="promote", model=CAND, **extra):
    return orch.create_proposal(
        {
            "action": action,
            "model": model_ref(model),
            "evidence": [{"type": "comparison", "id": "c1"}],
            **extra,
        }
    )


def test_only_approved_proposals_are_applied():
    orch = fresh()
    pid = int(proposal(orch)["proposal_id"])
    assert orch.apply_approved() == [] and orch.registry.models[CAND].state == "shadow"
    orch.decide(pid, True, "ann", "ok")
    (done,) = orch.apply_approved()
    assert done.status == "applied" and orch.registry.models[CAND].state == "live"
    assert orch.registry.models[BASE].state == "retired"
    assert orch.apply_approved() == []  # nothing is applied twice


def test_rejected_proposals_change_nothing():
    orch = fresh()
    pid = int(proposal(orch)["proposal_id"])
    orch.decide(pid, False, "ann")
    assert orch.apply_approved() == [] and orch.registry.models[CAND].state == "shadow"
    with pytest.raises(RegistryError, match=r"proposal.already_decided"):
        orch.decide(pid, True, "bob")


def test_a_proposal_that_cannot_be_applied_is_refused_up_front():
    orch = fresh()
    with pytest.raises(RegistryError, match=r"rollback.not_live"):
        proposal(orch, "rollback", CAND)
    with pytest.raises(RegistryError, match=r"model.unknown"):
        proposal(orch, "disable", ("ghost", "1"))
    assert orch.proposals == {} and orch.registry.models[CAND].state == "shadow"


def test_a_proposal_that_went_stale_before_approval_fails_and_is_audited():
    orch = fresh()
    pid = int(proposal(orch, "promote", CAND)["proposal_id"])
    orch.registry.transition(CAND, "disabled", "t")  # something changed meanwhile
    orch.decide(pid, True, "ann")
    (done,) = orch.apply_approved()
    assert (done.status, done.error) == ("failed", "model.bad_transition")
    assert orch.registry.audit[-1]["action"] == "proposal.failed"


def test_the_whole_flow_on_the_demo_models():
    from barn_orchestrator.demo import run

    out = run()
    assert out["applied"] == [{"id": 1, "status": "applied"}]
    states = {m["model"]["version"]: m["state"] for m in out["models"]}
    assert states == {"1.0.0": "retired", "1.1.0": "live"}
    assert any("proposal.applied" in line for line in out["audit"])


# --- tool API ---


TOKEN = "t0ken"


def call(app, method, tool, params=None, token=TOKEN, path=None):
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path or f"/tools/{tool}",
        "wsgi.input": io.BytesIO(b""),
        "QUERY_STRING": "",
        "CONTENT_LENGTH": "0",
    }
    if token is not None:
        environ["HTTP_X_AGENT_TOKEN"] = token
    if method == "GET":
        environ["QUERY_STRING"] = urlencode(
            {
                k: str(v).lower() if isinstance(v, bool) else str(v)
                for k, v in (params or {}).items()
            }
        )
    else:
        body = json.dumps(params or {}).encode() if not isinstance(params, bytes) else params
        environ.update({"wsgi.input": io.BytesIO(body), "CONTENT_LENGTH": str(len(body))})
    seen = {}

    def start(status, headers):
        seen["status"] = int(status.split()[0])

    body = b"".join(app(environ, start))
    return seen["status"], json.loads(body)


def result_validator(tool):
    schema = load_schema("tools")
    entry = next(t for t in schema["x-tools"] if t["name"] == tool)
    ref = entry["result"].removeprefix("#/$defs/")
    return Draft202012Validator(
        {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": f"#/$defs/{ref}"},
        format_checker=FormatChecker(),
    )


@pytest.fixture
def app():
    return make_app(build(frames=30), {TOKEN: "model_ops", "other": "herd_insights"})


def test_every_tool_response_validates_against_its_result_schema(app):
    ref = {"baseline": model_ref(BASE), "candidate": model_ref(CAND), "window": WINDOW}
    cases = [
        ("GET", "list_models", {}),
        ("GET", "model_health", {"model": model_ref(CAND), "window_h": 12}),
        ("POST", "compare_models", ref),
        ("POST", "run_replay_check", {"model": model_ref(CAND), "max_clips": 5}),
        (
            "POST",
            "create_proposal",
            {
                "action": "promote",
                "model": model_ref(CAND),
                "evidence": [{"type": "comparison", "id": "c1"}],
                "rationale": {"key": "k", "params": {}},
            },
        ),
    ]
    for method, tool, params in cases:
        status, body = call(app, method, tool, params)
        assert status == 200, (tool, body)
        problems = [e.message for e in result_validator(tool).iter_errors(body)]
        assert problems == [], (tool, problems)


def test_token_and_allowlist_are_enforced(app):
    assert call(app, "GET", "list_models", token=None)[0] == 401
    assert call(app, "GET", "list_models", token="wrong")[0] == 401
    status, body = call(app, "GET", "list_models", token="other")
    assert (status, body["key"]) == (403, "tool.not_allowed")  # herd_insights may not call it
    assert call(app, "GET", "nope")[0] == 404
    assert call(app, "POST", "list_models")[0] == 405


def test_bad_params_are_rejected_with_a_message_key(app):
    status, body = call(
        app,
        "POST",
        "create_proposal",
        {"action": "explode", "model": model_ref(CAND), "evidence": []},
    )
    assert (status, body["key"]) == (422, "tool.invalid_params")
    assert call(app, "POST", "compare_models", b"{not json")[0] == 422


def test_unknown_model_is_404_and_a_refused_change_is_409(app):
    assert (
        call(app, "GET", "model_health", {"model": {"name": "ghost", "version": "1.0.0"}})[0] == 404
    )
    status, body = call(
        app,
        "POST",
        "create_proposal",
        {
            "action": "rollback",
            "model": model_ref(CAND),
            "evidence": [{"type": "comparison", "id": "c"}],
        },
    )
    assert (status, body["key"]) == (409, "rollback.not_live")


def test_an_approved_proposal_made_through_the_api_is_applied():
    orch = build(frames=10)
    app = make_app(orch, {TOKEN: "model_ops"})
    status, body = call(
        app,
        "POST",
        "create_proposal",
        {
            "action": "promote",
            "model": model_ref(CAND),
            "evidence": [{"type": "comparison", "id": "c"}],
        },
    )
    assert status == 200
    orch.decide(int(body["proposal_id"]), True, "ann")
    orch.apply_approved()
    live = [
        m["model"]["version"]
        for m in call(app, "GET", "list_models")[1]["models"]
        if m["state"] == "live"
    ]
    assert live == ["1.1.0"]


def test_the_model_ops_agents_client_query_format_is_understood(app):
    # the agents' tool client sends a nested object as a Python dict repr in the query string
    environ = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": "/tools/model_health",
        "wsgi.input": io.BytesIO(b""),
        "HTTP_X_AGENT_TOKEN": TOKEN,
        "QUERY_STRING": urlencode({"model": str(model_ref(CAND)), "window_h": "24"}),
    }
    seen = {}
    body = b"".join(app(environ, lambda s, h: seen.update(status=s)))
    assert seen["status"].startswith("200") and json.loads(body)["model"] == model_ref(CAND)


def test_observation_fixture_helper_is_deterministic():
    import random

    m = load_manifest("1.0.0")
    a = observation(m, 0, NOW, random.Random(1), shadow=False, noisy=False)
    b = observation(copy.deepcopy(m), 0, NOW, random.Random(1), shadow=False, noisy=False)
    assert a == b
