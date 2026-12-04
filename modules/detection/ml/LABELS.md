# Labels for the LightGBM detector

All data behind these labels is **simulated** (`source: sim`, simulator module, scenario
`ml/scenarios/ml-train.yaml`). No real farm, animal or person is in it.

## What is predicted

One label per **cow per evaluation point**. An evaluation point is the end of a 3-hour window
(8 per day, aligned to site-local midnight). The label says which state the cow is in **at that
moment**, not what will happen later.

| Label      | Meaning                               | Simulator truth state(s) | Rule it is compared with |
| ---------- | ------------------------------------- | ------------------------ | ------------------------ |
| `healthy`  | none of the states below is active    | no active episode        | none                     |
| `heat`     | cow is in oestrus                     | `in_heat`                | `possible_heat`          |
| `illness`  | cow is ill (fever or udder infection) | `fever`, `mastitis`      | `possible_illness`       |
| `lameness` | cow is lame or injured                | `lame`                   | `possible_lameness`      |

`calving_soon` is also simulated but is **not predicted**: those rows are dropped from the
dataset (they are neither `healthy` nor a class), so the model is never taught that a calving
cow is healthy.

## Where a label comes from

The simulator writes the true episode of every cow into `sim_truth` (`kind = state_change`)
with `onset_ts` and `expected_end_ts`. `ml/build_dataset.py` reads them **offline**:

```
label(cow, t) = the label of the episode with onset_ts <= t < expected_end_ts
```

- **Overlaps.** A cow can be in heat while lame. One row has one label, so the clinically more
  important wins: `illness` > `lameness` > `heat`.
- **Detection never reads `sim_truth`.** The service has no database grant for it. Only the
  offline dataset builder uses it, to create labels. At serving time the model sees features
  only.
- **No lead.** The label turns on at `onset_ts`. In the first hours of an episode the cow's
  data has barely changed, so those rows are inherently hard. That is real: the notebook
  reports detection **lead time** per episode so you can see how fast each method notices.
- **The label is "state now", not "alert should fire".** Alert hygiene (dedup, cool-down, daily
  budget, record gating) is not part of the label.

## Features (what the model sees)

Defined in one function, `barn_detection.ml.feature_vector`, used for training and serving.
For each of six signals (`feeding_min`, `feed_visits`, `lying_min`, `rumination_min`,
`activity_index`, `body_temp_c`) the **herd-corrected robust z-score** of the cow against her
own baseline for that time of day (the same z the rules use):

| Feature                              | Meaning                                                             |
| ------------------------------------ | ------------------------------------------------------------------- |
| `<signal>__z_last`                   | z of the last complete window                                       |
| `<signal>__z_mean_3w`, `_8w`, `_16w` | mean z over the last 9 h, 24 h, 48 h                                |
| `<signal>__delta_last`               | last window's value minus the cow's baseline median (natural units) |
| `valid_share_16w`                    | share of the (signal, window) cells that had usable data over 48 h  |

A window with an outage, low coverage or too little baseline history is **missing (NaN)**, never
zero. LightGBM handles NaN natively, so the data-gap gating still applies.

No cow identity, breed, days in milk or record context is used in this first model.

## Datasets

| File                   | Farm   | Simulator seed | Role                                                                           |
| ---------------------- | ------ | -------------- | ------------------------------------------------------------------------------ |
| `data/farm11.csv.gz`   | farm11 | 11             | training and validation (cows A only)                                          |
| `data/farm12.csv.gz`   | farm12 | 12             | test: a separate simulation, never used for fitting, calibration or thresholds |
| `data/*_episodes.json` | both   |                | the true episodes, for episode-level metrics and lead time                     |

Both farms: 40 cows (same herd, `herd_seed: 42`), 60 days, outages switched off, illness and
lameness raised to 0.7 and 0.6 episodes per cow per month (demo defaults are 0.02) so there are
enough episodes to learn from. The first 8 days are skipped (the baseline needs history).

Splits ("by time and by cow", brief 3.4):

- **Train**: farm11, 28 cows (group A), first ~75 % of time.
- **Validation**: farm11, the same 28 cows, the next ~25 % of time after a 2-day embargo.
  Used for early stopping, calibration and thresholds only.
- **Test**: farm12, all cows. A second table reports the **12 cows of group B** (never in
  training) as the strictest subset.

The two datasets and the episode lists are committed (about 3 MB, simulated; a module `.gitignore`
re-includes `ml/data/`). Rebuild them with `ml/build_dataset.py` against a database filled by the
simulator and `barn-ingest --replay`. Class counts are printed in the notebook (section 2).

## From probabilities to labels: the alert policy

The model outputs one calibrated probability per label. Turning that into a label per point has
two steps, both chosen on validation data only (`ml/train.py: pick_policy`):

1. **Threshold** per sick label: a sick label wins when its probability reaches its threshold,
   otherwise the cow is `healthy`.
2. **Persistence** per sick label: the label stands only if it was also predicted at the previous
   `persist - 1` points (3 h each) for that cow. A single noisy point does not count, the same
   idea as the persistence the rules require.

For each sick label the threshold and persistence are the pair that **finds the most true
episodes within a budget of 1 false alert per 100 cows per day** (the rules make about 0.6 on the
test farm). Choosing only the best row-level F1 gives more episodes but several times the false
alerts for lameness, which is what the notebook's comparison shows. Both values are stored in
`ml/model/meta.json` (`thresholds`, `persist`) and applied by `MlScorer.predict`.

## Caveats you should know

1. **Simulated.** The model learned the simulator's rhythms and effects (`plan.py` multipliers),
   not real cows. Numbers here prove the pipeline, not clinical accuracy. Do not quote them as
   accuracy on a farm.
2. **Class balance is not real.** Rates were raised; a real herd has far fewer sick cows, so
   real precision would be lower at the same recall.
3. **Same herd in both farms.** Cows in the test farm share individual rhythms with the training
   farm (same `herd_seed`). Group B is only unseen as _episodes_, not as _animals_.
4. **Alert-flagged days are not excluded from baselines here.** The live engine leaves days where
   a cow already had an alert out of her baseline; the offline builder does not (there are no
   alerts). Serving can therefore differ slightly from training.
5. **The policy is chosen on a small validation set** (about 12 episodes per label), so its false-alert rate on other data can land above the budget (about 1.1 on the 12 unseen cows).
6. **Rules are compared without record gating or camera mounting evidence** (no insemination
   records in these runs), so `possible_heat` here is the signal part only.

## Real labels later

Replace the simulator truth with: `alert_feedback` (confirmed, false alarm, vet called), vet
treatments, calving and insemination dates from the records. Map them onto the same four
labels, rebuild the dataset with the same builder, retrain with `ml/train.py`. Label quality is
the bottleneck (brief 3.4), not the model.
