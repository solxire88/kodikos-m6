# Hackathon plan (about 48 hours)

From brief §7.1. Assumes 3 to 5 people: platform and data, simulator and detection rules, frontend, vision, plus a lead who owns scope. Hour marks are targets; **the exit criterion decides whether you move on.** Build the data path first, then vision, then polish.

| Milestone | Hours | Work | Exit criterion | Delivered by |
| --- | --- | --- | --- | --- |
| M0 Skeleton and contracts | 0 to 3 | Repo, Compose file (Mosquitto, Postgres with TimescaleDB, FastAPI, React), freeze the three message schemas (observation, reader event, sensor reading), set up English and Arabic i18n with right-to-left layout | `docker compose up` gives a running empty app with health checks | contracts, infra, db, api, web (done in this scaffold) |
| M1 Data path | 3 to 10 | Database schema, ingest with idempotency, simulator v0 (herd, records, RFID reads, wearable), CSV import, notes and document upload, 30-day backfill | 40 cows of backfilled and live data in the hypertables | db, ingest, simulator, api (CSV import, notes, documents) |
| M2 Detection and core UI | 10 to 20 | Baselines, herd correction, heat, illness and lameness rules, alert dedup; overview, attention list and cow page built in parallel | Five scripted events in the simulator appear as ranked alerts with evidence | detection, api, web, simulator (scripted events) |
| M3 Vision path | 20 to 28 | go2rtc with a looped real video as fake RTSP, vision worker, mock model plus off-the-shelf detector, zone overlay, clip recorder, identity resolver | Live view with detections; an alert has a playable clip | infra (go2rtc), vision, ingest (identity), web (live view) |
| M4 Honesty features | 28 to 36 | Feedback buttons, system status page, failure injection (stop a container or reader), data-gap suppression, login | Killing the camera produces a status banner and no false alerts | web, api, ingest (gaps), detection (suppression), simulator (faults) |
| M5 Should-haves | 36 to 42 | In order: Supervisor and Herd Insights agents, Model Ops comparison report with approval queue, feeding charts, calving watch, wearable panel, PWA | Whatever is done is stable; stop adding at hour 42 | agents, orchestrator, api, web, detection |
| M6 Freeze and rehearse | 42 to 48 | Scripted demo mode, three full run-throughs, a recorded backup video, one architecture slide and one swap-path slide | Demo runs end to end from a clean start | simulator (demo mode), all |

## Checkpoint rule

If **M2 is not met by hour 20** or **M4 by hour 36**, drop items from the cut-first list immediately (in order):

1. Records agent
2. Free-form chat (keep briefings, alert explanations, model comparison report)
3. Trajectory and barn heat-map visualisations
4. In-app editing of rule thresholds
5. User roles beyond one staff login
6. Push, WhatsApp or SMS notifications

**Never trim the failure demo or the evidence panel.**

## 3-minute demo (brief §5)

1. 0:00–0:30 Overview and attention list on the simulated herd, banner visible.
2. 0:30–1:15 Top cow: baseline band, why it fired, agent explanation citing a vet note and an uploaded report, clip, mark confirmed.
3. 1:15–1:45 Live view with detections and zone overlay; identity bound or unresolved.
4. 1:45–2:30 Pull the camera feed and a reader: status banners, no false alarms.
5. 2:30–3:00 Swap story: same MQTT contract for simulator and devices; model versioned and shadowed; Model Ops drafts a promotion that a person approves.
