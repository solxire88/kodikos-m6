# Architecture overview

Source: brief §2. Everything core runs on one edge host in Docker Compose. Devices and the simulator publish to one MQTT broker on the same topics; a single ingest path writes to PostgreSQL; detection and the API read from it. Agents sit beside the system, never in the alert path.

## Component diagram (from the brief)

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

## Module map

Which module implements which box. Arrows between modules are always a contract (MQTT topic, HTTP route, or DB table/view), never a code import.

| Box in the diagram | Module | Talks through |
| --- | --- | --- |
| Mosquitto MQTT, PostgreSQL + TimescaleDB, go2rtc, Caddy, backups | `infra` | — |
| Tables, views, roles, NOTIFY | `db` | `contracts/db/` |
| Simulator | `simulator` | MQTT (all v1 topics) |
| Ingest + identity resolver | `ingest` | MQTT in, DB tables out |
| Detection engine | `detection` | DB in, `alert` + `NOTIFY alert_changed` out |
| FastAPI REST + SSE | `api` | `contracts/http/openapi.yaml`, DB, orchestrator tool API |
| Web app | `web` | HTTP API only; go2rtc WebRTC for live view |
| Vision worker, CowModel adapters, clip recorder | `vision` | go2rtc RTSP in; MQTT observations, `clip` rows out |
| Model orchestrator | `orchestrator` | DB, tool API (HTTP) |
| Agent layer | `agents` | API agent-tool routes, orchestrator tool API, LLM endpoint |
| Document text extraction (brief §4.2) | `docs-worker` | DB (`cow_document` → `doc_chunk`) |
| RFID readers, wearable | `edge-devices` | MQTT (reader + device topics) |

## Data paths

| Path | Flow |
| --- | --- |
| Identity and feeding | reader → MQTT `reader/*/read/v1` → ingest (tag → cow, binding rule) → `reader_event`, `track_obs.cow_id` |
| Vision | camera → go2rtc → vision → MQTT `cam/*/obs/v1` → ingest → `track_obs` |
| Alerts | detection reads features + records → `alert` → `NOTIFY alert_changed` → api SSE → web |
| Health | every component → MQTT `health/*/v1` → ingest → `system_health`, `data_gap` → api `/system/status` → web banners |
| Agents | web → api → agents (tools via api + orchestrator) → `agent_run`, `agent_proposal` → person approves in web → orchestrator applies |
| Documents | web upload → api (SHA-256 store) → `cow_document` → docs-worker → `doc_chunk` → agent search tools |

Decisions behind these choices: [`decisions/`](decisions/).
