"""Model Ops: compare a candidate model version with the live one and propose what to do.

The agent only reads (list, health, replay check, compare) and proposes (`create_proposal`).
A person approves in the web approval queue, and a service applies it. No LLM is involved:
the report and the rationale are message keys filled with numbers the tools returned, so they
cannot contain an invented number. The decision rules below are fixed and written down here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from barn_agents.messages import catalog, message
from barn_agents.postcheck import fmt
from barn_agents.runlog import RunLog, RunRecord
from barn_agents.tools import ToolClient, ToolError

log = logging.getLogger("barn_agents")

AGENT = "model_ops"
WINDOW_H = 24
MIN_AGREEMENT = 0.90  # every compared signal must agree at least this much to promote
MAX_ERROR_RATE = 0.02  # candidate errors / frames above this blocks a promotion
CANDIDATE_STATES = ("shadow", "canary")


@dataclass
class Report:
    """What the agent looked at, what it concluded and the proposal it opened, if any."""

    outcome: str  # proposed | no_change | no_candidate
    baseline: dict[str, str] | None
    candidate: dict[str, str] | None
    paragraphs: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    proposal: dict[str, Any] | None = None  # {"proposal_id", "action"}
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "baseline": self.baseline,
            "candidate": self.candidate,
            "proposal": self.proposal,
            "paragraphs": self.paragraphs,
            "citations": self.citations,
        }


def _label(ref: dict[str, str]) -> str:
    return f"{ref['name']} {ref['version']}"


def _model_source(ref: dict[str, str]) -> dict[str, str]:
    return {"type": "model", "id": f"{ref['name']}:{ref['version']}"}


def _signal_label(name: str) -> dict[str, Any] | str:
    key = f"agent.signal.{name}"
    return message(key) if key in catalog("en") else name


def _unique(refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in refs:
        if r not in out:
            out.append(r)
    return out


def pick_pair(models: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The live model and a shadow or canary version of the same model; None if there is none."""
    for live in (m for m in models if m["state"] == "live"):
        for cand in models:
            if (
                cand["state"] in CANDIDATE_STATES
                and cand["model"]["name"] == live["model"]["name"]
                and cand["model"]["version"] != live["model"]["version"]
            ):
                return live, cand
    return None


def _health(tools: ToolClient, model: dict[str, str]) -> dict[str, Any] | None:
    try:
        return tools.call("model_health", {"model": model, "window_h": WINDOW_H})
    except ToolError as err:
        log.warning("model_health unavailable for %s: %s", _label(model), err.key)
        return None


def _replay(tools: ToolClient, model: dict[str, str]) -> dict[str, Any] | None:
    try:
        return tools.call("run_replay_check", {"model": model})
    except ToolError as err:
        log.warning("replay check unavailable for %s: %s", _label(model), err.key)
        return None


def _error_rate(health: dict[str, Any] | None) -> float | None:
    counters = (health or {}).get("counters", {})
    frames = counters.get("frames")
    if not frames or "errors" not in counters:
        return None
    return counters["errors"] / frames


@dataclass
class Decision:
    action: str | None  # promote | disable | None (no proposal)
    reasons: list[str]  # message-key suffixes, under agent.model_ops.reason.*
    rationale: dict[str, Any] | None = None


def decide(
    candidate: dict[str, str],
    baseline: dict[str, str],
    comparison: dict[str, Any],
    cand_health: dict[str, Any] | None,
    base_health: dict[str, Any] | None,
    replay: dict[str, Any] | None,
) -> Decision:
    """Fixed rules, first match wins. Missing health or replay data blocks a promotion."""
    names = {"candidate": _label(candidate), "baseline": _label(baseline)}
    if replay is not None and (
        not replay["manifest_valid"] or not replay["contract_valid"] or replay.get("failures")
    ):
        return Decision(
            "disable",
            ["replay_failed"],
            message("agent.model_ops.rationale.replay_failed", **names),
        )
    if (cand_health or {}).get("watchdog") == "tripped":
        return Decision(
            "disable",
            ["candidate_watchdog"],
            message("agent.model_ops.rationale.candidate_watchdog", **names),
        )

    blockers: list[str] = []
    per_signal = comparison["per_signal"]
    worst = min((s["agreement"] for s in per_signal), default=None)
    if worst is None:
        blockers.append("no_signals")
    elif worst < MIN_AGREEMENT:
        blockers.append("low_agreement")
    rate = _error_rate(cand_health)
    if rate is None:
        blockers.append("no_health")
    elif rate > MAX_ERROR_RATE:
        blockers.append("high_errors")
    if replay is None:
        blockers.append("no_replay")
    if blockers:
        return Decision(None, blockers)

    assert worst is not None  # blockers would hold "no_signals" otherwise
    if (base_health or {}).get("watchdog") == "tripped":
        return Decision(
            "promote",
            ["baseline_watchdog"],
            message("agent.model_ops.rationale.baseline_watchdog", **names, agreement=fmt(worst)),
        )
    return Decision(
        "promote",
        ["agreement_ok"],
        message("agent.model_ops.rationale.agreement_ok", **names, agreement=fmt(worst)),
    )


