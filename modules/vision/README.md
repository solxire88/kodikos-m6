# vision

![maturity](https://img.shields.io/badge/maturity-ready%20for%20integration-green)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

Vision worker: grab frames from go2rtc, track (ByteTrack-style), map tracks to zone ROIs, run models through the `CowModel` adapter (mock + off-the-shelf detector), publish observations and record clips.

| | |
| --- | --- |
| Brief | §3.1 (CV model plug-in), §2 (go2rtc, clip recorder, ONNX Runtime), §4.4 (camera dead, bad predictions), §7.1 M3 |
| Wave | 1 |
| Owns | `modules/vision/`, adapters, clips in the clip store (folder or S3 bucket) |
| Consumes | go2rtc RTSP sub-stream; `cfg_v_camera_zone`, `cfg_v_model_schedule`; `sim.truth.v1` (mock adapter only) |
| Produces | `cow.observation.v1`, `system.health.v1` (`vision-<cam>`), clips + `clip` rows |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
make -C modules/vision install    # uv sync
uv run barn-vision demo --frames 10      # mock model over a scripted barn, messages to stdout
uv run barn-vision demo --frames 6 --cam-dead-after 2   # frames stop: watchdog health goes down
make test MODULE=vision           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
