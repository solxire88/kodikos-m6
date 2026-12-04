# fixtures

Committed test data for this module. Simulated only (`source: sim`), no real farm or personal data.

- `alert-evidence.json`: an `EvidenceItem[]` as detection writes it into `alert.evidence.items` (checked against the OpenAPI model in `tests/contract`).

Unit tests build their herds in `tests/helpers.py` (synthetic windows with a daily rhythm). The end-to-end check against the simulator's demo scenario is described in the README and is not committed (the backfill is 240 MB).