def compare_and_propose(
    tools: ToolClient,
    runlog: RunLog,
    *,
    now: datetime | None = None,
    trigger: str = "schedule",
) -> Report:
    """Compare the live model with its shadow/canary version, then open at most one proposal."""
    now = now or datetime.now(UTC)
    run = RunRecord(
        agent=AGENT, trigger=trigger, locale=None, llm_model=None, input={"task": "compare_models"}
    )

    def finish() -> None:
        run.tool_calls = [c.to_dict() for c in tools.calls]
        run.finished_at = datetime.now(UTC)
        runlog.record(run)

    try:
        report = _run(tools, now)
    except ToolError as err:
        run.status, run.error = "failed", err.key
        finish()
        raise
    run.status, run.output, run.citations = "ok", report.to_dict(), report.citations
    finish()
    return report


def _run(tools: ToolClient, now: datetime) -> Report:
    models = tools.call("list_models")["models"]
    pair = pick_pair(models)
    if pair is None:
        return Report(
            outcome="no_candidate",
            baseline=None,
            candidate=None,
            paragraphs=[{"message": message("agent.model_ops.no_candidate"), "citations": []}],
            citations=[],
        )
    live, cand = pair
    baseline, candidate = live["model"], cand["model"]
    comparison = tools.call(
        "compare_models",
        {
            "baseline": baseline,
            "candidate": candidate,
            "window": {
                "from": (now - timedelta(hours=WINDOW_H)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "to": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        },
    )
    cand_health, base_health = _health(tools, candidate), _health(tools, baseline)
    replay = _replay(tools, candidate)
    decision = decide(candidate, baseline, comparison, cand_health, base_health, replay)

    cmp_source = comparison.get("source") or {
        "type": "comparison",
        "id": comparison["comparison_id"],
    }
    evidence = _unique(
        [
            cmp_source,
            cand.get("source") or _model_source(candidate),
            *[r["source"] for r in (cand_health, base_health, replay) if r and r.get("source")],
        ]
    )

    paragraphs: list[dict[str, Any]] = [
        {
            "message": message(
                "agent.model_ops.headline", candidate=_label(candidate), baseline=_label(baseline)
            ),
            "citations": [cmp_source],
        }
    ]
    for s in comparison["per_signal"]:
        paragraphs.append(
            {
                "message": message(
                    "agent.model_ops.signal",
                    signal=_signal_label(s["signal"]),
                    agreement=fmt(s["agreement"]),
                    frames=fmt(s["n_frames"]) if "n_frames" in s else "?",
                ),
                "citations": [cmp_source],
            }
        )
    for reason in decision.reasons:
        paragraphs.append(
            {"message": message(f"agent.model_ops.reason.{reason}"), "citations": evidence}
        )

    proposal = None
    if decision.action is not None:
        created = tools.call(
            "create_proposal",
            {
                "action": decision.action,
                "model": candidate,
                "evidence": evidence,
                "rationale": decision.rationale,
            },
        )
        proposal = {"proposal_id": created["proposal_id"], "action": decision.action}
        paragraphs.append(
            {
                "message": message(
                    f"agent.model_ops.proposed.{decision.action}", candidate=_label(candidate)
                ),
                "citations": evidence,
            }
        )
    else:
        paragraphs.append({"message": message("agent.model_ops.no_change"), "citations": evidence})

    return Report(
        outcome="proposed" if proposal else "no_change",
        baseline=baseline,
        candidate=candidate,
        paragraphs=paragraphs,
        citations=evidence,
        proposal=proposal,
        reasons=decision.reasons,
    )
