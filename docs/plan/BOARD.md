# Module status board

Update your row when you claim, pause, or finish a module (`make board` prints it). Statuses: `not started`, `in progress`, `ready for integration`, `done`.

| module | wave | status | owner | branch or PR | last updated | notes |
| --- | --- | --- | --- | --- | --- | --- |
| contracts | 0 | not started | @TODO-owner | chore/scaffold | 2026-12-04 | v1 drafted by scaffold (schemas, OpenAPI 0.1, tools, DB); needs team review |
| infra | 0 | not started | @TODO-owner | | 2026-12-04 | compose + Mosquitto auth scaffolded |
| db | 0 | ready for integration | @solxire88 | mod/db/seed-and-roles | 2026-12-04 | seed (40 cows, mock model, admin), role/NOTIFY/time-series tests; grant fix migration |
| simulator | 1 | ready for integration | @solxire88 | mod/simulator/v0 | 2026-12-04 | backfill/live/demo, faults, truth, records CSV, fixtures; 30-day backfill 133 s |
| ingest | 1 | ready for integration | @solxire88 | mod/ingest/v0 | 2026-12-04 | validation, idempotent batch writes, tag/wearable mapping, gate binding rule, gaps, plausibility, own health; 30-day backfill replay 128 s; backfill must use `--replay` (broker drops at full MQTT speed) |
| detection | 1 | ready for integration | @solxire88 | mod/detection/lightgbm-shadow | 2026-12-04 | LightGBM label model in shadow (simulated data, notebook + labels in `ml/`); features, baselines, herd correction, heat/illness/lameness/calving rules (versioned YAML), lifecycle (dedup, hysteresis, cool-down, budget, mutes), system alerts for outages; demo month: scripted heat, fever and lameness found |
| api | 1 | in progress | @TODO-owner | mod/api/phase-3 | 2026-12-04 | phases 1-3: auth, cows, notes, documents, CSV import, herd, alerts, SSE, system status, proposals (approve/reject), series with baseline band, agent tools; phase-3 SQL needs a run against a real DB |
| web | 1 | in progress | @TODO-owner | mod/web/pwa-hardening | 2026-12-04 | phases 1-4: login, overview, cow page, alert evidence and actions, status page, live alerts, banners, live view (go2rtc MSE, zone overlay), approval queue, PWA offline shell, urgent-alert alarm, error boundary, timeouts, translation tests; cow boxes over the live video from the detections stream |
| vision | 1 | ready for integration | @solxire88 | mod/vision/live | 2026-12-04 | `run` service: ffmpeg frame grabber with reconnect, live + shadow models from the schedule, MQTT observations and health, YOLOX-nano ONNX detector, clip recorder (segments, cut, `clip` row); run on a looped test video with a real Mosquitto; no real camera, go2rtc stream or trained model |
| orchestrator | 1 | in progress | @TODO-owner | mod/orchestrator/db | 2026-12-04 | phase 3: registry, bindings and schedules saved to Postgres and reloaded on restart (vision reads `cfg_v_model_schedule`); phases 1-2: registry, bindings, schedule budget, shadow comparison, health and watchdog, Model Ops tool API on :8100, proposals in agent_proposal applied on approval; registry still in memory, no MQTT yet, phase-2 SQL not run on a real DB |
| docs-worker | 1 | ready for integration | @solxire88 | mod/docs-worker/ocr | 2026-12-04 | Tesseract OCR for scans, photos and scanned PDFs with confidence per chunk, weekly checksum job, health heartbeat, SKIP LOCKED queue, text PDF and note chunking; Arabic OCR untested; no embeddings |
| agents | 2 | ready for integration | @solxire88 | mod/agents/questions-records | 2026-12-04 | LangGraph Supervisor (task from caller, LLM label or EN/AR keywords) over Herd Insights (alert explanation, template briefing, herd questions via `herd_stats`), Model Ops (rule-based comparison and proposal) and Records (draft events from a note or document); post-check, template fallbacks, EN + AR evals; tools checked once against the real API; no real LLM, orchestrator or live alert |
| edge-devices | 2 | ready for integration | @solxire88 | mod/edge-devices/runner | 2026-12-04 | `run` service: MQTT link with last-will, TCP and serial sources with reconnect, buffer and replay, heartbeat; checked against a real Mosquitto; no real reader or vendor protocol tested |

## Integration milestone (end to end through the simulator)

| Check | Modules | Status |
| --- | --- | --- |
| `make up` + migrations + seed, all health checks green | infra, db | not started |
| Simulator backfill → ingest → 40 cows of data in hypertables | simulator, ingest, db | done (via `barn-ingest --replay`) |
| Five scripted events appear as ranked alerts with evidence | simulator, ingest, detection, api, web | done through API and web (30-day backfill: illness 4124 urgent, lameness 4109 warn, heat 4112 with evidence in the attention list); web shows "other signal" for reason keys until it has en/ar strings for `alert.reason.*` |
| Live view with detections and zone overlay; identity bound/unresolved shown | vision, api, web | boxes and posture/behaviour labels over the looping demo video via `docker-compose.live.yml`; identity not shown yet |
| Kill camera / reader ⇒ status banner, no false alerts | simulator, ingest, detection, web | done (live demo: camera and reader outages each give one system alert and a banner, no cow alerts); banner says "reason unknown" until web has strings for the new `gap.reason.*` keys |
| Agent explanation cites notes and documents; Model Ops proposal approved in UI | agents, api, orchestrator, docs-worker, web | not started |
