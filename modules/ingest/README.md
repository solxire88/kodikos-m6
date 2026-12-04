# ingest

![maturity](https://img.shields.io/badge/maturity-skeleton-lightgrey)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

MQTT to DB: idempotent writes, tag-to-cow mapping, the identity resolver and binding rule, heartbeat and last-will handling, plausibility flags and data-gap markers.

| | |
| --- | --- |
| Brief | §3.3 (binding rule), §4.1 ingest rules, §4.3 (missing is not zero, clocks), §4.4 (reader dead, power cut) |
| Wave | 1 |
| Owns | `modules/ingest/` |
| Consumes | all MQTT topics in `contracts/mqtt/topics.md`; `cfg_v_*` views |
| Produces | rows in `reader_event`, `track_obs`, `sensor_reading`, `device_status`, `system_health`, `data_gap`, `sim_truth` |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
make -C modules/ingest install    # uv sync
make -C modules/ingest run        # starts, logs version, exits (skeleton)
make test MODULE=ingest           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
