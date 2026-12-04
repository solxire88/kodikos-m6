# simulator

![maturity](https://img.shields.io/badge/maturity-skeleton-lightgrey)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

`barnsim`: seeded herd and records generator that publishes to the same MQTT topics as real devices, with rhythms, latent states, faults, a 30-day backfill, live and scripted demo modes, and ground truth.

| | |
| --- | --- |
| Brief | §3.2 (simulated data), §3.3 (identity sources), §4.4 (failures to inject), §5 demo script, §7.1 M1/M6 |
| Wave | 1 |
| Owns | `modules/simulator/`, scenario YAML files, herd seed CSVs |
| Consumes | MQTT broker only |
| Produces | `cow.observation.v1`, `reader.event.v1`, `sensor.reading.v1`, `device.status.v1`, `system.health.v1`, `sim.truth.v1`; herd and records CSV for import |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
make -C modules/simulator install    # uv sync
make -C modules/simulator run        # starts, logs version, exits (skeleton)
make test MODULE=simulator           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
