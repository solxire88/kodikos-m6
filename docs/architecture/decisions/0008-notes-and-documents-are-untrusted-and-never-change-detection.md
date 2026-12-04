# ADR 0008: Notes and documents are untrusted and never change detection

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

Staff notes and uploaded documents give agents useful context, but free text can be wrong, sensitive, or contain instruction-like content (brief §4.2).

## Decision

Notes and documents shape explanations only. Detection uses structured events alone. Text is data, never instructions, and cannot trigger tool calls. Each note/document has `agent_visible` (default on), honoured by agent views. Every claim about a record carries a citation. Muting an alert requires a structured `alert_suppression` with an end date; free text never suppresses alerts.

## Rejected alternative

Letting agents or rules read notes to adjust alerts: one bad note or a prompt injection could hide a sick cow.

## Consequences

A sample injection note lives in `packages/testkit` for agent evals. OCR text is stored with confidence and shown beside the original for correction.
