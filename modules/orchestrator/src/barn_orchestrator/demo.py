"""Demo and fixtures: two simulated model versions, a shadow run and the approval flow.

Everything here is simulated (`source: sim`). The shadow version misses a few cows and flips a
few postures, so the comparison shows a high but not perfect agreement.
"""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from barn_orchestrator.registry import RegistryError
from barn_orchestrator.service import Orchestrator, model_ref

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
END = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
COWS = (
    ([0.10, 0.10, 0.25, 0.35], "standing", "eating"),
    ([0.40, 0.55, 0.65, 0.75], "lying", "none"),
    ([0.70, 0.20, 0.85, 0.45], "standing", "walking"),
)


def load_manifest(version: str) -> dict[str, Any]:
    return json.loads((FIXTURES / "models" / f"cow-behaviour-{version}.json").read_text("utf-8"))


def observation(
    manifest: dict[str, Any],
    seq: int,
    ts: datetime,
    rng: random.Random,
    *,
    shadow: bool,
    noisy: bool,
) -> dict[str, Any]:
    """One simulated frame. `noisy` is the candidate: it misses and flips more."""
    tracks = []
    for n, (bbox, posture, behaviour) in enumerate(COWS):
        if noisy and rng.random() < 0.03:
            continue  # missed cow
        if noisy and posture != "unknown" and rng.random() < 0.04:
            posture = "standing" if posture == "lying" else "lying"
        tracks.append(
            {
                "track_id": n + 1,
                "bbox": bbox,
                "det_p": round(rng.uniform(0.8, 0.97), 3),
                "posture": {"label": posture, "p": 0.9},
                "behaviour": {"label": behaviour, "p": 0.85},
            }
        )
    return {
        "schema": "cow.observation.v1",
        "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "site_id": "site-dev",
        "source": "sim",
        "cam_id": "cam1",
        "frame_seq": seq,
        "model": model_ref((manifest["name"], manifest["version"])),
        "shadow": shadow,
        "latency_ms": rng.randint(60, 110),
        "tracks": tracks,
    }


def build(frames: int = 120, seed: int = 1) -> Orchestrator:
    """An orchestrator with 1.0.0 live, 1.1.0 in shadow and `frames` frames from each."""
    orch = Orchestrator(clock=lambda: END)
    base, cand = load_manifest("1.0.0"), load_manifest("1.1.0")
    for m in (base, cand):
        orch.registry.register(m)
        orch.registry.transition((m["name"], m["version"]), "shadow", "system")
    orch.registry.apply("promote", (base["name"], base["version"]), {}, "system")
    rng = random.Random(seed)
    for seq in range(frames):
        ts = END - timedelta(seconds=(frames - seq) * 30)
        for manifest, shadow in ((base, False), (cand, True)):
            if not orch.record_observation(
                observation(manifest, seq, ts, rng, shadow=shadow, noisy=shadow)
            ):
                raise RegistryError("demo.refused", f"{manifest['version']} frame {seq}")
    return orch


def run() -> dict[str, Any]:
    """Compare, propose, approve, apply. Returns what each step produced."""
    orch = build()
    base, cand = model_ref(("cow-behaviour", "1.0.0")), model_ref(("cow-behaviour", "1.1.0"))
    window = {"from": "2026-12-04T00:00:00Z", "to": "2026-12-04T12:00:00Z"}
    comparison = orch.compare_models({"baseline": base, "candidate": cand, "window": window})
    health = orch.model_health({"model": cand})
    replay = orch.run_replay_check({"model": cand})
    created = orch.create_proposal(
        {
            "action": "promote",
            "model": cand,
            "evidence": [comparison["source"], health["source"]],
            "rationale": {"key": "agent.model_ops.rationale.agreement_ok", "params": {}},
        }
    )
    orch.decide(int(created["proposal_id"]), True, "demo-user", "looks fine")
    applied = orch.apply_approved()
    return {
        "comparison": comparison,
        "candidate_health": health,
        "replay": replay,
        "proposal": created,
        "applied": [{"id": p.id, "status": p.status} for p in applied],
        "models": orch.list_models()["models"],
        "audit": [f"{a['actor']} {a['action']} {a['entity_id']}" for a in orch.registry.audit],
    }
