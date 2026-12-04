# ingest — spec

Traces to `docs/brief/00-brief.md`: §3.3 (binding rule), §4.1 ingest rules, §4.3 (missing is not zero, clocks), §4.4 (reader dead, power cut).

## Purpose

MQTT to DB: idempotent writes, tag-to-cow mapping, the identity resolver and binding rule, heartbeat and last-will handling, plausibility flags and data-gap markers.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Must | RFID events resolved to cows through a tag table, with an explicit "unresolved" state |
| Must | System status page and data-gap banners (camera, reader, wearable, model, disk) |

## Acceptance criteria

- [x] Replaying the same messages twice produces no duplicate rows.
- [x] Invalid messages are rejected, counted and logged, never written.
- [x] A tag read at reader R binds to a track only when exactly one track is inside R's ROI within ±2 s; otherwise `id_method = 'unresolved'`.
- [x] Three missed heartbeats (or a last-will) open a `data_gap`; the next heartbeat closes it.
- [x] Body temperature outside 35–42 °C is stored with `plausible = false`.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [x] (Must) Subscribe to the v1 wildcards; validate with `barn_contracts.validate`; dead-letter counter — `mqtt_runner.py`, `validation.py`
- [x] (Must) Idempotent inserts (`ON CONFLICT DO NOTHING`) for every time-series table — `repository.py` (sim_truth: in-memory filter, see gaps)
- [x] (Must) Tag-to-cow resolution via `cfg_v_tag_cow` (validity dates); unknown tags stored with `cow_id` null — `identity.py`
- [x] (Must) Identity binding rule (brief 3.3) writing `cow_id`, `id_method`, `id_confidence` on `track_obs` — `binding.py`
- [x] (Must) Heartbeat / last-will tracking and `data_gap` open/close — `monitor.py`
- [x] (Must) Late data accepted by event time; device clock skew flagged over a few seconds — `pipeline.py`, `monitor.py`
- [x] (Must) Shadow observations stored with `shadow = true`
- [x] (Should) Wearable-to-cow mapping via `cfg_v_device_cow`; plausibility flags — `identity.py`, `plausibility.py`
- [x] (Should) Publish own `system.health.v1` (`ingest`) with lag and reject counters — `Ingestor.health()`
- [x] (Should) Confidence decay with time since binding and occlusion — time decay only; occlusion not modelled yet
- [ ] (Cut) Visual re-identification extending bindings (pilot, after accuracy is proven)

## Standalone dev mode

Unit tests replay `contracts/examples` and `barn_testkit.streams` through `FakeBroker` into a repository interface faked in memory. DB tests (`TEST_DATABASE_URL`) use `barn_testkit.db.migrated_database`. Only Mosquitto and Postgres are needed for a manual run.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=ingest` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [x] `make test MODULE=ingest` and `make lint` green
- [x] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [x] README (maturity badge) and this SPEC (task checklist) updated
- [x] Fixtures committed under `fixtures/`
- [x] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [x] Known gaps listed below

### Known gaps

- **Backfill over MQTT drops data** with the current broker config (20 in flight, 10 000 queued per client): use `--replay` (the compose demo does), or raise `max_inflight_messages` in `modules/infra/mosquitto/mosquitto.conf` (infra owner).
- **Gaps opened by another process** (a replay, a second writer) are picked up every `DIRECTORY_REFRESH_S` (60 s) and closed by the next healthy heartbeat. Before, only gaps open at startup were known, so the live process never closed them.
- **`sim_truth` has no unique key** in the DB contract and `barn_ingest` may not read it, so redelivery is filtered in memory only; a restart during redelivery can store a repeat. A contract PR could add a unique key.
- **Crash window:** a `kill -9` loses up to `HOLD_S` (5 s) of camera frames held for the binding window; all other messages are at-least-once.
- **Frames more than `HOLD_S − BIND_WINDOW_S` (3 s) before a read** are already written when the read binds their track, so they stay unresolved.
- **Clock skew** is flagged from `clock_skew_ms` in heartbeats and from messages dated ahead of arrival (live). A clock running behind cannot be told apart from late data, and replays have no arrival time to compare.
- **Identity confidence** decays with time only; occlusion is not used yet.
- **Replay does not infer silence** by default (`--judge-silence` to enable): the simulator backfill sends status changes, not heartbeats.
- **Gap reason keys** (`gap.reason.*`) need English and Arabic strings in `modules/web` (only `gap.reason.unknown` exists today).
- The simulator sends its start announcement and first heartbeat with the same `ts`; ingest stores one, by design.
