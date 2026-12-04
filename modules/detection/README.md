# detection

![maturity](https://img.shields.io/badge/maturity-skeleton-lightgrey)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

Features, personal baselines, herd correction, rules (heat, illness, lameness, calving watch), alert lifecycle with dedup, hysteresis, cool-down, daily budget and coverage gating.

| | |
| --- | --- |
| Brief | §3.4 (version 0 detection), §4.3 (coverage), §4.4 (outage must not look like a sick cow), §5 |
| Wave | 1 |
| Owns | `modules/detection/`, rule config file, private `det_*` tables |
| Consumes | time-series tables, records, `alert_suppression`, `alert_feedback`, `data_gap`, `cfg_v_signal_binding` |
| Produces | `cow_feature_1min` rows, `alert` rows (→ `NOTIFY alert_changed`) |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
make -C modules/detection install    # uv sync
make -C modules/detection run        # starts, logs version, exits (skeleton)
make test MODULE=detection           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
