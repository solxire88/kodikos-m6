# simulator — spec

Traces to `docs/brief/00-brief.md`: §3.2 (simulated data), §3.3 (identity sources), §4.4 (failures to inject), §5 demo script, §7.1 M1/M6.

## Purpose

`barnsim`: seeded herd and records generator that publishes to the same MQTT topics as real devices, with rhythms, latent states, faults, a 30-day backfill, live and scripted demo modes, and ground truth.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Must | Simulator with 30-day backfill, live mode and scripted demo mode, with SIMULATED banner |
| Should | Simulated wearable panel (temperature, rumination, activity) |
| Must | Records import from CSV (cows, tags, insemination, calving, treatments) |

## Acceptance criteria

- [ ] Same seed + scenario ⇒ identical message stream (deterministic).
- [ ] Every message validates against its schema and has `source: sim`.
- [ ] 30-day backfill for 40 cows completes in under 5 minutes against a local broker.
- [ ] Scripted demo mode fires the five demo events at known minutes (heat, illness, lameness, camera dead, reader dead).
- [ ] Dry-run mode writes JSON lines to a file with no broker.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) Herd generator: 40 cows, records (age, parity, DIM, last insemination, expected calving, treatments), per-cow baselines
- [ ] (Must) Herd seed export as CSV matching `POST /imports/records` columns
- [ ] (Must) Rhythms: milking times, fresh-feed peaks, night lying; weather / THI stress days
- [ ] (Must) Latent states with onset and duration: healthy, in heat, lame, fever/mastitis, calving soon
- [ ] (Must) RFID reads at feed fence and gate; observations for tracks in the camera zone
- [ ] (Must) Fault injection: missed/duplicate reads, wearable dropout, dead camera, clock drift, ID switches
- [ ] (Must) Backfill 30 days, then live in real time; scripted demo mode
- [ ] (Must) Ground truth on `barn/{site}/sim/truth/v1`; heartbeats and last-will per simulated device
- [ ] (Must) Dry-run mode: JSON lines to a file
- [ ] (Should) Simulated wearable (temperature, rumination, activity) on the device topics
- [ ] (Should) Scenario YAML schema documented in this module
- [ ] (Cut) Physics-level movement / trajectories

## Standalone dev mode

No broker needed: `uv run barn-simulator --dry-run out.jsonl` (to build). With a broker: `docker compose up -d mosquitto` only. Tests use `barn_testkit.mqtt.FakeBroker` and validate every message with `barn_contracts.validate`.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=simulator` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=simulator` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Skeleton only: no business logic yet.
