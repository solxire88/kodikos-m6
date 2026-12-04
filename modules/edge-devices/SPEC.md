# edge-devices — spec

Traces to `docs/brief/00-brief.md`: §3.3 (tag choice, reader adapter), §1 (wearable publishes straight to MQTT), §4.4 (reader dead), §7.2 P1.

## Purpose

Real-device adapters for the pilot: UHF and LF RFID readers, a reader simulator over serial/TCP, heartbeat and last-will, and a wearable publisher stub.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Must | RFID events resolved to cows through a tag table, with an explicit "unresolved" state |
| Should | Simulated wearable panel (temperature, rumination, activity) |

## Acceptance criteria

- [x] One adapter interface; UHF (EPC) and LF (FDX-B 134.2 kHz) implementations behind it.
- [x] Reads are de-duplicated within a short window into one `reader.event.v1` with `read_count`.
- [x] Heartbeat every 30 s; last-will set on connect; local buffering and replay after an outage (tested with a fake client and against a real Mosquitto; a killed process produces the retained `offline` will)
- [x] Works against the built-in reader simulator with no hardware.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [x] (Should) Reader adapter interface + reader simulator (serial/TCP). Serial uses `pyserial` (`SerialSource`); not run against a real port
- [ ] (Should) UHF EPC adapter (vendor protocol TBD, see open questions). Done: UHF adapter on a generic line protocol. Not yet: a real vendor protocol and a real reader test
- [ ] (Should) LF FDX-B adapter. Done: FDX-B adapter on a generic line protocol. Not yet: a real vendor protocol and a real reader test
- [x] (Should) Heartbeat, last-will, local buffer + replay
- [x] (Should) Wearable publisher stub on device topics
- [ ] (Cut) Firmware for ESP32 boards

## Standalone dev mode

The reader simulator speaks the same serial/TCP framing as the adapters; tests run adapter ↔ simulator in-process and assert on `FakeBroker` messages.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=edge-devices` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [x] `make test MODULE=edge-devices` and `make lint` green
- [x] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [x] README (maturity badge) and this SPEC (task checklist) updated
- [x] Fixtures committed under `fixtures/`
- [x] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [x] Known gaps listed below

### Known gaps

- **No real reader was ever connected.** The adapters speak one documented line protocol (`UHF,<epc>,<rssi>[,<antenna>]`, `FDXB,<15 digits>[,<antenna>]`, see `adapter.py`), because local reader availability and vendor protocols are unverified (brief 3.3). A real reader needs its own adapter class or a converter in front. Until one is tried, "real readers" is not done.
- **Runs as a service now, never on a real reader.** `barn-edge-devices run` (the container's command) connects to Mosquitto with the will set first, reads a TCP or serial source (`READER_TCP` or `READER_PORT`, or `READER_KIND=sim` for the built-in simulator), and reconnects the reader with 1 to 30 s backoff. `READER_KIND` is `uhf`, `lf` or `sim`. Serial and a vendor protocol are untested without hardware. `Reconnecting` is the only place that retries; a lost broker is the buffer's job.
- **The runner calls `tick` about once a second** and reads the byte source with a 0.25 s timeout. `HEARTBEAT_S` is a constant (30), not an env setting.
- **Dedup rules are constants:** reads of one (antenna, tag) closer than 2 s form one event; a pass is cut every 10 s of continuous presence, so a cow dwelling at the feed rail yields one event per 10 s (`read_count` tells how many raw reads). Event `ts` is the first read, `rssi` the strongest.
- **LF has no signal strength:** the FDX-B adapter reports a fixed `rssi` of -60 dBm (configurable). Anything downstream that weighs RSSI should not trust it for LF tags.
- **Buffer is memory only:** up to 10 000 queued messages, oldest dropped first and counted (`dropped`); a restart during an outage loses the queue. Only the newest retained status per topic is replayed, first.
- **The wearable is a stub** (simulated temperature, activity, rumination; `source: sim`). No ESP32 firmware (Cut).
- **`reason_key: device.connection_lost`** in the last-will is not in the web catalog yet.
- The broker test runs only with `TEST_MQTT_HOST` set (and `TEST_MQTT_PORT`, `TEST_MQTT_USER`, `TEST_MQTT_PASSWORD`).
