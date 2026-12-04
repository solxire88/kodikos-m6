# First real-farm pilot

From brief §7.2. Durations are estimates for a part-time student team and will move with hardware lead times. **Gates matter more than dates:** do not start a phase until the previous gate is met.

| Phase | Weeks (estimate) | Work | Gate to continue | Delivered by |
| --- | --- | --- | --- | --- |
| P0 Site survey and agreement | 0 to 2 | Pick the farm; audit what records and documents exist and in what form (scan a sample); map the barn, power, network and any single-file points; agree data ownership and staff consent; record how staff detect heat and illness today (your comparison baseline) | Signed scope and a site plan | none (people work); answers `docs/open-questions.md` |
| P1 Hardware bring-up | 2 to 5 | Host and UPS, camera, feed-fence reader, gate reader, tag all lactating cows, build the tag table, isolate the network, remote access | 7 uninterrupted days; measured share of cows read per day and camera uptime | infra, edge-devices, db (tag table), ingest |
| P2 Shadow data collection | 5 to 9 | Real data flows, no alerts shown; compare features with farm logs; fix identity binding; log bound crops; start labelling | At least 14 days of continuous features for most cows, with coverage you have measured and agreed | ingest, detection (features only), vision (crop logging) |
| P3 Rules live with staff | 9 to 16 | Show a small alert budget; daily review with staff and the vet; capture feedback labels; run a power-cut and a dead-reader drill | Agreed usefulness metrics met (false alerts per day, lead time over staff detection) | detection, api, web, infra (drills) |
| P4 Model and wearable | 16 to 28 | Train the first behaviour model on logged crops and onboard it through the Model Ops workflow, running in shadow; trial wearables on a small subset for ground truth; LightGBM in shadow beside the rules | Promote a model only if it beats the rules at the same alert budget | vision, orchestrator, agents (Model Ops), edge-devices (wearable), detection |
| P5 Hardening and evaluation | 28 onward | TLS and roles, restore drill, monitoring, documentation, validation report against vet findings | A written result you can defend, then decide on a second farm | infra, api, all |

## Rules

- **Hardware purchasing:** buy the camera, reader and mini PC for P1; delay any GPU or accelerator until a real model has been profiled in P4.
- **No accuracy claims** before the P5 validation report.
- **Privacy:** written staff consent and a check of local personal-data rules before any install (brief §4.5, §8.1).
