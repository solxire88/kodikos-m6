# Barn Management System: Architecture, MVP and Pilot Plan

Dec 4, 2026 · Fayfay

**Bottom line:** build a local-first barn system that fuses one camera, RFID identity, per-cow records and (later) a wearable into early warnings. Demo it on simulated data, but put every real-world swap point (model, tags, sensor) behind a stable contract so the pilot is a configuration change, not a rewrite. The most honest thing the team can do early is to scope claims to what one dome camera and passive tags can actually support.

## 1. Problem restatement and assumptions

Farm staff need to see each cow and the herd at a glance, and be warned early about illness, injury, heat and abnormal behaviour. The system collects barn data on a local machine, analyses it, and shows it in a bilingual (English and Arabic) web app. The CV model does not exist yet, so it must be replaceable by a mock now and a trained model later.

**Assumptions I am making (correct any that are wrong; the design survives most changes):**

- **Pilot barn:** one loose-housing or free-stall pen of 30 to 100 lactating cows. One dome camera sees one zone (feed alley or a resting area), roughly a fraction of the herd at a time, never the whole barn. This is the single biggest limit on what vision can deliver.
- **Edge host:** one fanless mini PC on a UPS, with no GPU required for the MVP because the model is a mock. A GPU machine is added only when a real model exists.
- **Network:** a wired LAN inside the barn (PoE switch for the camera). Internet is optional and used only for backup, updates and remote viewing.
- **RFID:** passive ISO 11784/11785 low-frequency ear tags (134.2 kHz, the cattle standard) or passive UHF tags. Either way the tag only returns an ID. Readers sit at fixed points, so a read means "cow X was at place P at time T".
- **Records:** per-cow history lives today in notebooks or Excel. MVP imports it from CSV; no integration with commercial herd software.
- **Wearable:** a vendor-agnostic device later (temperature, activity, rumination, location). It publishes straight to MQTT with no gateway component; the MVP simulates it on the same topics.
- **Language:** the UI ships in English and Arabic (right to left), selectable per user, with every string behind an i18n key; see section 3.6. French is a cheap later addition.
- **Team and time:** 3 to 5 students, one 48-hour hackathon, then a pilot some months later.

## 2. Recommended architecture

Everything core runs on one edge machine in Docker Compose. Devices and the simulator publish to one MQTT broker using the same topics, a single ingest path writes to PostgreSQL, and a rules engine plus an API read from it. Simulated and real data are indistinguishable downstream, which is what makes the prototype a credible pilot base.

```mermaid
flowchart LR
  subgraph BARN["Barn (wired LAN, PoE)"]
    CAM["Dome camera<br/>RTSP H.264"]
    RFID["RFID readers<br/>feed fence + gate"]
  end
  subgraph EDGE["Edge host (Docker Compose, UPS)"]
    G2R["go2rtc<br/>RTSP relay + live view"]
    REC["Clip recorder<br/>ffmpeg ring buffer"]
    VW["Vision worker<br/>frames to model adapters"]
    MODELS["CowModel adapters<br/>mock, detector, behaviour, more"]
    ORCH["Model orchestrator<br/>registry, routing, shadow, health"]
    SIM["Simulator<br/>scenario files"]
    MQTT["Mosquitto MQTT"]
    ING["Ingest + identity resolver"]
    DB[("PostgreSQL<br/>+ TimescaleDB")]
    DET["Detection engine<br/>baselines + rules"]
    API["FastAPI<br/>REST + SSE"]
    AGENTS["Agent layer<br/>supervisor + specialists<br/>read-only tools, proposals only"]
  end
  UI["Web app<br/>React PWA, English + Arabic"]
  CAM -->|RTSP| G2R
  G2R -->|sub-stream| VW
  G2R -->|main stream| REC
  VW <--> MODELS
  ORCH -->|schedule + config| VW
  ORCH <--> DB
  VW -->|observations| MQTT
  VW -->|cut clip| REC
  RFID -->|tag reads| MQTT
  SIM -.->|same topics as real devices| MQTT
  MQTT --> ING --> DB
  DET <--> DB
  API <--> DB
  AGENTS -->|tools + proposals| API
  API -->|approved changes| ORCH
  UI <-->|HTTPS| API
  G2R -->|WebRTC live| UI
```

**Reading it:** the model is the only box that does not exist yet, and it sits behind one adapter. The simulator replaces the camera, readers and wearable at the MQTT boundary, not at the database, so ingest, identity, detection and the UI are all exercised for real in the demo. Agents sit beside the system, not in the alert path: they read through the API and can only propose changes, which a person approves. A wearable, when added, publishes straight to MQTT; there is no gateway component.

### Component choices

