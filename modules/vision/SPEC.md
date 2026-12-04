# vision — spec

Traces to `docs/brief/00-brief.md`: §3.1 (CV model plug-in), §2 (go2rtc, clip recorder, ONNX Runtime), §4.4 (camera dead, bad predictions), §7.1 M3.

## Purpose

Vision worker: grab frames from go2rtc, track (ByteTrack-style), map tracks to zone ROIs, run models through the `CowModel` adapter (mock + off-the-shelf detector), publish observations and record clips.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Must | Live view with zone overlay and detections |
| Must | Alert evidence + event clip + acknowledge / false-alarm / vet-called buttons |

## Acceptance criteria

- [ ] Mock adapter implements `CowModel`, reads sim truth and adds ~10% misses, confidence flicker, ID switches and latency.
- [ ] Every published observation validates and carries model name/version and `shadow`.
- [ ] No frames for ~10 s ⇒ `system.health.v1` with status `down` for the camera.
- [ ] An alert-triggered clip (±10 s) is cut with stream copy and recorded with its SHA-256.
- [ ] The off-the-shelf detector adapter uses an Apache-2.0 model (YOLOX or RT-DETR) through ONNX Runtime on CPU.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) Frame grabber from go2rtc (RTSP) at the scheduled fps; reconnect with backoff
- [ ] (Must) Tracker (ByteTrack or similar) owned by the worker; zone assignment from ROIs
- [ ] (Must) Mock `CowModel` adapter driven by `sim.truth.v1` positions
- [ ] (Must) Publish `cow.observation.v1`; watchdog + `system.health.v1`
- [ ] (Must) Clip recorder: ffmpeg segment ring buffer, cut on alert, `clip` row
- [ ] (Must) Looped real video as fake camera via go2rtc (works without the barn)
- [ ] (Should) ONNX detector adapter (COCO cow class), provider chosen by config
- [ ] (Should) Run several models per schedule (live + shadow) from `cfg_v_model_schedule`
- [ ] (Should) Log RFID-bound crops for future re-ID training (pilot)
- [ ] (Cut) Vision re-identification; gait or body condition scoring

## Standalone dev mode

The mock adapter needs no video: feed it `sim.truth.v1` positions from `barn_testkit` and assert on published observations via `FakeBroker`. For frames, a looped MP4 in `fixtures/` served by go2rtc (`docker compose --profile video up go2rtc`).

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=vision` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [ ] `make test MODULE=vision` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Skeleton only: no business logic yet.
