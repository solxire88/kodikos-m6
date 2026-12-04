# detection — spec

Traces to `docs/brief/00-brief.md`: §3.4 (version 0 detection), §4.3 (coverage), §4.4 (outage must not look like a sick cow), §5.

## Purpose

Features, personal baselines, herd correction, rules (heat, illness, lameness, calving watch), alert lifecycle with dedup, hysteresis, cool-down, daily budget and coverage gating.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Must | Alert engine with three types: possible heat, possible illness, possible lameness or injury |
| Must | Herd overview with a ranked **attention list** (top cows, severity, reason) |
| Must | Alert evidence + event clip + acknowledge / false-alarm / vet-called buttons |
| Should | Feeding time and visits per cow from feed-fence reads |
| Should | Lying versus standing and activity index per cow and herd |
| Should | Calving watch and due-for-check tasks from records |

## Acceptance criteria

- [ ] Five scripted simulator events appear as ranked alerts with evidence (M2 exit criterion).
- [ ] Killing the camera or a reader produces a system alert and no cow alerts (M4 exit criterion).
- [ ] Windows below the coverage threshold never contribute to baselines or rules.
- [ ] Every alert stores type, cow, severity, score, evidence (values + baseline band), rule version and a dedup key.
- [ ] Daily alert budget respected; dedup and cool-down prevent repeats.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) Feature builder: `cow_feature_1min` with `coverage` from reader events, bound tracks and sensor readings
- [ ] (Must) Baseline: per cow, signal, time-of-day bucket; median + MAD over 7–14 days excluding flagged days; robust z
- [ ] (Must) Herd correction: subtract the herd median deviation per day
- [ ] (Must) Rules (config file, versioned): possible heat (with 18–24 day record gating), possible illness, possible lameness
- [ ] (Must) Alert lifecycle: open/ack/resolved/false_alarm, dedup key, hysteresis, cool-down, daily budget
- [ ] (Must) Coverage gating and gap suppression (`data_gap`): outages raise system alerts, not cow alerts
- [ ] (Must) Respect `alert_suppression` (structured mutes); never read notes or `sim_truth`
- [ ] (Should) Calving watch from expected date + restlessness
- [ ] (Should) Pregnancy as a derived status and due-for-check task (no detection)
- [ ] (Should) Publish `system.health.v1` (`detection`) with rule run timings
- [ ] (Cut) LightGBM v1 models (pilot P4, shadow only)
- [ ] (Cut) In-app threshold editing (config file instead)

## Standalone dev mode

Pure functions for baselines and rules tested with in-memory feature frames built from `barn_testkit.herd`. DB-backed tests use `migrated_database` and seeded features; no MQTT, no other module.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=detection` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=detection` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Skeleton only: no business logic yet.
