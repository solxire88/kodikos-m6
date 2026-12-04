# Glossary

| Term | Meaning |
| --- | --- |
| **Attention list** | The ranked home-screen list of cows that need a look, ordered by severity then score. Produced by `detection`, never by an agent (brief 3.4). |
| **Alert budget** | Maximum alerts shown per day; protects staff from alert fatigue. |
| **Alert hygiene** | Deduplication, hysteresis, cool-down and the daily budget applied to every alert. |
| **Baseline (personal)** | Per cow, per signal, per time-of-day bucket: median and MAD over the last 7–14 days, excluding flagged days. |
| **Binding rule** | On a tag read at reader R at time t, the candidates are tracks inside R's ROI within ~2 s. Exactly one ⇒ bind; several ⇒ unresolved (brief 3.3). |
| **Bound identity** | A track or observation linked to a cow by the binding rule (`id_method = rfid_bound`). |
| **Canary** | A model version serving a small share of live decisions before full promotion. |
| **Capabilities** | Signals a model emits, listed in its manifest. The UI shows only charts for available capabilities. |
| **Citation** | A link from an agent's statement to its source (event, note, document page, alert). Stored in `agent_citation`. |
| **Coverage** | Fraction of a minute (or window) actually observed, 0..1. Windows below a threshold are ignored by baselines and rules. |
| **Data gap** | A period with no data from a component (camera, reader, host). Shown as a banner; alerts depending on that window are suppressed. |
| **Dead letter** | A message that failed validation; counted and logged, never written. |
| **Edge host** | The fanless mini PC on a UPS in the barn that runs the whole stack. |
| **Feed-fence reader** | UHF RFID antenna along the feed fence; primary identity source and feeding signal. |
| **Gate reader** | RFID reader at a single-file point (parlor exit or race) where a read binds to one track. |
| **Herd correction** | Subtracting the herd's median deviation per day, so a hot day or ration change does not flag every cow. |
| **Hypertable** | A TimescaleDB table partitioned by time. |
| **id_confidence** | 0..1 confidence in a cow identity; decays with time since binding and with occlusion. |
| **Ingest time / event time** | `ingest_ts` is when we stored a row; `ts` is when it happened. Late data is stored by event time. |
| **Last-will** | MQTT message the broker publishes for a device that disconnects uncleanly; we use it to detect dead readers. |
| **Manifest** | JSON description of a model: name, semver, input, fps, labels, capabilities, licence (`model-manifest.schema.json`). |
| **Message key** | i18n identifier (`alert.heat.title`) plus parameters; APIs return these instead of English text. |
| **Mock model** | A real `CowModel` implementation that reads simulator ground truth and adds realistic faults. |
| **Post-check** | Validation that rejects any number or cow ID in an agent's text that is absent from its tool output. |
| **Proposal** | A change drafted by an agent (`agent_proposal`), applied only after a person approves it. |
| **ROI** | Region of interest: a normalised polygon on the camera image defining a zone. |
| **Shadow mode** | A model version runs and its output is stored (`shadow = true`) but never used for alerts; compared against live before promotion. |
| **Signal binding** | Which single model is authoritative for each signal (`signal_binding`). Deterministic fusion: the binding wins. |
| **Sim truth** | Simulator ground truth (`sim_truth`): latent states, scripted events, faults. Detection must never read it. |
| **source** | `real` or `sim` on every message and time-series row. |
| **Suppression** | Structured mute of an alert type for a cow until an end date (`alert_suppression`). Notes never suppress alerts. |
| **Unresolved** | Identity state when a read cannot be bound to exactly one track. Reported as unattributed time, never guessed. |
| **Watchdog** | Orchestrator component that disables a crashing or nonsensical model immediately. |
| **Wave** | Group of modules that can be built in parallel (0: foundation, 1: parallel with fakes, 2: depends on Wave 1 tool APIs). |
