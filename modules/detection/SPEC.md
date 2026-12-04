# detection — spec

Traces to `docs/brief/00-brief.md`: §3.4 (version 0 detection), §4.3 (coverage), §4.4 (outage must not look like a sick cow), §5.

## Purpose

Features, personal baselines, herd correction, rules (heat, illness, lameness, calving watch), alert lifecycle with dedup, hysteresis, cool-down, daily budget and coverage gating.

## Brief §5 features this module serves

| Tier   | Feature (brief §5)                                                                          |
| ------ | ------------------------------------------------------------------------------------------- |
| Must   | Alert engine with three types: possible heat, possible illness, possible lameness or injury |
| Must   | Herd overview with a ranked **attention list** (top cows, severity, reason)                 |
| Must   | Alert evidence + event clip + acknowledge / false-alarm / vet-called buttons                |
| Should | Feeding time and visits per cow from feed-fence reads                                       |
| Should | Lying versus standing and activity index per cow and herd                                   |
| Should | Calving watch and due-for-check tasks from records                                          |

## Acceptance criteria

- [x] Five scripted simulator events appear as ranked alerts with evidence (M2 exit criterion). Heat 4112, illness 4124 and lameness 4109 on the 30-day backfill; camera and reader outages as system alerts.
- [x] Killing the camera or a reader produces a system alert and no cow alerts (M4 exit criterion).
- [x] Windows below the coverage threshold never contribute to baselines or rules.
- [x] Every alert stores type, cow, severity, score, evidence (values + baseline band), rule version and a dedup key.
- [x] Daily alert budget respected; dedup and cool-down prevent repeats.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [x] (Must) Feature builder: `cow_feature_1min` with `coverage` from reader events, bound tracks and sensor readings
- [x] (Must) Baseline: per cow, signal, time-of-day bucket; median + MAD over 7–14 days excluding flagged days; robust z
- [x] (Must) Herd correction: subtract the herd median deviation per day
- [x] (Must) Rules (config file, versioned): possible heat (with 18–24 day record gating), possible illness, possible lameness
- [x] (Must) Alert lifecycle: open/ack/resolved/false_alarm, dedup key, hysteresis, cool-down, daily budget
- [x] (Must) Coverage gating and gap suppression (`data_gap`): outages raise system alerts, not cow alerts
- [x] (Must) Respect `alert_suppression` (structured mutes); never read notes or `sim_truth`
- [x] (Should) Calving watch from expected date + restlessness
- [ ] (Should) Pregnancy as a derived status and due-for-check task (no detection): not started; calving watch derives pregnancy from records internally
- [x] (Should) Publish `system.health.v1` (`detection`) with rule run timings
- [x] (Cut) LightGBM v1 models (pilot P4, shadow only): `src/barn_detection/ml.py`, `ml/` (labels, dataset builder, training, notebook, model). Trained on simulated data only; predicts `healthy | heat | illness | lameness`, never opens an alert
- [ ] (Cut) In-app threshold editing (config file instead)

## Standalone dev mode

Pure functions for baselines and rules tested with in-memory feature frames built from `barn_testkit.herd`. DB-backed tests use `migrated_database` and seeded features; no MQTT, no other module.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=detection` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [x] `make test MODULE=detection` and `make lint` green
- [x] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [x] README (maturity badge) and this SPEC (task checklist) updated
- [x] Fixtures committed under `fixtures/`
- [x] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [x] Known gaps listed below

### Known gaps

- **LightGBM is shadow only and trained on simulated data.** The model (`ml/model`, notebook in `ml/notebooks/lightgbm_detector.ipynb`, labels and the alert policy in `ml/LABELS.md`) learned the simulator's rhythms; its test numbers (separate simulated farm, same herd) prove the pipeline, not accuracy on a farm. With the policy (per-label threshold and persistence chosen on validation within 1 false alert per 100 cows per day) it finds more episodes than the v0 rules for heat (78 % against 33 %) and lameness (83 % against 28 %), ties on illness with a shorter lead, and keeps lameness false alerts near 1 per 100 cows per day (about 7 without the policy; the rules make about 0.6). The policy was chosen on a small validation set, so on the 12 unseen cows the lameness figure is about 1.1. It has no dedup, cool-down or daily budget of its own beyond persistence.
- **ML output is not visible in the app.** Alert `evidence` items are contract-defined (signal readings), and predictions have no table. Shadow output goes to the run report, `system.health.v1` (`ml_scored`, `ml_flagged`), `ML_SHADOW_LOG` and `barn-detection predict`. Showing it needs a contract change.
- **Training/serving differences.** The live engine leaves alert-flagged days out of baselines; the offline dataset has no alerts, so serving can differ slightly. Rules were compared without record gating or camera evidence. No cow metadata (days in milk, parity) is a feature yet.

- Thresholds are calibrated on one simulated demo month. On the last 10 days of the backfill about 80 % of alerts match simulator truth; the misses are lameness watches on healthy cows and one unexplained heat. Real herds need recalibration through `alert_feedback` (false alarms), which v0 does not yet read to adapt thresholds.
- Heat alerts are `watch` only unless three signals agree (mounting from the camera counts as one); a cow inseminated within two weeks is gated by records, so a true return heat can be missed (sim cow 4117).
- Calving watch is only gated by records and tested on synthetic data; the simulator has no calving episodes.
- The first run builds 16 days of features (about 3 minutes for 40 cows). Features of the last 6 hours are rebuilt every 15 minutes to pick up late data.
- Alert titles, reasons and evidence labels are message keys (`alert.*.title`, `alert.reason.*`, `evidence.*`, `record.*`, `alert.system.*`). Web needs English and Arabic strings for them.
- `repro_event` is read as `kind`, `event_date`, `details` (`result` for pregnancy checks), `corrects_event_id`; there is no contract on the details keys yet.
- Pregnancy as a derived status for the UI is not exposed (no contract for it).
