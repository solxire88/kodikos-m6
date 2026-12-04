# fixtures

Committed test data for this module. Simulated only (`source: sim`), no real farm or personal data.

| File | What | How it was made |
| --- | --- | --- |
| `sim-demo-milking-6min.jsonl.gz` | 998 messages: 6 minutes over the morning milking (8 gate passes, feed-fence reads, frames, heartbeats, a camera fault), ending with the simulator's shutdown last-wills | `barnsim run --scenario demo --mode live --anchor 2026-12-04T04:00:00Z --duration 6m --no-wait --dry-run FILE` then `gzip -9` |

Replay it: `uv run barn-ingest --replay fixtures/sim-demo-milking-6min.jsonl.gz --dry-run`.
