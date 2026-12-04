# detection

![maturity](https://img.shields.io/badge/maturity-ready%20for%20integration-green)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

Features, personal baselines, herd correction, rules (heat, illness, lameness, calving watch), alert lifecycle with dedup, hysteresis, cool-down, daily budget and coverage gating.

|          |                                                                                                        |
| -------- | ------------------------------------------------------------------------------------------------------ |
| Brief    | §3.4 (version 0 detection), §4.3 (coverage), §4.4 (outage must not look like a sick cow), §5           |
| Wave     | 1                                                                                                      |
| Owns     | `modules/detection/`, rule config file, private `det_*` tables                                         |
| Consumes | time-series tables, records, `alert_suppression`, `alert_feedback`, `data_gap`, `cfg_v_signal_binding` |
| Produces | `cow_feature_1min` rows, `alert` rows (→ `NOTIFY alert_changed`)                                       |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## How it works

Every `RUN_INTERVAL_S` (default 60) the engine evaluates "as of now". The same code replays history, so results do not depend on when it ran.

1. **Features.** `cow_feature_1min` is built in SQL from feed-fence reads (`feeding_min`, `feed_visits`) and wearable windows (`lying_min`, `rumination_min`, `activity_index`, `body_temp_c`). Minutes with no data get **no row**, never a zero: a reader outage (`data_gap`), an untagged cow or a dead wearable leaves a hole. Wearable counts become per-minute rates, so a partly covered window is not biased.
2. **Windows.** 3-hour windows in site time. A window below `COVERAGE_MIN` (default 0.6) is dropped everywhere: baselines and rules.
3. **Baseline.** Per cow, signal and time-of-day bucket: median and MAD of the same bucket over the last 14 days (at least 5), leaving out days on which that cow had an alert. Robust z, clipped at 8, with a sigma floor per signal.
4. **Herd correction.** The median z of all cows in the window is subtracted, so a hot day or a ration change flags nobody.
5. **Rules** (`rules/rules.v0.yaml`, versioned, no code change to tune): possible heat, possible illness, possible lameness, calving watch. A signal holds when the z of its horizon is high enough, the change is large enough and enough single windows lean the same way. A rule needs its signals to hold now **and** `persist_h` earlier.
6. **Records.** Heat is gated by repro records (waiting period, not pregnant, 18-24 day cycle). With no records it still fires, capped at `watch` with a note. Calving watch needs a pregnancy and a date near the expected calving. Corrected events replace the wrong ones.
7. **Lifecycle.** Dedup key `<type>:<cow>` (one open alert per key), hysteresis (relaxed thresholds must stay broken for `clear_h` before resolving), cool-down after a close (doubled after a false alarm), daily budget (strongest first, per site day), structured mutes from `alert_suppression`. Fever beats lameness.
8. **Outages.** An open `data_gap` on a camera, reader or sensor, or on 30 % of wearables, becomes **one system alert** (`dedup_key system:<scope>`) and resolves when the gap closes. A feed-fence reader that is silent without a marker (almost every cow at zero where they usually eat) is treated as infrastructure too, and those windows are not used for any cow.

### LightGBM label predictions (shadow)

`ml/model/` holds a LightGBM model that predicts, per cow and 3-hour point, one of `healthy | heat | illness | lameness` from the same herd-corrected z-scores the rules use (`src/barn_detection/ml.py`). Every engine run scores all cows, counts the result in the run report and `system.health.v1` (`ml_scored`, `ml_flagged`), and appends sick predictions to `ML_SHADOW_LOG`. **It never opens, changes or closes an alert** (`ML_MODE` is `shadow` or `off`): the brief promotes a model only after it beats the rules at the same alert budget on real labelled alerts.

```bash
uv run barn-detection predict --at 2026-12-04T12:00:00Z    # labels per cow, no alert opened
```

A label stands only after a per-label threshold and persistence chosen to stay within 1 false alert per 100 cows per day (see `ml/LABELS.md`). The labels and how they were made are in [`ml/LABELS.md`](ml/LABELS.md); the training run, figures and test results (simulated data only) are in [`ml/notebooks/lightgbm_detector.ipynb`](ml/notebooks/lightgbm_detector.ipynb). Retrain with `uv run --group ml python ml/train.py`. ML output is not shown in the app: alert `evidence` items are contract-defined (signal readings), so surfacing it needs a contract change.

An alert carries type, cow, severity, score, `evidence = {items, reasons, record_context}` (values, baseline band, z, herd correction, coverage, window), rule version and dedup key. Titles and reasons are message keys. No LLM, note or document is read; `sim_truth` is not readable by the DB role.

## Run standalone

```bash
make -C modules/detection install
make test MODULE=detection                     # unit + contract; DB tests need TEST_DATABASE_URL
export DATABASE_URL=postgres://barn_detection:...@localhost:5432/barn SITE_ID=site-dev
uv run barn-detection run                       # live loop (+ health on MQTT when MQTT_HOST is set)
uv run barn-detection once --at 2026-12-04T08:00:00Z
uv run barn-detection replay --from 2026-12-01T00:00:00Z --to 2026-12-04T08:00:00Z --step-h 3
uv run barn-detection features --from ... --to ...   # rebuild cow_feature_1min
```

The first run builds 16 days of features (about 3 minutes for 40 cows); later runs only add the last minutes.

Rule thresholds were calibrated on the simulator's demo scenario (30-day backfill): see _Known gaps_. Replay of the last 10 days: heat, fever (4124) and lameness (4109) are found, about 80 % of alerts match simulator truth.

No other module needs to be running. See `SPEC.md` → _Standalone dev mode_.
