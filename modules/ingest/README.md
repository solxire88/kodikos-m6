# ingest

![maturity](https://img.shields.io/badge/maturity-ready%20for%20integration-blue)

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
make -C modules/ingest install
make test MODULE=ingest                       # unit + contract tests, no services needed
TEST_DATABASE_URL=postgres://barn:change-me@localhost:5432/postgres make test MODULE=ingest
                                              # + real-DB tests, writing as barn_ingest

# Replay a recording (simulator --dry-run output, .jsonl or .jsonl.gz)
uv run barn-ingest --replay fixtures/sim-demo-milking-6min.jsonl.gz --dry-run
DATABASE_URL=... uv run barn-ingest --replay backfill.jsonl     # into Postgres

# Live: subscribe to the broker (MQTT_* and DATABASE_URL, see .env.example)
make -C modules/ingest run
```

Only Mosquitto and Postgres are needed for a live run.

## How it works

| Piece | File | What it does |
| --- | --- | --- |
| Validation | `validation.py` | Topic shape, schema named by the topic, site, topic ID = payload ID, then the schema. Pydantic strict for the three high-volume schemas (~4 µs), JSON Schema for the rest. Rejects are counted by reason and logged, never written. |
| Identity | `identity.py` | Tag → cow (`cfg_v_tag_cow`) and wearable → cow (`cfg_v_device_cow`) at the event time, honouring validity dates. Unknown tags are stored with `cow_id` null. Refreshed every minute. |
| Binding rule | `binding.py` | Brief 3.3. A read at reader R binds the tag's cow to a track only when exactly one track of R's camera has its bbox centre inside R's zone ROI within ±2 s. Frames wait `HOLD_S` (5 s) so a slightly later read can still label them. Bound tracks keep their cow; `id_confidence` halves every 5 min from the read. Everything else is `unresolved`, confidence 0. |
| Gaps | `monitor.py` | Last-will or `offline` opens a `data_gap`; nothing arriving for 3 heartbeat intervals opens one from the last heartbeat; the next heartbeat closes it. Component `down` on `system.health` opens one too. Open gaps are reloaded on start. Reason keys: `gap.reason.last_will`, `gap.reason.device_offline`, `gap.reason.device_silent`, `gap.reason.component_down`. |
| Plausibility | `plausibility.py` | Body temperature outside 35–42 °C and other impossible values are stored with `plausible = false`. |
| Writes | `repository.py` | One `INSERT … SELECT FROM unnest(…) ON CONFLICT DO NOTHING` per table per flush. Redelivery never duplicates. Bad rows are isolated and counted (`db_rejected`); a lost database keeps the batch and retries. |
| Live | `mqtt_runner.py` | Persistent session, manual acks after the commit (at-least-once). Publishes its own `system.health.v1` (`ingest`) every 30 s: mqtt, db, lag, rejects, clock skew, binding counters. |

## Measured (local, Docker Postgres)

- 30-day demo backfill (703 k messages) through `--replay`: 128 s, exactly the expected unique rows (584 693 reads, 469 181 readings), 555 injected duplicate reads dropped, gaps equal to the injected reader and wearable faults.
- Live over Mosquitto: about 1.2 k msg/s; a real barn sends well under 50 msg/s.
- `kill -9` mid-stream and restart: nothing lost or duplicated except up to `HOLD_S` of camera frames.
- Gate binding on simulator data: every bound track went to the right cow; reads during a camera outage stay unresolved.

**Backfill goes through `--replay`, not MQTT.** Mosquitto (`modules/infra`) allows 20 unacked messages per client and queues at most 10 000. A simulator backfill published at full speed (~4.4 k msg/s) overflows that queue, and the broker drops messages ("Outgoing messages are being dropped"). Use `barnsim run --mode backfill --dry-run FILE` then `barn-ingest --replay FILE`, or raise `max_inflight_messages` in the broker config.
