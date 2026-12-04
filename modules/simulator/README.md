# simulator

![maturity](https://img.shields.io/badge/maturity-ready%20for%20integration-green)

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
make -C modules/simulator install
make -C modules/simulator dry-run        # 30-day backfill to out.jsonl, no broker
make test MODULE=simulator               # from the repo root

# with a broker (repo root: docker compose up -d mosquitto; MQTT_* from .env)
make -C modules/simulator demo           # backfill 30 days, then live with scripted events
make -C modules/simulator backfill       # 30 days as fast as possible, then exit
make -C modules/simulator run            # live only (2 h silent warm-up, no history)
uv run barn-simulator export-records --out records/   # CSVs for POST /imports/records
uv run barn-simulator scenarios          # list built-in scenarios
```

`docker compose --profile simulator up` runs `barn-simulator` with `SIM_MODE` (default `demo`).
Options: `--anchor ISO` (where live starts, default now), `--duration 30m`, `--seed N`,
`--no-wait` (do not pace live), `--validate` (check every message against `contracts/`; slow,
about 1 ms per message, for debugging).

## Modes

| Mode | Time range | Pacing |
| --- | --- | --- |
| `backfill` | `anchor - backfill_days` → `anchor` | as fast as possible (30 days, 40 cows ≈ 700k messages, ≈ 2 min into a local broker) |
| `live` | `anchor` → forever (or `--duration`) | wall clock |
| `demo` | backfill, then live | live part paced; scripted events fire at their offset from the anchor |

When it stops, every simulated device is published `offline` (`last_will: true`) and simulator health `down`, all retained, so a stopped simulator never looks like a healthy barn.

## What it publishes (same topics as real devices, `source: sim`)

| Stream | When | Notes |
| --- | --- | --- |
| `reader.event.v1` feed fence `reader-feed-1` | every 30 s per cow while eating | aggregated `read_count`; ~2 % baseline misses; antenna 1–4 by fence position |
| `reader.event.v1` gate `reader-gate-1` | each lactating cow at milking (05:00, 16:30 local) | one read per pass; a single `gate` track is in view ±4 s (binding rule, brief 3.3) |
| `sensor.reading.v1` wearables `wear-<cow_id>` | every 15 min | `activity_index`, `lying_min`, `rumination_min` (window), `body_temp_c` (instant) |
| `sensor.reading.v1` `env-barn-1` | every 15 min | `ambient_temp_c`, `ambient_rh_pct`, `thi` |
| `cow.observation.v1` `cam1` | live only, 1 fps (`camera_backfill_hours` to change) | camera sees 24 of 40 fence places; misses, label flicker, mounting during heat; no identity |
| `device.status.v1` | status changes always; heartbeats every 30 s in live | readers, `cam1`, wearables (battery), `env-barn-1`; retained |
| `system.health.v1` `simulator` | start, every minute live, stop | retained |
| `sim.truth.v1` | every state change, fault and scripted event | ground truth; never mixed into other messages |

## Herd and behaviour

- **Herd:** `barn_testkit.herd.sample_herd(40, seed=42)`, the same call as `modules/db` seed, so every tag resolves. Each cow gets a personality (feed drive, meal length, lying drive, activity, body temperature, rumination, variance).
- **Rhythm (site time, Africa/Algiers):** milking 05:00 and 16:30, feed-delivery peaks 06:45 and 17:45, more lying at night. Typical cow: ~13 feed visits and ~4 h eating, ~11.5 h lying, ~8 h rumination, 38.6 °C.
- **Weather:** daily temperature curve with a few heat-stress days (THI > 72) that move the whole herd.
- **Latent states** (illustrative directions from brief 3.2): `in_heat` (activity ×2.2, walking up, feeding and lying down), `fever` (+1.4 °C, feeding, activity and rumination down), `mastitis` (milder), `lame` (lying ×1.5, walking and feed visits down, longer meals), `calving_soon` (restless, −0.4 °C). Effects ramp in over 3 h.
- **Background (per scenario):** 21-day heat cycles for open cows, rare illness and lameness, calving watch from expected calving dates, and in the backfill a dead reader (40 min), a wearable dropout (6 h), missed reads (12 h), duplicate reads (6 h) and a drifting wearable clock.

## Scenario files

Built-in: `demo` (brief §5 demo), `baseline` (background only), `quiet` (no states, no faults). Or pass a YAML path.

```yaml
scenario_id: my-test          # required, lowercase
seed: 42                      # behaviour randomness
site_id: site-dev
backfill_days: 30
herd_size: 40                 # keep 40/42 to match the db seed
herd_seed: 42
rates:                        # defaults shown
  read_interval_s: 30
  wearable_interval_s: 900
  env_interval_s: 900
  camera_fps: 1.0
  camera_backfill_hours: 0
  heartbeat_interval_s: 30
  baseline_miss_rate: 0.02
background:
  heat_cycles: true
  illness_per_cow_month: 0.02
  lameness_per_cow_month: 0.02
  faults: true
  heat_stress_days: 3
events:                       # offsets from the anchor (live start); negative = in backfill
  - {name: heat-4112, at: -10h, duration: 18h, state: in_heat, cow: "4112"}
  - {at: +5m, duration: 5m, fault: camera_dead, target: cam1}
  - {at: -2d, duration: 6h, fault: rfid_missed_reads, target: reader-feed-1, magnitude: 0.3}
```

States: `in_heat`, `lame`, `fever`, `mastitis`, `calving_soon`. Faults: `rfid_missed_reads` (magnitude = drop probability), `rfid_duplicate_reads` (duplicate probability), `reader_dead`, `wearable_dropout`, `camera_dead`, `clock_drift` (magnitude = ms), `track_id_switch`. Unknown keys are rejected.

**Demo timeline** (`demo`): fever on `4124` from −36 h, heat on `4112` from −10 h, lameness on `4109` from −3 d; camera dead at +5 min for 5 min; feed reader dead at +12 min for 5 min.

## Records CSV (`POST /imports/records?kind=…`)

`openapi.yaml` fixes the kinds but not the columns yet. Until a contract change adds them, these are the columns (UTF-8, header row):

| kind | columns |
| --- | --- |
| `cows` | `farm_number, name, breed, birth_date, sex, status, group` |
| `tags` | `farm_number, tag_id, tag_type, valid_from` |
| `repro` | `farm_number, kind, event_date, sire, result` |
| `health` | `farm_number, kind, event_date, diagnosis, treatment, score, notes` |

## Fixtures

`fixtures/records/*.csv` (herd export) and `fixtures/sample-live.jsonl` (4 live minutes at morning milking, every message kind but truth) for other modules to replay without running the simulator. Regenerate with `make -C modules/simulator fixtures`; `make lint` fails when they are stale.
