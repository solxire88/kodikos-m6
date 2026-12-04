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

- [x] Mock adapter implements `CowModel`, reads sim truth and adds ~10% misses, confidence flicker, ID switches and latency.
- [x] Every published observation validates and carries model name/version and `shadow`.
- [x] No frames for ~10 s ⇒ `system.health.v1` with status `down` for the camera.
- [ ] An alert-triggered clip (±10 s) is cut with stream copy and recorded with its SHA-256.
- [ ] The off-the-shelf detector adapter uses an Apache-2.0 model (YOLOX or RT-DETR) through ONNX Runtime on CPU.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) Frame grabber from go2rtc (RTSP) at the scheduled fps; reconnect with backoff
- [x] (Must) Tracker (ByteTrack or similar) owned by the worker; zone assignment from ROIs
- [x] (Must) Mock `CowModel` adapter driven by `sim.truth.v1` positions
- [ ] (Must) Publish `cow.observation.v1`; watchdog + `system.health.v1`. Done: `CameraWorker` builds, validates and publishes observations and health through a `publish` interface (tested with `FakeBroker`). Not yet: real MQTT client, the frame loop and the config reader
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

- **Phase 1 is a library plus a demo, not a running service.** `CameraWorker`, `Tracker`, zone assignment and `MockCowModel` work and are tested with `FakeBroker`. `barn-vision demo` prints the messages to stdout. Nothing connects to a broker, go2rtc or the database yet, so the compose `vision` profile still starts a CLI that prints help.
- **Not built:** frame grabber (RTSP, reconnect), ffmpeg clip recorder and `clip` rows, looped fake camera, ONNX detector, reading `cfg_v_camera_zone` and `cfg_v_model_schedule` (live + shadow per schedule), RFID crop logging. `zones_from_rows` is ready for the zone rows.
- **ID switches in the mock are emulated** by a box that jumps far enough that the tracker opens a new track, because a stateless model cannot keep IDs. The tracker has no motion model (last box only) and drops a track after 5 unseen frames.
- **Watchdog thresholds are constants** in `worker.py`: down after 10 s without a frame, health heartbeat every 30 s, degraded after 3 model failures in a row. A frame loop must call `tick(now)` regularly (about once a second), otherwise a dead camera is never reported.
- **Health `message_key`s** `health.vision.no_frames` and `health.vision.model_failing` are not in the web catalog yet.
- **Zone rule:** a track is in the zone that contains its box centre; overlapping zones resolve to the first in config order.
- Tests run with the agents module's virtualenv on this machine (`PYTHONPATH=src`) because `uv` is not installed here; run `make test MODULE=vision` where `uv` exists.
