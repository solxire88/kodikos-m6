# ADR 0006: Identity binding rule and the unresolved state

Status: accepted · Date: 2026-12-04 · Source: `docs/brief/00-brief.md`

## Context

Tag readers identify a cow only within antenna range; in a crowded alley the camera cannot tell which tracked cow a read belongs to (brief §3.3).

## Decision

On a tag read at reader R at time t, candidates are tracks inside R's ROI within about 2 s. Exactly one ⇒ bind (`id_method = rfid_bound`); several ⇒ `unresolved`. Every observation stores `cow_id`, `id_method`, `id_confidence` (decaying). Features use only high-confidence rows; unresolved time is reported as unattributed, never guessed.

## Rejected alternative

Continuous per-cow tracking across the barn from one dome camera: not credible. Nearest-track guessing: silently gives the wrong cow the alert.

## Consequences

Per-cow signals come mainly from the feed-fence reader, records and wearables; vision gives zone and herd evidence. Showing "unresolved" in the UI is a credibility win. RFID-bound crops are logged to train re-ID later.