| Component | Choice | Rejected alternative | Why |
| --- | --- | --- | --- |
| Host | Fanless Intel N100/N150-class mini PC + UPS for MVP; GPU box only after profiling a real model | Jetson Orin Nano Super as default | Jetson dev kit rose from $249 to $399 in July 2026 ([CNX Software](https://cnx-software.com/2026/07/22/nvidia-increases-the-price-of-jetson-modules-and-devkits-by-up-to-101)), and local stock is unverified. The mock needs no GPU; do not buy accelerators before you know the model's cost. |
| Camera + stream relay | Any ONVIF PoE dome with RTSP, relayed by go2rtc | Frigate as the whole pipeline; MediaMTX | Frigate is built around person/car/pet objects and its own event store, so your per-cow schema would fight it. go2rtc gives one camera connection fanned out to the worker, recorder and browser (WebRTC/MSE). MediaMTX is equivalent but has no built-in browser live view. |
| Clip recorder | ffmpeg segment muxer with stream copy into a rolling ring buffer, cut on event (pre/post roll about 10 s each) | Continuous recording or re-encoding | Matches your decision to keep predictions and short clips. Copy mode costs almost no CPU. |
| Model runtime | Python worker, ONNX Runtime (CPU, OpenVINO or CUDA provider chosen by config), model loaded through one adapter interface | Triton or TorchServe | One camera does not justify a model server. ONNX keeps training framework and hardware swappable. |
| Message bus | Eclipse Mosquitto (MQTT, QoS 1) | Kafka; Redis Streams | Readers, ESP32 boards and any wearable's own publisher speak MQTT natively. Kafka is operational weight for about 100 messages a minute. |
| Storage | PostgreSQL 16 + TimescaleDB extension: one engine for cow records and time series | InfluxDB; DuckDB | Alerts must join time series to cow records, calvings and users. Influx adds a second store and query language. DuckDB is single-writer embedded OLAP: keep it for offline analysis of exported Parquet. Note TimescaleDB is now branded Tiger Data and its community features use the Timescale License, not Apache 2.0, which is fine for self-hosting ([comparison](https://www.influxdata.com/comparison/postgres-vs-timescaledb)). At this volume plain Postgres would also work; Timescale buys compression, retention and rollups for free. |
| Detection | Python worker: per-cow rolling baselines + herd comparison + rule engine, writing alerts to Postgres | Stream-processing framework (Flink, Spark) | The whole herd is a few hundred rows a minute. |
| Backend | FastAPI: REST for data, Server-Sent Events for live alerts | Node/NestJS; WebSockets | Same language as the CV and ML work, so one team can own it. SSE is simpler than WebSockets and passes through proxies. |
| Frontend | React + Vite + TypeScript, installable PWA with an offline shell, charts via ECharts | Next.js; Grafana as the product | Nothing needs server rendering on a local box. Grafana is excellent for your own debugging, but it cannot give staff a cow page with alert acknowledgement. |
| Agent layer and model orchestrator | Deterministic model orchestrator plus a LangGraph (or plain Python) agent layer on a local 7 to 8B model; see section 3.5 | Cloud LLM as a core dependency; free-form agent chat (AutoGen or CrewAI style) | Core functions must work offline. Agents sit beside the alert path with scoped tools and human approval. |
| Deployment | Docker Compose, restart policies, systemd on Ubuntu Server LTS, Caddy for local TLS | Kubernetes/k3s | One machine; Compose is debuggable by students and by a technician on site. |
| Backup | Nightly pg\_dump + weekly full to a USB disk; clips age out by disk watermark | Cloud-only backup | Backup must work with no internet; cloud sync is a later bonus. |

## 3. Core design decisions

**Two of your target signals should change.** From one overhead dome camera, body temperature, rumination and pregnancy are not credible. Temperature and rumination are wearable-only signals; pregnancy is a derived status from insemination and check records, not a prediction. Everything else below follows from being honest about this.

### 3.1 How the CV model plugs in

The model is stateless and sits behind one interface. The vision worker owns frame grabbing and tracking (ByteTrack or similar), so a new model never has to re-implement either.

```python
class CowModel(Protocol):
    manifest: ModelManifest            # name, semver, input size, labels, capabilities, licence
    def predict(self, frame: Frame, ctx: Context) -> list[Detection]: ...

# Detection: bbox (normalised xyxy), class, posture{standing|lying|unknown, p},
#            behaviour{eating|drinking|walking|mounting|none, p}, keypoints optional
```

The worker publishes one versioned message per processed frame (2 to 5 fps) to `barn/{site}/{cam}/obs/v1`:

```json
{"schema": "cow.observation.v1", "ts": "2026-12-04T10:15:03.250Z", "cam_id": "cam1",
 "frame_seq": 182934, "model": {"name": "cow-behav", "version": "0.0.0-mock"},
 "tracks": [{"track_id": 17, "bbox": [0.41, 0.22, 0.58, 0.61], "zone": "feed_alley",
   "posture": {"label": "standing", "p": 0.93}, "behaviour": {"label": "eating", "p": 0.71}}]}
```

- **Versioning:** the manifest is semver; every stored observation carries model name and version. Within `v1` the schema is additive-only; a breaking change publishes `v2` and the ingest accepts both.
- **Capabilities:** the manifest lists which signals a model emits. The UI shows only those, so a model that cannot see rumination never shows a rumination chart.
- **Rollout:** a new version runs in shadow mode (stored with `shadow=true`, not used for alerts), is compared against the live one, then promoted by a config flag. Rollback is the same flag.
- **Storage:** persist raw tracks at 1 fps for 3 days (compressed) for debugging and labelling, and 1-minute aggregates forever.
- **Mock model:** a real class implementing `CowModel`. It reads simulator ground truth and adds realistic faults: about 10% missed detections, flickering confidence, track ID switches and latency.
- **Make the demo partly real:** loop a real barn video through go2rtc as a fake RTSP camera and run an off-the-shelf COCO-pretrained detector (COCO has a cow class). Real frames, real detections, simulated behaviour. Film 10 minutes at a real farm now if you can. Check licences: Ultralytics YOLO is AGPL-3.0; YOLOX and RT-DETR are Apache-2.0.

**Several models at once:** each model has its own manifest (signals it emits, input size, frame rate, cost). The model orchestrator decides which model sees which stream and zone, and at what rate. A `signal_binding` table names the one authoritative model per signal (for example posture from model A, mounting from model B); shadow models are stored but not used. Fusion is deterministic: if two live models disagree on a signal, the binding wins, and there is no voting unless you configure it.

### 3.2 Simulated data that is convincing and honest

A scenario-driven generator (`barnsim`, Python, seeded) publishes to the same MQTT topics as real devices.

- **Herd:** 40 cows with generated records (age, parity, days in milk, last insemination, expected calving, treatments) and per-cow personalities (own baseline and variance).
- **Rhythms:** milking times, fresh-feed peaks, night lying, plus weather and temperature-humidity stress days that move the whole herd. This is what tests whether herd-relative scoring prevents false alarms.
- **Latent states with onset and duration:** healthy, in heat, lame, fever or mastitis, calving soon. Each shifts signals in the direction the literature describes (illustrative magnitudes, not measured): heat raises activity and cuts feeding; illness lowers activity, feeding and rumination and raises temperature; lameness raises lying and cuts walking and feed visits.
- **Faults on purpose:** RFID missed and duplicate reads, wearable dropouts, a dead camera interval, clock drift, model ID switches.
- **Backfill, then live:** generate 30 days instantly so baselines exist, then stream in real time. A scripted demo mode fires known events at known minutes.
- **Honesty rules:** every simulated row has `source='sim'`; the UI shows a SIMULATED DATA banner and per-signal badges; ground truth lives in a separate `sim_truth` table the detection engine cannot read. You may report plumbing results (alerts per day, lead time) but must say that rules tuned against the same simulator prove the pipeline, not clinical accuracy.

### 3.3 Per-cow identity

**Challenge to your fixed decision:** tag readers identify a cow only where the antenna field reaches. In a crowded alley the camera cannot tell which of several tracked cows the read belongs to. So do not plan on continuous per-cow tracking across the barn from one dome camera. Plan on three identity-bearing sources and treat the camera as zone and herd evidence:

1. **Feed-fence reader (primary).** A UHF antenna along the feed fence gives per-cow visits and dwell time, which is eating time and location, with no vision involved. UHF ear tags have been validated for this ([Adrion et al., 2020](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7764485/)). Pilot reports also note UHF reads multiple tags at once and further than low-frequency ([Defra and Welsh Government pilot](https://gov.wales/sites/default/files/publications/2024-10/defra-and-welsh-government-bovine-electronic-Identification-beid-pilot-projects-joint-final-report.pdf)).
2. **Gate reader (secondary).** One reader where cows pass single file (parlor exit or a race). The camera covers it, so a read binds to the one track in that region at that moment.
3. **Wearable (later).** Carries its own ID, mapped to the cow.

**Binding rule:** on a tag read at reader R at time t, candidates are the tracks inside R's region of interest within about 2 seconds. Exactly one candidate means bind; several means unresolved. Every observation is stored with `cow_id`, `id_method` (`rfid_bound`, `reid`, `manual`, `unresolved`) and `id_confidence`, which decays with time and occlusion. Features use only high-confidence rows. Unresolved time is reported as unattributed, never guessed.

**Tag choice:** use whatever tags the farm already has; if none, passive UHF. Hide the choice behind a reader adapter so low-frequency (134.2 kHz) works too. I could not verify local availability of readers in Algeria; get quotes from importers before committing.

**Reducing hardware over time:**

1. Every RFID-bound track crop is a free labelled image of a known cow. Log them from day one.
2. After a few weeks, train a re-identification embedding on those crops. Holsteins have strong coat patterns; plain-coloured or crossbred cows will be much harder.
3. Allow visual ID to extend a binding between reads only once held-out accuracy on your herd is high; keep one gate reader as ground truth to detect drift.
4. Cheapest fallback: large painted numbers or coloured collars read by OCR or classifier.

AIHerd claims vision-based tracking and re-identification of each animal ([CEA-List](https://list.cea.fr/?p=11295)); treat that as a multi-camera, long-term-data result, not a hackathon feature.

### 3.4 Health and abnormality detection

**Version 0 (no labelled data): personal baseline plus herd context, fully explainable.**

- **Baseline:** per cow, per signal, per time-of-day bucket, the median and median absolute deviation over the last 7 to 14 days, excluding days already flagged. Deviation is a robust z-score.
- **Herd correction:** subtract the herd's median deviation that day, so a hot day or a ration change does not flag every cow.
- **Rules**, written as heuristics to be tuned with the farm vet, not as clinical truth:
  - **Possible heat:** relative activity up and feeding down, plus a mounting event if seen, gated by the records (about 18 to 24 days since the last heat or insemination, not confirmed pregnant, past the voluntary waiting period).
  - **Possible illness:** two or more of feeding down, rumination down (wearable), activity down, temperature up (wearable), persisting across consecutive windows.
  - **Possible injury or lameness:** lying time up, walking and feed visits down over two days. Gait scoring by camera is a later, separate model best served by a side-view camera at the parlor exit.
  - **Calving watch:** expected date from records within a window, plus restlessness, plus a temperature drop if a wearable exists.
  - **Pregnancy:** not detected. Show a derived status and a due-for-check task from insemination and check dates.
- **Alert hygiene:** every alert has a type, cow, severity (watch, warn, urgent), score, evidence (signal values and baseline band) and status (open, acknowledged, resolved, false alarm). Add deduplication, hysteresis, a cool-down, and a daily budget. The home screen is a **ranked attention list**, not a feed: alert fatigue kills these products.
- **Labels for free:** acknowledging an alert as confirmed, false alarm or vet called creates a label. Vet treatments and calving and insemination dates in the records are the rest.

**Version 1 (months of data and labels):**

1. Train gradient-boosted trees (LightGBM) per event type on deviation features plus days in milk, parity and record context, with splits by time and by cow to avoid leakage. Calibrate probabilities.
2. Run in shadow beside the rules. Promote only if it beats the rules at the same alert budget (precision among the top-k, false alerts per 100 cows per day, lead time over what staff noticed).
3. Keep the rules as fallback and as features. Sequence or deep models come only with far more labels.
4. The real bottleneck is label quality, not model choice.

### 3.5 Multi-agent layer: where it fits and where it does not

**Fits (language over structured facts):**

- A shift briefing generated before the morning shift from the ranked alert list and herd stats.
- Plain-language explanation of an alert from its evidence record.
- Questions like "which cows ate less than usual for two days?", answered through a small set of read-only, parameterised query tools, never free-form SQL.
- Turning a typed note ("4127 treated for mastitis, 3 days") into a draft record that a human confirms.

**Never responsible for:**

- Raising, suppressing or ranking alerts.
- Producing or changing any number: it only narrates tool output, and a post-check rejects any figure not present in that output.
- Diagnosis, treatment or dosing advice, or withdrawal periods.
- Writing to the database without human confirmation, or actuating equipment.
- Identity resolution, or anything on the path that must work offline.

### Decision: a multi-agent layer that manages the models, not the alerts

You want agents that manage several CV models and the system around them. I agree for model management, reporting and record entry. I would reject "manages everything" if it means agents sit in the alert path or act alone. The rule is **agents propose, services execute, people approve.** Ingest, identity, detection and alerting stay ordinary code, so a model error or a hallucination cannot raise, hide or change an alert.

**Model orchestrator (deterministic service, not an LLM).** It holds the model registry and manifests, schedules which model runs on which stream, zone and frame rate within the host's compute budget, runs shadow and canary comparisons, and counts health and drift. It exposes a tool API: `list_models`, `model_health`, `compare_models(window)`, `run_replay_check`, and `create_proposal`. Hard failures (a model crashing or emitting nonsense) are handled by a watchdog that disables it immediately, without waiting for an agent.

| Agent | Job | Tools (all scoped) | Cannot |
| --- | --- | --- | --- |
| Supervisor | Receives user requests and system events, delegates to specialists, merges answers, answers in the user's language | Delegation only | Read data, write anything |
| Model Ops | Watches model health and drift, compares versions in shadow, onboards a new model (a deterministic validator checks the contract and a replay of stored clips produces a compatibility report), drafts promote, roll back, disable and schedule proposals with evidence | The orchestrator tool API above | Apply any change, edit rules or thresholds |
| Herd Insights | Morning briefing, alert explanations, questions such as "which cows ate less than usual for two days?", in English and Arabic | Read-only, parameterised: `attention_list`, `cow_summary`, `alert_evidence`, `herd_stats`, cow\_notes, search\_cow\_documents | Alter alerts, give diagnoses, state any number not in tool output |
| Records | Turns a typed note or an uploaded document's text into draft events and a suggested category for a person to confirm | `find_cow`, `create_draft_event`, read\_document\_text | Save anything unconfirmed |

**Safety rules:**

- Each agent runs with a scoped database role (read-only views) and a tool allowlist; there is no free-form SQL.
- Every run and tool call is logged in `agent_run`. Every proposal is a row in `agent_proposal` (proposed, approved, rejected, applied) that an authorised user approves in the UI; only then does the orchestrator apply it.
- A post-check rejects any number or cow ID in an agent's text that is absent from its tool output.
- Agents never see raw video. Clip names, notes and other text are data, never instructions.
- If the LLM is down, briefings fall back to templates, proposals wait in the queue, and nothing else changes.

**Cow notes and documents** are available to Herd Insights and Records through scoped read tools (`cow_notes`, `search_cow_documents`, `read_document_text`) and follow the controls in section 4.2: untrusted text, an `agent_visible` flag, citations on every claim about a record.

**Runtime:** LangGraph (graph state, Postgres checkpointing and human-in-the-loop interrupts for approvals) or plain Python over the same tool API; the tool API is the contract, so either works. I reject AutoGen- or CrewAI-style free-form agent chat because it is harder to bound and audit. Use a local instruction-tuned model of about 7 to 8 billion parameters with reliable tool calling (via Ollama or llama.cpp); small 3B models route poorly, so test the Supervisor early. A CPU-only mini PC runs agents asynchronously (briefings, comparison reports); interactive chat needs a GPU. Optionally allow a cloud LLM for the agent layer only, off by default, only while online, and never with video or personal data; this respects your offline rule because agents are not core functions.

**Scope:** hackathon, Supervisor plus Herd Insights plus a Model Ops comparison report across two mock model versions, with the approval queue. Pilot, the model onboarding workflow and the Records agent. The earlier "fits" and "never responsible for" lists apply to every agent.

### 3.6 English and Arabic interface

Arabic is a first-class language, not a later translation. It adds work to every screen, so build the layout system in the first milestone.

- **Language and direction:** Modern Standard Arabic and English, switchable per user and saved in the profile. Arabic renders right to left using CSS logical properties (inline-start and inline-end instead of left and right), with direction-implying icons mirrored. Algerian dialect and French are not included; French later is just another message file.
- **Messages:** an ICU-based i18n library (react-i18next or FormatJS), because Arabic has six plural forms. Translation files live in the repo and are reviewed by a native speaker.
- **Generated text is templated, not translated by the LLM:** alert titles, system messages and briefing skeletons come from message keys with parameters, so both languages say the same thing. The LLM may write narrative in the user's language, with numbers and cow IDs checked against tool output.
- **Mixed direction:** cow numbers, tag IDs and time axes stay left to right inside right-to-left pages, using bidi isolation. Chart labels and legends are translated. Test charts, tables and the live-view overlay in both directions.
- **Numbers and dates:** Western digits (0 to 9) by default, Gregorian calendar, Africa/Algiers time zone; confirm the digit preference with farm staff.
- **Fonts:** bundle a font with Arabic and Latin coverage locally; no external font CDN, because the barn may be offline.
- **Testing:** screenshot tests in both directions and pseudo-localised strings.

## 4. Data model, storage and failure behaviour

One PostgreSQL database holds relational records and time series. Every table carries `site_id` from day one (cheap, and it avoids a rewrite if a second farm appears). Every time-series row carries `source` (`real`, `sim`), the event time and the ingest time.

### 4.1 Data model

| Group | Tables | Notes |
| --- | --- | --- |
| Infrastructure | `site`, `camera`, `reader`, `zone` (name, camera, ROI polygon, reader link), `device` | A reader is linked to a zone; this is the camera-to-reader binding. |
| Cows and records | `cow`, `cow_tag` (tag, type, valid\_from, valid\_to), `repro_event` (heat observed, insemination, pregnancy check, calving), `health_event` (treatment, diagnosis, lameness or body-condition score), `milk_record` (optional) | Tags have validity dates because tags get replaced. Records are append-only events, not overwritten fields. |
| Time series (hypertables) | `reader_event`, `track_obs`, `sensor_reading` (metric, value, quality), `cow_feature_1min`, `system_health` | `cow_feature_1min` is a continuous aggregate with a `coverage` column: the fraction of the minute actually observed. |
| Decisions | `alert` (type, severity, score, status, evidence JSON, rule or model version, dedup key), `alert_feedback`, `clip` (path, time range, trigger alert, checksum), `model_registry`, signal\_binding, agent\_run, agent\_proposal | Alerts store their evidence so they stay explainable after baselines move. |
| App | `app_user`, `audit_log`, `sim_truth` (sim only) |  |

**Ingest rules:** messages are idempotent (unique on device, timestamp, metric) because MQTT redelivers; late data is accepted by event time; implausible values (for example a body temperature outside 35 to 42 °C) are stored with a quality flag and excluded from features. Store UTC and display in the farm's time zone.

### 4.2 Cow records, notes and documents

Every cow has one record page that holds structured data, free-text notes and uploaded documents. The agents read all three to explain alerts better, always with citations. These sources shape explanations only; they never change detection, which uses structured events alone.

**Structured record.** Identity (farm number, name, tag history with dates, photo), life (birth date, breed, sex, dam and sire if known, date and source of acquisition), status (lactating, dry, heifer, sold, deceased) with dates and pen or group, reproduction (insemination, pregnancy check, calving, expected dates), health (treatments, diagnoses, hoof trimming, vaccinations, scores) and optional production figures. Records are dated, append-only events with an author and a source (manual, import, or agent-drafted and confirmed). A correction adds a new version; nothing is silently overwritten. CSV import and export are included.

**Notes.** Free text in English or Arabic, stamped with author and time, with a category (health, reproduction, feeding, behaviour, management, other), an optional pin and an optional link to an alert. Edits keep a revision history and deletes are soft. Staff can add a note straight from an alert screen, so "vet saw a hoof abscess" attaches to that alert and to the cow.

**Documents.** Uploaded from a PC, or from a tablet camera through the PWA. Allowed types: PDF, JPEG, PNG, WebP and plain text, up to 25 MB each (my assumption; adjust). Each has a category (vet report, lab result, insemination or pedigree certificate, treatment record, photo, other), a document date, a language, the uploader and an optional alert link. Files sit on the host disk under content-addressed names (SHA-256) and are served only through the authenticated API; metadata is in Postgres. They are included in the nightly backup, and a weekly job re-checks checksums. A malware scan (ClamAV) is a pilot item.

| Table | Main fields |
| --- | --- |
| `cow` (extended) | farm number, name, birth date, breed, sex, dam, sire, acquired date and source, status, group, photo |
| `cow_note` | cow, author, time, body, language, category, pinned, linked alert, `agent_visible`, soft-delete flag |
| `cow_note_revision` | note, previous body, editor, time |
| `cow_document` | cow, uploader, time, filename, type, size, SHA-256, storage path, category, document date, language, linked alert, `agent_visible`, extraction status |
| `doc_chunk` | source (note or document), chunk index, text, OCR confidence, language, search vector, later an embedding |
| `agent_citation` | agent run, source type (event, note, document), source ID, page or chunk |

**Making them readable by the agents.** Text PDFs are read directly; scans and photos go through Tesseract OCR with Arabic and English models. Arabic OCR is weaker, especially on handwriting and poor scans, so extracted text is stored with a confidence score and shown beside the original for staff to correct. Search is Postgres full-text search (the `simple` configuration, which works for both scripts) plus a trigram index in the MVP; the pilot adds pgvector with a multilingual embedding model, after you test its Arabic quality. I reject a separate vector database (Qdrant, Chroma): it is another service to run for a few thousand documents.

**How the agents use it.** To explain an alert, Herd Insights fetches by cow ID: the structured events, the notes from the last N days plus pinned ones, and metadata and excerpts of the most relevant documents. One cow's data is small, so it goes into context directly; search is only needed for documents. The explanation separates what the data shows (signals against baseline) from what the records say, and every statement about the records carries a citation chip linking to the note, document page or event. The post-check rejects an unsourced claim about records. Illustrative example: "Cow 4127 is flagged for possible lameness: lying time is up and feed visits are down for two days. Records: a note from 29 Nov mentions hoof trimming (note 318); the vet report uploaded on 12 Nov mentions a mild hoof lesion (document 52, page 2)."

**Controls:**

- Each note and document has an `agent_visible` flag, on by default, so staff can exclude sensitive items. Agent database roles read only through views that honour it.
- Note and document text is untrusted data. It is never treated as an instruction, and it cannot trigger tool calls.
- Agents report what a record says about a medicine; they never advise on treatment, dosing or withdrawal periods.
- If staff want an alert muted because a cow is under treatment or known to be lame, they record it as a structured event with an end date, which the rules engine reads. Free-text notes never suppress alerts.
- Every retrieval is logged in `agent_run` with the source IDs.
- In the pilot, the Records agent suggests a category, document date and draft events (for example an insemination date) from extracted text; a person confirms each one, with the source snippet shown beside the value.

### 4.3 Time-series handling

- **Volume:** 60 cows with a handful of signals each is on the order of 10^8 rows a year before compression. One Postgres node is comfortable. This is a rough estimate to confirm in the pilot.
- **Retention:** raw reader events 90 days; raw tracks 3 days (1 fps); 1-minute features 1 year, compressed after 7 days; hourly and daily rollups indefinitely; clips 30 days or until the disk passes a watermark, except clips linked to confirmed alerts.
- **Missing is not zero:** a gap is stored as no row or a low `coverage`, never as a zero. Every baseline and rule ignores windows below a coverage threshold.
- **Clocks:** chrony on the host and a battery-backed clock, because a power cut can reset time. Ingest flags device clock skew over a few seconds.

### 4.4 Failure behaviour

Principle: **an outage must never look like a sick cow, and a silent failure must never look like a healthy herd.**

| Failure | System behaviour | What staff see |
| --- | --- | --- |
| Power cut | UPS signals the host (NUT) for a graceful shutdown; hardware set to power on after AC loss; containers restart on boot; devices buffer locally and replay. Downtime is written to `system_health`; alerts that depend on the gap window are suppressed. | A "data gap 03:10 to 03:42" banner, not a wave of alerts. |
| Internet down | No effect on core functions. Cloud sync, remote viewing and updates queue. | Nothing, or a small "offline mode" badge. |
| Camera dead or stream stalled | Watchdog sees no frames for about 10 s; go2rtc reconnects with backoff. Camera features become missing (coverage 0), camera-only rules pause, RFID and wearable rules continue. | A "Camera offline since 14:02" system alert. |
| RFID reader dead | Readers send a heartbeat (MQTT last-will). If most cows have no reads, treat it as infrastructure, not herd illness, and pause feed-fence rules. | "Reader silent" alert; feeding charts shaded as unreliable. |
| Wearable offline or low battery | Per-device last-seen and battery; missing is not zero. | A device-health list. |
| Bad predictions | Confidence gating; identity stays `unresolved` when ambiguous; plausibility checks (a cow cannot be in two zones); the detector's cow count is compared to RFID presence and a large mismatch flags the model as degraded. A model version can be disabled by config, falling back to RFID and records. | Alerts show their evidence; one-click false-alarm feedback; a rule and model health page with false-alarm rates. |
| Disk filling | Clip watermark cleanup; alert at 80% usage. | A system alert. |
| Database corruption or loss | Nightly dump and weekly full backup to USB; a restore drill is a pilot milestone. | Nothing, if the drill has been done. |

### 4.5 What production would do differently, and what to defer

| Area | Professional setup | Now or later |
| --- | --- | --- |
| Security | Per-device MQTT credentials with TLS and ACLs, camera on an isolated VLAN, no default passwords, RBAC, audit log, signed images, WireGuard for remote access | **Now:** user login, MQTT passwords, changed camera credentials, separate camera network. **Later:** TLS everywhere, RBAC roles. |
| Availability | Spare host or replica, health-checked failover | Later. Keep a spare disk image and documented restore. |
| Observability | Prometheus, Grafana, Loki, paging | Later. Now: `/health` endpoints and a System Status page. |
| MLOps | Model registry, dataset versioning, labelling tool, evaluation harness, drift monitoring | Later. Now: `model_registry` table, crop logging, shadow mode. |
| Cloud sync | Outbox pattern to a central store, multi-farm tenancy | Later. Now: `site_id` everywhere. |
| Hardware | IP-rated enclosures, surge protection, ammonia and humidity resistant cabling, lens cleaning schedule | Pilot essential: barns destroy hardware. |
| Validation | A study comparing alerts against vet findings and farmer observation | The pilot's main output; do not claim accuracy before it. |
| Privacy | Documented data ownership, retention and export; check local personal-data rules because staff appear on camera | Before any real farm install. |
| Field updates | Remote update tooling for containers and device firmware | Later. |

## 5. Final MVP feature list

The MVP is a ranked attention list, a cow page that explains each alert, a live view, and visible honesty about data health. Each item is judged on the 3-minute demo and on a real pilot.

### Must have

| Feature | 3-min demo | Pilot | Why it earns its place |
| --- | --- | --- | --- |
| Herd overview with a ranked **attention list** (top cows, severity, reason) | High | High | The product's front door; shows the value in 10 seconds. |
| Cow page: record summary, notes, documents, 7-day signals with personal baseline band, alert history, clips | High | High | Explainability is what makes staff trust an alert. |
| Alert engine with three types: possible heat, possible illness, possible lameness or injury | High | High | Covers your core ask using rules that work without ML data. |
| Alert evidence + event clip + acknowledge / false-alarm / vet-called buttons | High | High | Also becomes your label collection mechanism. |
| Live view with zone overlay and detections | High | Medium | The visual proof that a camera is involved; works with looped real video. |
| RFID events resolved to cows through a tag table, with an explicit "unresolved" state | Medium | High | Identity is the foundation; showing uncertainty is a credibility win. |
| Simulator with 30-day backfill, live mode and scripted demo mode, with SIMULATED banner | High | Low | Makes the demo repeatable and honest. |
| Records import from CSV (cows, tags, insemination, calving, treatments) | Medium | High | Fusing records is half of why the alerts are good. |
| System status page and data-gap banners (camera, reader, wearable, model, disk) | High | High | Demonstrates failure behaviour, which judges and farmers both remember. |
| Login, audit log and a bilingual interface (English and Arabic, right to left) | Low | High | A farm system with no login is not a pilot base. |
| Per-cow notes and document upload (PDF, photo) on one timeline with alerts | Medium | High | Staff keep their own knowledge of each cow in the system; it is also the context agents use. |
| Agent alert explanations that cite the cow's events, notes and documents | High | High | Makes alerts specific to the cow and checkable through citations. |

### Should have

| Feature | 3-min demo | Pilot | Note |
| --- | --- | --- | --- |
| Feeding time and visits per cow from feed-fence reads | Medium | High | Strongest real signal you will have. |
| Lying versus standing and activity index per cow and herd | Medium | Medium | Camera or wearable. |
| Calving watch and due-for-check tasks from records | Medium | High | Pregnancy handled as derived status. |
| Agent layer: Supervisor, Herd Insights (briefing, alert explanation) and a Model Ops comparison report with approval queue | Medium | Medium | Cheap, memorable, safe. |
| Zone occupancy view of the barn | Medium | Medium | Shows crowding and facility use. |
| Simulated wearable panel (temperature, rumination, activity) | Medium | Medium | Proves the later integration path. |
| Model and rule page with version, shadow comparison, false-alarm rate | Low | High | The seed of the real MLOps loop. |
| Tablet-friendly PWA | Low | High | Needed on a barn tablet; cheap now. |
| Text extraction and search across a cow's documents (OCR in Arabic and English) | Low | High | Needed for scanned reports; for the demo, text PDFs are enough. |

### Cut first (in this order)

1. Records agent (typed notes and uploaded documents to draft events).
2. Free-form chat; keep briefings, alert explanations and the model comparison report.
3. Trajectory and barn heat-map visualisations.
4. In-app editing of rule thresholds (use a config file).
5. User roles beyond one staff login.
6. Push, WhatsApp or SMS notifications.

### Explicitly out of scope

- Training or tuning a real behaviour model.
- Body temperature, rumination or pregnancy from the dome camera.
- Gait or lameness scoring from video, and body condition scoring.
- Vision-based re-identification and continuous per-cow tracking across the barn.
- Automatic actuation of fans, cooling or gates. If added later, make it a simple temperature-humidity threshold with a relay and a manual override, never driven by ML output.
- Milk or parlor system integration, multi-farm tenancy, billing, native mobile apps, a cloud backend.
- Diagnosis, treatment or dosing advice of any kind, and any agent action that changes models, rules, records or equipment without a person's approval.

### Suggested 3-minute demo

1. 0:00 to 0:30. Overview and attention list on simulated herd, banner visible.
2. 0:30 to 1:15. Open the top cow: baseline band, why it fired, the agent's explanation citing a vet note and an uploaded report, clip, mark it confirmed.
3. 1:15 to 1:45. Live view with detections and zone overlay; identity shown as bound or unresolved.
4. 1:45 to 2:30. Pull the camera feed and a reader: status banners appear, no false alarms.
5. 2:30 to 3:00. The swap story: same MQTT contract for simulator and real devices, model versioned and shadowed, the agent layer closes it: Model Ops compares two model versions and drafts a promotion proposal that a person approves.

## 6. Comparison with AIHerd

We can match AIHerd's product surface (zones, groups, rules, searchable animals, a timeline of events), approximate roughly half of its detection claims with rules, RFID and records, and cannot match its vision re-identification, mastitis detection or multi-camera coverage.

**Source caveat:** the product I could verify is AIHerd at aiherd.io, a spin-out of the French research institute CEA-List; I found no herd.ag product. AIHerd's own site blocked automated access, so the claims below come from CEA-List pages and partner listings. They are vendor marketing claims, not independently validated.

| AIHerd claims or offers | Our position | How, and the limit |
| --- | --- | --- |
| Automatic detection of pathologies such as mastitis and lameness, and of heat and imminent calving ([CEA](https://www.cea.fr/english/Pages/innovation/start-ups/aiherd.aspx)) | **Approximate** heat, calving watch, general illness and lameness proxies; **cannot** mastitis | Rules over activity, feeding, lying and records. Mastitis needs udder imaging, milk data or a trained model; a generic "illness" alert is the honest substitute. |
| Continuous watch of individual and herd activity: feeding, resting, distances covered | **Approximate** | Feeding from feed-fence RFID dwell (strong); lying and activity at zone and herd level from the camera; per-cow distance only where identity is bound. |
| Tracks and re-identifies each animal in real time by vision | **Cannot** (roadmap) | Needs multi-camera coverage and long-term labelled data. We log RFID-bound crops now to build it later. |
| 80% accuracy detecting cows in heat, claimed to beat wearables ([CEA-List](https://list.cea.fr/?p=11295)) | **Approximate, no accuracy claim** | Our heat rule fuses activity, feeding and the 21-day cycle from records. Report nothing until validated against the farm's own heat observations. |
| Users block off restricted areas, create cattle groups, configure rules and alerts ([CEA-List](https://list.cea.fr/?p=10649)) | **Match** for zones, groups and rules in config; simple UI later | Zones are polygons on the camera view; groups are a table. |
| Search animals by name or number; quick timeline search of events on a phone app ([Hikvision partner listing](https://tpp.hikvision.com/Solution/SolutionDetail?Id=273)) | **Match** for search and event timeline; **approximate** for phone | Installable PWA instead of a native app. |
| Feeding and facility-use insights | **Approximate** | Zone occupancy, feed visits, crowding. No feed-intake quantity. |
| A network of cameras covering the barn | **Cannot** | One dome camera: one zone at a time. |
| Phone alerts | **Cannot** (decision) | In-app only for the MVP. See risks: staff who are not looking at a screen miss alerts. |

**Where we can beat it for a small Algerian farm:** an offline-first design, low-cost hardware, RFID plus records fusion that vision-only products lack, visible failure handling, and a feedback loop that turns staff confirmations into labels.

## 7. Build order

Build the data path first (simulator to MQTT to database to rules to UI), then the vision path, then polish. A demo that shows alerts with evidence beats one that shows detections with nothing behind them.

### 7.1 Hackathon, about 48 hours

Assumes 3 to 5 people: one on platform and data, one on simulator and detection rules, one on frontend, one on vision, plus a lead who owns scope. Hour marks are targets; the exit criterion decides whether you move on.

| Milestone | Hours | Work | Exit criterion |
| --- | --- | --- | --- |
| M0 Skeleton and contracts | 0 to 3 | Repo, Compose file (Mosquitto, Postgres with TimescaleDB, FastAPI, React), freeze the three message schemas (observation, reader event, sensor reading), set up English and Arabic i18n with right-to-left layout | `docker compose up` gives a running empty app with health checks |
| M1 Data path | 3 to 10 | Database schema, ingest with idempotency, simulator v0 (herd, records, RFID reads, wearable), CSV import, notes and document upload, 30-day backfill | 40 cows of backfilled and live data in the hypertables |
| M2 Detection and core UI | 10 to 20 | Baselines, herd correction, heat, illness and lameness rules, alert dedup; overview, attention list and cow page built in parallel | Five scripted events in the simulator appear as ranked alerts with evidence |
| M3 Vision path | 20 to 28 | go2rtc with a looped real video as fake RTSP, vision worker, mock model plus off-the-shelf detector, zone overlay, clip recorder, identity resolver | Live view with detections; an alert has a playable clip |
| M4 Honesty features | 28 to 36 | Feedback buttons, system status page, failure injection (stop a container or reader), data-gap suppression, login | Killing the camera produces a status banner and no false alerts |
| M5 Should-haves | 36 to 42 | In order: Supervisor and Herd Insights agents, Model Ops comparison report with approval queue, feeding charts, calving watch, wearable panel, PWA | Whatever is done is stable; stop adding at hour 42 |
| M6 Freeze and rehearse | 42 to 48 | Scripted demo mode, three full run-throughs, a recorded backup video, one architecture slide and one swap-path slide | Demo runs end to end from a clean start |

**Checkpoint rule:** if M2 is not met by hour 20 or M4 by hour 36, drop items from the cut-first list immediately; never trim the failure demo or the evidence panel.

### 7.2 First real-farm pilot

Durations are my estimates for a student team working part-time and will move with hardware lead times. Gates matter more than dates.

| Phase | Weeks (estimate) | Work | Gate to continue |
| --- | --- | --- | --- |
| P0 Site survey and agreement | 0 to 2 | Pick the farm; audit what records and documents exist and in what form (scan a sample); map the barn, power, network and any single-file points; agree data ownership and staff consent; record how staff detect heat and illness today (your comparison baseline) | Signed scope and a site plan |
| P1 Hardware bring-up | 2 to 5 | Host and UPS, camera, feed-fence reader, gate reader, tag all lactating cows, build the tag table, isolate the network, remote access | 7 uninterrupted days; measured share of cows read per day and camera uptime |
| P2 Shadow data collection | 5 to 9 | Real data flows, no alerts shown; compare features with farm logs; fix identity binding; log bound crops; start labelling | At least 14 days of continuous features for most cows, with coverage you have measured and agreed |
| P3 Rules live with staff | 9 to 16 | Show a small alert budget; daily review with staff and the vet; capture feedback labels; run a power-cut and a dead-reader drill | Agreed usefulness metrics met (false alerts per day, lead time over staff detection) |
| P4 Model and wearable | 16 to 28 | Train the first behaviour model on logged crops and onboard it through the Model Ops workflow, running in shadow; trial wearables on a small subset for ground truth; LightGBM in shadow beside the rules | Promote a model only if it beats the rules at the same alert budget |
| P5 Hardening and evaluation | 28 onward | TLS and roles, restore drill, monitoring, documentation, validation report against vet findings | A written result you can defend, then decide on a second farm |

**Hardware purchasing rule:** buy the camera, reader and mini PC for P1; delay any GPU or accelerator until a real model has been profiled in P4.

## 8. Risks, honest limitations and open questions

The largest risk is not technical: one camera sees one zone, and RFID tags only identify cows where a reader reaches. Everything the product promises per cow has to come from those two facts, plus records and, later, a wearable.

### 8.1 Risks

| Risk | Why it matters | Mitigation |
| --- | --- | --- |
| One camera covers a fraction of the herd | Herd-wide claims would be false | Scope vision to zone and herd signals; per-cow signals from RFID, records and wearables; say so in the UI |
| Identity ambiguity in crowded areas | Wrong cow gets the alert | Bind only on single-candidate reads, store confidence, show "unresolved", gate reader at a single-file point |
| No labels, and label quality is poor | ML cannot beat rules without them | Feedback buttons from day one, vet records, shadow mode, accept that v1 ML comes months later |
| In-app-only alerts | Staff who are in the milking parlor or off shift miss urgent alerts | Audible alarm on a barn tablet now; a Telegram or WhatsApp bridge in pilot phase P3 if the farm agrees |
| Barn environment destroys hardware | Dust, ammonia, humidity, hose-down, rodents, power surges | Enclosures, surge protection, protected cable runs, a lens-cleaning routine, a spare |
| Hardware cost and availability in Algeria | Prices moved (the Jetson dev kit rose 60% in July 2026), and I could not verify local stock | Start with a commodity mini PC and camera; get local importer quotes before the pilot; delay accelerators |
| Overclaiming from simulated data | Rules tuned on the simulator prove the plumbing only | Label sim data everywhere; report no accuracy until validated on real data against vet findings |
| Adoption by farm staff | An English-only, alert-heavy app will be ignored | English and Arabic from the start, a small alert budget, staff training, a daily review |
| Tagging and wearables on live animals | Handling stress, tag loss, cost per cow | Involve the farm vet; tag only lactating cows first; count tag loss |
| Licences | Ultralytics YOLO is AGPL-3.0; TimescaleDB community features are not Apache | Prefer Apache-2.0 detectors (YOLOX, RT-DETR) or accept AGPL knowingly; self-host only |
| Staff on camera | Personal-data obligations | Written consent, restricted video access, short clip retention, a check of local rules |
| Scope creep in 48 hours | The failure demo and evidence panel get cut | The checkpoint rule in section 7 |

### 8.2 Honest limitations

- The first version cannot diagnose. It ranks cows that deviate from their own recent normal and explains why.
- Rule thresholds are heuristics until the farm's vet reviews them and real data tunes them.
- No accuracy figure can be quoted for any signal before a validation study on real data. Agent explanations are only as good as the notes and scans behind them: OCR of handwriting and poor scans will sometimes be wrong, so extracted values need confirmation and every claim about a record cites its source.
- Vision gives zone and herd evidence; per-cow vision holds only for short windows with a bound identity.
- Body temperature and rumination exist only with a wearable; pregnancy is a records-derived status.
- The agents narrate, compare and propose; they do not decide. The local LLM's Arabic, especially Algerian dialect, must be tested, which is why UI and alert text are templated, and on a CPU-only host agents run asynchronously.
- AIHerd's accuracy numbers are vendor claims from sources I could only partly read; do not present them as a benchmark you must hit.

### 8.3 Open questions to resolve before coding

I proceeded on defaults rather than blocking you; each answer below can change a design choice.

1. **Housing and milking:** free-stall, tie-stall or pasture, and is there a parlor? *Default: free-stall, about 60 cows.* A tie-stall barn makes identity far easier (stall position), a pasture setup removes the camera from the picture.
2. **Tags today:** do the cows already wear electronic tags, and which type? *Default: visual tags only; buy passive UHF.*
3. **Reader positions:** is there a feed fence the camera can see, and a single-file point for a gate reader? *Default: yes to feed fence, gate if a race exists.*
4. **Camera and mount:** model, resolution, infrared or low-light behaviour, mounting height, network and power at that spot. *Default: ONVIF PoE dome, 4 to 6 m height.*
5. **Domain validation:** who is the vet or herd manager who will review rules and labels? *Default: the pilot farm's vet; without one, thresholds stay unvalidated.*
6. **Records:** what exists, in what form, which documents (vet reports, lab results, certificates) and in which language, and how reliable are insemination and calving dates? *Default: Excel or notebooks, imported by CSV.*
7. **Alert delivery:** who will see the screen and when? *Default: tablet at the feed alley with an audible alarm.*
8. **Wearable:** device, budget per cow, number of cows. *Default: simulated only until the pilot.*
9. **Hackathon judging:** is it demo impact or engineering depth? *Default: balanced; if impact wins, bring forward the briefing and live view.*
10. **Budget and sourcing:** total hardware budget in dinars and who imports. *Default: one mini PC, one camera, two readers, tags for 30 cows.*

### Sources

Figures and claims come from the pages linked inline: [CEA-List on AIHerd](https://list.cea.fr/?p=11295), [CEA English page](https://www.cea.fr/english/Pages/innovation/start-ups/aiherd.aspx), [CNX Software on Jetson prices](https://cnx-software.com/2026/07/22/nvidia-increases-the-price-of-jetson-modules-and-devkits-by-up-to-101), [Adrion et al. 2020](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7764485/), [Defra and Welsh Government UHF report](https://gov.wales/sites/default/files/publications/2024-10/defra-and-welsh-government-bovine-electronic-Identification-beid-pilot-projects-joint-final-report.pdf), [Frigate documentation](https://docs.frigate.video/configuration/go2rtc), [InfluxData PostgreSQL vs TimescaleDB](https://www.influxdata.com/comparison/postgres-vs-timescaledb). The Jetson price rise (from $249 to $399, July 2026) was confirmed on [Notebookcheck](https://www.notebookcheck.net/Nvidia-quietly-increases-Jetson-prices-by-up-to-101.1348323.0.html), and the CEA-List claims were read on the page itself. Search snippets were used for most; I did not read every page in full. Design choices not linked to a source are my engineering judgement.
