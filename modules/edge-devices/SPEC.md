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

- [ ] One adapter interface; UHF (EPC) and LF (FDX-B 134.2 kHz) implementations behind it.
- [ ] Reads are de-duplicated within a short window into one `reader.event.v1` with `read_count`.
- [ ] Heartbeat every 30 s; last-will set on connect; local buffering and replay after an outage.
- [ ] Works against the built-in reader simulator with no hardware.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Should) Reader adapter interface + reader simulator (serial/TCP)
- [ ] (Should) UHF EPC adapter (vendor protocol TBD, see open questions)
- [ ] (Should) LF FDX-B adapter
- [ ] (Should) Heartbeat, last-will, local buffer + replay
- [ ] (Should) Wearable publisher stub on device topics
- [ ] (Cut) Firmware for ESP32 boards

## Standalone dev mode

The reader simulator speaks the same serial/TCP framing as the adapters; tests run adapter ↔ simulator in-process and assert on `FakeBroker` messages.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=edge-devices` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=edge-devices` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Skeleton only: no business logic yet.
