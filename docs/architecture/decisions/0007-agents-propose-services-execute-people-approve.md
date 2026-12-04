# ADR 0007: Agents propose, services execute, people approve

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

We want LLM agents to manage models, write briefings and explain alerts, but a hallucination must never raise, hide or change an alert (brief §3.5).

## Decision

Agents sit beside the system. They use scoped, parameterised, read-only tools (`contracts/agent-tools`) and DB views; they can only create proposals or record drafts, which a person approves in the UI, after which a deterministic service applies them. A post-check rejects numbers and cow IDs absent from tool output. Every run is logged. If the LLM is down, templates replace briefings and nothing else changes.

## Rejected alternative

Agents that act alone or sit in the alert path. Free-form agent chat (AutoGen/CrewAI style): hard to bound and audit. A cloud LLM as a core dependency: breaks offline operation.

## Consequences

Ingest, identity, detection and alerting stay ordinary code. The orchestrator is deterministic and has its own watchdog. Agents run asynchronously on a CPU host; interactive chat needs a GPU.
