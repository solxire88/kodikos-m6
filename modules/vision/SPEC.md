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
- [x] An alert-triggered clip (±10 s) is cut with stream copy and recorded with its SHA-256. Cut and row tested on generated segments and against a database as role `barn_vision`; the `NOTIFY` listener and a real RTSP stream were not run together
- [x] The off-the-shelf detector adapter uses an Apache-2.0 model (YOLOX or RT-DETR) through ONNX Runtime on CPU. YOLOX-nano ran on a looped video at 2 fps (about 25 ms per frame); it has not seen a real cow

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [x] (Must) Frame grabber from go2rtc (RTSP) at the scheduled fps; reconnect with backoff. Tested on files and with a missing source; not against a real go2rtc stream
- [x] (Must) Tracker (ByteTrack or similar) owned by the worker; zone assignment from ROIs
- [x] (Must) Mock `CowModel` adapter driven by `sim.truth.v1` positions
- [x] (Must) Publish `cow.observation.v1`; watchdog + `system.health.v1`. Done: `CameraWorker` builds, validates and publishes observations and health through a `publish` interface (tested with `FakeBroker`). Not yet: real MQTT client, the frame loop and the config reader
- [x] (Must) Clip recorder: ffmpeg segment ring buffer, cut on alert, `clip` row
- [x] (Must) Looped real video as fake camera (works without the barn): `CAMERA_URL=<file>` loops it at real time; `barn-vision fake-video OUT.mp4` makes a test pattern. Not served through go2rtc (that is infra's config)
- [x] (Should) ONNX detector adapter (COCO cow class), provider chosen by config (`ONNX_PROVIDERS`)
- [x] (Should) Run several models per schedule (live + shadow) from `cfg_v_model_schedule`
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

- [x] `make test MODULE=vision` and `make lint` green
- [x] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [x] README (maturity badge) and this SPEC (task checklist) updated
- [x] Fixtures committed under `fixtures/`
- [x] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [x] Known gaps listed below

### Known gaps

- **Runs as a service, never on the real barn.** `barn-vision run` (the container's command) reads cameras and the model schedule from `cfg_v_camera_zone` and `cfg_v_model_schedule` (or one camera from `CAMERA_URL` when `DATABASE_URL` is unset), grabs frames with ffmpeg, runs every scheduled model, publishes observations and health over MQTT, and records a clip for each new alert. It was run end to end only on a looped test video with a real Mosquitto. No real camera, go2rtc stream or trained model has been used.
- **The schedule is read once at start.** A change by the orchestrator needs a restart. The orchestrator has no live runner yet either.
- **One input size per camera.** All models on a camera must take the live model's manifest `input`; others are skipped with an error in the log. Frames are scaled by ffmpeg, so the aspect ratio of a 16:9 stream is kept only if the manifest says 16:9.
- **Models available:** `mock-cow-behaviour` (needs the simulator's `sim.truth.v1`; the runner subscribes) and `yolox-nano-cow` (needs `MODEL_STORE/yolox_nano.onnx`, Apache-2.0, from the YOLOX releases; the file is not in the repo). The detector emits detections only: no posture, no behaviour, no mounting. Its threshold (score 0.3, NMS 0.45) is untuned and it has not been tested on a real cow photo. A pose or mounting model (for example one trained on MOUNT-Cattle) would be a new adapter.
- **`yolo11n-cow-behaviour`** (two stages, AGPL-3.0 Ultralytics weights exported to ONNX): `MODEL_STORE/cow_detector_yolo11n.onnx` finds cows, `MODEL_STORE/cow_behaviour_yolo11n-cls.onnx` classifies each crop as drinking, eating, lying, mounting, standing or walking. Mapping: lying and standing set the posture; eating, drinking, walking and mounting set the behaviour with posture standing (our call, the classifier does not say it); a top probability under 0.5 gives posture unknown. Both files are checked by SHA-256 at load (the second under the manifest's `companion_artifacts`). Reported by the training runs: detector mAP50 0.61 (precision 0.68, recall 0.60; the earlier detector reached 0.49), classifier top-1 0.875, both on their own validation sets. Observed on frames of a calving-pen video: it finds most cows including dark ones (scores 0.5 to 0.8), but boxes the burned-in watermark logo (score about 0.4 to 0.5) and misses some far or edge-of-frame cows; the classifier is confident on single crops. Not validated on barn footage: run it in shadow and compare before promoting. The weights and training data are not in the repo; the dataset licences are not verified, and AGPL-3.0 needs a decision before a commercial launch.
- **Clip store:** clips go to a folder (`CLIP_STORE`) or, when `CLIP_S3_ENDPOINT` is set, to an S3 bucket (SeaweedFS in the compose stack; `CLIP_S3_BUCKET`, `CLIP_S3_ACCESS_KEY`, `CLIP_S3_SECRET_KEY`). The key (`ab/<sha256>.mp4`) is what `clip.path` holds either way. The bucket is created on first use. Unit-tested with a fake S3 client; a real upload to the compose S3 service was run (see the PR). Nothing serves the clip bytes yet: `GET /clips/{id}/content` is in the OpenAPI but the API has no route for it, and a bucket needs its own retention rule (brief: 30 days, except clips of confirmed alerts), which is not set.
- **Mock model identity:** the seed and the simulator register the contract's mock as `cow-behav` `0.0.0-mock`; vision serves it with the mock adapter. Observations carry that scheduled identity (the orchestrator only accepts models it registered).
- **Clips:** `barn_vision` may not read `alert`, so the clip window is centred on the time the notification arrived (not the alert's `opened_at`) and uses the notified row ID. Only the first notification per alert in a process cuts a clip; a restart can cut a second one for the same alert. Segments are 10 s, so a clip is up to 20 s longer than the window. The recorder reads the same stream path as the grabber (`rtsp_path`); a separate main stream is not configured. The segment buffer keeps 180 s.
- **Observations are dropped while the broker is away** (counted in `MqttLink.dropped`, not logged per message). Health is retained and re-sent on reconnect. The process last-will is a `down` health for component `vision`.
- **ID switches in the mock are emulated** by a box that jumps far enough that the tracker opens a new track, because a stateless model cannot keep IDs. The tracker has no motion model (last box only) and drops a track after 5 unseen frames.
- **Watchdog thresholds are constants** in `worker.py`: down after 10 s without a frame, health heartbeat every 30 s, degraded after 3 model failures in a row. `VisionService.run` ticks once a second; only the live worker's health is published per camera.
- **Health `message_key`s** `health.vision.no_frames` and `health.vision.model_failing` are not in the web catalog yet. The live-detection overlay in the web app still has no contract.
- **Not built:** RFID-bound crop logging (Should, pilot), re-identification and gait scoring (Cut).
