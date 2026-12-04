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

- [ ] Replaying the same messages twice produces no duplicate rows.
- [ ] Invalid messages are rejected, counted and logged, never written.
- [ ] A tag read at reader R binds to a track only when exactly one track is inside R's ROI within ±2 s; otherwise `id_method = 'unresolved'`.
- [ ] Three missed heartbeats (or a last-will) open a `data_gap`; the next heartbeat closes it.
- [ ] Body temperature outside 35–42 °C is stored with `plausible = false`.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) Subscribe to the v1 wildcards; validate with `barn_contracts.validate`; dead-letter counter
- [ ] (Must) Idempotent inserts (`ON CONFLICT DO NOTHING`) for every time-series table
- [ ] (Must) Tag-to-cow resolution via `cfg_v_tag_cow` (validity dates); unknown tags stored with `cow_id` null
- [ ] (Must) Identity binding rule (brief 3.3) writing `cow_id`, `id_method`, `id_confidence` on `track_obs`
- [ ] (Must) Heartbeat / last-will tracking and `data_gap` open/close
- [ ] (Must) Late data accepted by event time; device clock skew flagged over a few seconds
- [ ] (Must) Shadow observations stored with `shadow = true`
- [ ] (Should) Wearable-to-cow mapping via `cfg_v_device_cow`; plausibility flags
- [ ] (Should) Publish own `system.health.v1` (`ingest`) with lag and reject counters
- [ ] (Should) Confidence decay with time since binding and occlusion
- [ ] (Cut) Visual re-identification extending bindings (pilot, after accuracy is proven)

## Standalone dev mode

Unit tests replay `contracts/examples` and `barn_testkit.streams` through `FakeBroker` into a repository interface faked in memory. DB tests (`TEST_DATABASE_URL`) use `barn_testkit.db.migrated_database`. Only Mosquitto and Postgres are needed for a manual run.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=ingest` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=ingest` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Skeleton only: no business logic yet.
