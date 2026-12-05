"""Live pieces: ONNX adapter maths, config, MQTT link, grabber, runner, clips (no broker)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from barn_contracts import errors
from barn_contracts.model_adapter import Context, Frame
from barn_vision import clips
from barn_vision.config import CameraConfig, Schedule, from_env, from_rows
from barn_vision.grabber import FfmpegGrabber, build_command
from barn_vision.models import MOCK, YOLOX, ModelUnavailable, create_model
from barn_vision.mqtt import MqttLink, TruthCache
from barn_vision.onnx_detector import (
    COW_CLASS,
    OnnxCowDetector,
    decode,
    letterbox,
    make_manifest,
    nms,
    postprocess,
)
from barn_vision.runner import VisionService

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
YOLOX_PATH = Path(os.environ.get("TEST_YOLOX_PATH", "/nonexistent"))


# --- ONNX detector maths ---


def test_letterbox_keeps_the_aspect_ratio_and_pads_with_114():
    img = np.zeros((36, 64, 3), dtype=np.uint8)
    canvas, scale = letterbox(img, (416, 416))
    assert canvas.shape == (416, 416, 3) and scale == pytest.approx(6.5)
    assert canvas[0, 0, 0] == 0 and canvas[400, 10, 0] == 114


def test_nms_keeps_the_best_of_overlapping_boxes():
    boxes = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], dtype=float)
    assert nms(boxes, np.array([0.6, 0.9, 0.7]), 0.45) == [1, 2]


def synthetic_raw(size, cell, cx_cell, cy_cell, score=0.9, cls=COW_CLASS, wh=(2.0, 1.5)):
    """A YOLOX head output (before grid decode) with one confident box at stride 8."""
    n = sum((size[0] // s) * (size[1] // s) for s in (8, 16, 32))
    raw = np.zeros((n, 85), dtype=np.float32)
    gw = size[1] // 8
    i = cy_cell * gw + cx_cell
    raw[i, 0:2] = 0.5
    raw[i, 2:4] = wh  # exp(2.0) * 8 = 59 px wide
    raw[i, 4] = score
    raw[i, 5 + cls] = 1.0
    return raw


def test_postprocess_maps_a_cow_box_back_to_the_frame():
    size = (416, 416)
    raw = synthetic_raw(size, 8, cx_cell=26, cy_cell=15)
    dec = decode(raw, size)
    assert dec[15 * 52 + 26, 0] == pytest.approx((0.5 + 26) * 8)
    boxes = postprocess(raw, size, scale=6.5, frame_wh=(64, 36))
    assert len(boxes) == 1
    (x1, y1, x2, y2), p = boxes[0]
    assert 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1 and p == pytest.approx(0.9)
    assert (x1 + x2) / 2 == pytest.approx(26.5 * 8 / 6.5 / 64, abs=0.01)


def test_other_coco_classes_and_weak_scores_are_ignored():
    size = (416, 416)
    assert postprocess(synthetic_raw(size, 8, 5, 5, cls=0), size, 6.5, (64, 36)) == []
    assert postprocess(synthetic_raw(size, 8, 5, 5, score=0.1), size, 6.5, (64, 36)) == []


@pytest.mark.skipif(not YOLOX_PATH.is_file(), reason="set TEST_YOLOX_PATH to yolox_nano.onnx")
def test_real_yolox_runs_on_a_frame_and_the_manifest_is_valid():
    model = OnnxCowDetector(YOLOX_PATH)
    assert errors("model-manifest", model.manifest) == []
    model.load()
    blank = Frame("cam1", 1, datetime.now(UTC), 640, 360, "rgb", bytes(640 * 360 * 3))
    assert model.predict(blank, Context(site_id="s")) == []
    noise = np.random.default_rng(0).integers(0, 255, (360, 640, 3), dtype=np.uint8)
    out = model.predict(
        Frame("cam1", 2, datetime.now(UTC), 640, 360, "rgb", noise.tobytes()), Context(site_id="s")
    )
    assert all(d.cls == "cow" and 0 <= d.det_p <= 1 for d in out)


def test_a_changed_model_file_is_refused(tmp_path):
    f = tmp_path / "m.onnx"
    f.write_bytes(b"one")
    model = OnnxCowDetector(f)
    f.write_bytes(b"two")
    with pytest.raises(RuntimeError, match="changed"):
        model.load()
    assert make_manifest(f)["artifact"]["path"] == "m.onnx"


def test_model_factory_skips_unknown_and_missing_models(tmp_path):
    with pytest.raises(ModelUnavailable):
        create_model("no-such-model", "1.0.0", store=tmp_path)
    with pytest.raises(ModelUnavailable, match="not found"):
        create_model(YOLOX, "0.1.0", store=tmp_path)
    with pytest.raises(ModelUnavailable, match=r"scheduled 9\.9\.9"):
        create_model(MOCK, "9.9.9", store=tmp_path)
    assert create_model(MOCK, "0.1.0", store=tmp_path).manifest["runtime"] == "mock"


# --- config ---


def test_view_rows_become_cameras_with_zones_and_one_schedule_per_model():
    zones = [
        {
            "cam_id": "cam1",
            "rtsp_path": "cam1",
            "zone_name": "feed",
            "roi": [[0, 0], [1, 0], [1, 1]],
        },
        {
            "cam_id": "cam1",
            "rtsp_path": "cam1",
            "zone_name": "lying",
            "roi": [[0, 0], [1, 1], [0, 1]],
        },
        {"cam_id": "cam2", "rtsp_path": "cam2", "zone_name": None, "roi": None},
    ]
    sched = [
        {"cam_id": "cam1", "model_name": "a", "model_version": "1.0.0", "fps": 1.0, "mode": "live"},
        {"cam_id": "cam1", "model_name": "a", "model_version": "1.0.0", "fps": 4.0, "mode": "live"},
        {
            "cam_id": "cam1",
            "model_name": "b",
            "model_version": "2.0.0",
            "fps": 1.0,
            "mode": "shadow",
        },
    ]
    cams = {c.cam_id: c for c in from_rows(zones, sched)}
    assert [z.name for z in cams["cam1"].zones] == ["feed", "lying"]
    assert cams["cam1"].schedule == [
        Schedule("a", "1.0.0", 4.0, "live"),
        Schedule("b", "2.0.0", 1.0, "shadow"),
    ]
    assert cams["cam2"].zones == () and cams["cam2"].schedule == []
    assert cams["cam1"].stream_url("rtsp://g:8554/") == "rtsp://g:8554/cam1"


def test_env_config_makes_one_looped_camera_from_a_file():
    (cam,) = from_env({"CAMERA_URL": "/tmp/x.mp4", "FPS": "3"})
    assert cam.loop is True and cam.schedule == [Schedule(MOCK, "0.1.0", 3.0, "live")]
    assert cam.stream_url("rtsp://ignored") == "/tmp/x.mp4"
    assert from_env({}) == []


# --- MQTT link ---


class FakePaho:
    def __init__(self, cid):
        self.sent, self.subs, self.will, self.on_message = [], [], None, None

    def username_pw_set(self, *a):
        pass

    def will_set(self, topic, payload, qos, retain):
        self.will = (topic, json.loads(payload), qos, retain)

    def reconnect_delay_set(self, *a):
        pass

    def subscribe(self, topic, qos):
        self.subs.append(topic)

    def publish(self, topic, payload, qos, retain):
        self.sent.append((topic, json.loads(payload), retain))

    def up(self):
        self.on_connect(self, None, {}, type("RC", (), {"is_failure": False})(), None)


def link_and_paho(**kw):
    box = {}

    def factory(cid):
        box["c"] = FakePaho(cid)
        return box["c"]

    return MqttLink(host="mq", port=1883, client_id="v", client_factory=factory, **kw), box["c"]


def test_observations_are_dropped_while_down_and_health_is_resent_on_connect():
    link, paho = link_and_paho(will=("t/health", {"status": "down"}))
    assert paho.will[0] == "t/health" and paho.will[3] is True
    link.publish("t/obs", {"n": 1})
    link.publish("t/health", {"status": "ok"}, retain=True)
    link.publish("t/health", {"status": "degraded"}, retain=True)
    assert link.dropped == 1 and paho.sent == []
    paho.up()
    assert paho.sent == [("t/health", {"status": "degraded"}, True)]
    link.publish("t/obs", {"n": 2})
    assert paho.sent[-1] == ("t/obs", {"n": 2}, False)


def test_truth_messages_reach_the_handler_and_age_out():
    link, paho = link_and_paho()
    cache = TruthCache(max_age_s=5.0)
    link.subscribe("barn/s/sim/truth/v1", lambda p: cache.update(p, 100.0))
    paho.up()
    assert paho.subs == ["barn/s/sim/truth/v1"]
    msg = type(
        "M",
        (),
        {
            "topic": "barn/s/sim/truth/v1",
            "payload": json.dumps({"kind": "position", "cow_id": "4102"}).encode(),
        },
    )()
    paho.on_message(paho, None, msg)
    paho.on_message(
        paho, None, type("M", (), {"topic": "barn/s/sim/truth/v1", "payload": b"nope"})()
    )
    assert [p["cow_id"] for p in cache.snapshot(102.0)] == ["4102"]
    assert cache.snapshot(110.0) == ()


# --- grabber ---


def test_ffmpeg_command_uses_tcp_for_rtsp_and_loops_files():
    rtsp = build_command("ffmpeg", "rtsp://g/cam1", 2, 640, 360, loop=False)
    assert "-rtsp_transport" in rtsp and "-stream_loop" not in rtsp
    assert "fps=2,scale=640:360" in rtsp
    loop = build_command("ffmpeg", "/x.mp4", 2, 640, 360, loop=True)
    assert "-stream_loop" in loop and "-re" in loop


def make_video(path: Path, seconds: int = 3) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x90:rate=10",
            "-t",
            str(seconds),
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )
    return path


@needs_ffmpeg
def test_grabber_decodes_a_file_to_rgb_frames_at_the_requested_rate(tmp_path):
    video = make_video(tmp_path / "v.mp4", 3)
    grab = FfmpegGrabber(
        cam_id="cam1", url=str(video), fps=2, width=64, height=36, once=True, source="sim"
    )
    frames = list(grab.frames())
    assert 5 <= len(frames) <= 7  # 3 s at 2 fps
    f = frames[0]
    assert (f.width, f.height, f.format, f.source) == (64, 36, "rgb", "sim")
    assert len(f.data) == 64 * 36 * 3 and [x.frame_seq for x in frames] == list(range(len(frames)))
    assert len({x.data for x in frames}) > 1  # the picture moves


@needs_ffmpeg
def test_grabber_restarts_ffmpeg_with_backoff_when_the_source_is_gone(tmp_path):
    sleeps = []
    grab = FfmpegGrabber(
        cam_id="c",
        url=str(tmp_path / "nope.mp4"),
        fps=1,
        width=16,
        height=9,
        sleep=lambda s: (sleeps.append(s), grab.stop()),
    )
    assert list(grab.frames()) == []
    assert grab.restarts == 1 and sleeps == [1.0]


# --- runner ---


class ScriptGrabber:
    def __init__(self, n, **kw):
        self.n, self.kw, self.stopped = n, kw, False

    def frames(self):
        for i in range(self.n):
            yield Frame("cam1", i, datetime.now(UTC), 640, 360, "rgb", b"", source="sim")

    def stop(self):
        self.stopped = True


class Collect:
    def __init__(self):
        self.msgs = []

    def publish(self, topic, payload, retain=False):
        self.msgs.append((topic, payload, retain))


def test_service_runs_live_and_shadow_models_at_their_own_rates():
    cam = CameraConfig(
        "cam1",
        url="x",
        schedule=[Schedule(MOCK, "0.1.0", 4.0, "live"), Schedule(MOCK, "0.1.0", 1.0, "shadow")],
    )
    pub = Collect()
    made = {}
    service = VisionService(
        site_id="site-dev",
        cameras=[cam],
        publisher=pub,
        make_grabber=lambda **kw: made.setdefault("g", ScriptGrabber(8, **kw)),
    )
    service.build()
    service._camera_loop(service.runs[0])
    obs = [m[1] for m in pub.msgs if m[0].endswith("/obs/v1")]
    assert made["g"].kw["fps"] == 4.0 and made["g"].kw["source"] == "sim"
    # no truth: no tracks, but every observation is valid; live every frame, shadow every 4th
    assert sum(not o["shadow"] for o in obs) == 8 and sum(o["shadow"] for o in obs) == 2
    assert all(errors("cow.observation.v1", o) == [] for o in obs)


def test_a_camera_with_no_usable_model_is_not_started_and_unknown_models_are_skipped(caplog):
    good = CameraConfig(
        "cam1",
        url="x",
        schedule=[Schedule("ghost", "1.0.0", 1.0, "live"), Schedule(MOCK, "0.1.0", 1.0, "shadow")],
    )
    bad = CameraConfig("cam2", url="x", schedule=[Schedule("ghost", "1.0.0", 1.0, "live")])
    service = VisionService(
        site_id="s",
        cameras=[good, bad],
        publisher=Collect(),
        make_grabber=lambda **kw: ScriptGrabber(0),
    )
    service.build()
    assert [r.cam.cam_id for r in service.runs] == ["cam1"]
    assert [w.mode for w, _ in service.runs[0].workers] == ["shadow"]


def test_run_ticks_health_and_stops_cleanly():
    cam = CameraConfig("cam1", url="x", schedule=[Schedule(MOCK, "0.1.0", 1.0, "live")])
    pub = Collect()
    grabber = ScriptGrabber(0)
    service = VisionService(
        site_id="site-dev", cameras=[cam], publisher=pub, make_grabber=lambda **kw: grabber
    )
    stop = threading.Event()
    threading.Timer(1.3, stop.set).start()
    service.run(stop)
    health = [m for m in pub.msgs if m[0].endswith("/health/vision-cam1/v1")]
    assert health and health[0][2] is True and grabber.stopped


# --- clips ---

T0 = datetime(2026, 12, 4, 10, 0, 0, tzinfo=UTC)


def make_segments(buf: Path, count: int) -> list[Path]:
    buf.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(count):
        p = buf / f"{(T0 + timedelta(seconds=10 * i)).strftime(clips.STAMP)}.ts"
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=160x90:rate=10",
                "-t",
                "10",
                "-c:v",
                "mpeg2video",
                "-f",
                "mpegts",
                str(p),
            ],
            check=True,
        )
        paths.append(p)
    return paths


def test_covering_picks_segments_that_overlap_the_window(tmp_path):
    segs = [
        tmp_path / f"{(T0 + timedelta(seconds=10 * i)).strftime(clips.STAMP)}.ts" for i in range(6)
    ]
    got = clips.covering(segs, T0 + timedelta(seconds=25), T0 + timedelta(seconds=45))
    assert [s.name for s in got] == [s.name for s in segs[2:5]]
    assert clips.covering([tmp_path / "junk.ts"], T0, T0 + timedelta(hours=1)) == []


@needs_ffmpeg
def test_cut_joins_segments_without_re_encoding_and_store_is_content_addressed(tmp_path):
    segs = make_segments(tmp_path / "buf", 4)
    out = tmp_path / "clip.mp4"
    assert clips.cut(segs, T0 + timedelta(seconds=5), T0 + timedelta(seconds=25), out)
    dur = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert 25 <= float(dur) <= 35  # three 10 s segments
    store = tmp_path / "store"
    rel, sha, size = clips.store_clip(out, store)
    assert (
        rel == f"{sha[:2]}/{sha}.mp4" and (store / rel).stat().st_size == size and not out.exists()
    )
    assert clips.cut(segs, T0 + timedelta(days=1), T0 + timedelta(days=1, seconds=5), out) is False


def test_recorder_prunes_old_segments_and_names_files_by_utc_time(tmp_path):
    rec = clips.SegmentRecorder("cam1", "/x.mp4", tmp_path, keep_s=60)
    rec.dir.mkdir(parents=True)
    old = rec.dir / f"{T0.strftime(clips.STAMP)}.ts"
    new = rec.dir / f"{(T0 + timedelta(seconds=300)).strftime(clips.STAMP)}.ts"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    assert rec.prune(now=T0 + timedelta(seconds=330)) == 1 and not old.exists() and new.exists()
    cmd = rec.command("ffmpeg")
    assert (
        "-c" in cmd
        and "copy" in cmd
        and "-strftime" in cmd
        and cmd[-1].endswith(f"{clips.STAMP}.ts")
    )


def test_the_first_notification_for_an_alert_cuts_clips_and_later_ones_are_ignored(
    tmp_path, monkeypatch
):
    calls = []
    monkeypatch.setattr(clips, "record_clip", lambda conn, **kw: calls.append(kw["alert_id"]))

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    rec = clips.SegmentRecorder("cam1", "/x", tmp_path)
    trig = clips.AlertClipTrigger(
        site_id="s",
        conn_factory=Conn,
        recorders={"cam1": rec},
        store=tmp_path,
        sleep=lambda s: calls.append(("sleep", s)),
    )
    trig.on_alert(7)
    trig.on_alert(7)
    trig.on_alert(8)
    assert calls == [("sleep", 10), 7, ("sleep", 10), 8]


# --- database (needs TEST_DATABASE_URL): config views and clip rows as role barn_vision ---


@pytest.fixture(scope="module")
def vision_db():
    import psycopg

    from barn_testkit.db import migrated_database, require_test_db

    with migrated_database(require_test_db()) as url:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO site (site_id, name) VALUES ('site-test', 'Test barn')")
            conn.execute(
                "INSERT INTO camera (site_id, cam_id, name, rtsp_path)"
                " VALUES ('site-test', 'cam1', 'Dome', 'cam1'),"
                " ('site-test', 'cam2', 'Empty', 'cam2')"
            )
            conn.execute(
                "INSERT INTO zone (site_id, name, cam_id, roi) VALUES"
                " ('site-test', 'feed_alley', 'cam1', '[[0,0],[1,0],[1,0.4],[0,0.4]]')"
            )
            conn.execute(
                "INSERT INTO model_registry (name, version, manifest, state) VALUES"
                " ('mock-cow-behaviour', '0.1.0', '{}', 'live'),"
                " ('old-model', '0.0.1', '{}', 'retired')"
            )
            conn.execute(
                "INSERT INTO model_schedule (site_id, cam_id, model_id, fps, mode)"
                " SELECT 'site-test', 'cam1', id, 2, 'live' FROM model_registry"
            )
        yield url


def vision_conn(url):
    import psycopg

    conn = psycopg.connect(url, autocommit=True)
    conn.execute("SET ROLE barn_vision")
    return conn


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL")
def test_config_loads_from_the_views_and_ignores_retired_models(vision_db):
    from barn_vision.config import load_from_db

    with vision_conn(vision_db) as conn:
        cams = {c.cam_id: c for c in load_from_db(conn, "site-test")}
    assert [z.name for z in cams["cam1"].zones] == ["feed_alley"]
    assert cams["cam1"].schedule == [Schedule("mock-cow-behaviour", "0.1.0", 2.0, "live")]
    assert cams["cam2"].zones == () and cams["cam2"].schedule == []


@needs_ffmpeg
@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL")
def test_a_clip_row_is_written_with_the_files_sha256_and_the_alert_id(vision_db, tmp_path):
    import hashlib

    import psycopg

    rec = clips.SegmentRecorder("cam1", "/x", tmp_path / "buf")
    rec.dir.mkdir(parents=True)
    for p in make_segments(rec.dir, 4):
        assert p.exists()
    with psycopg.connect(vision_db, autocommit=True) as admin:
        alert_id = admin.execute(
            "INSERT INTO alert (site_id, type, severity, score, title_key, evidence, rule_version,"
            " dedup_key, source) VALUES ('site-test', 'system', 'warn', 1, 'alert.system.x', '{}',"
            " 'v0', 'k1', 'sim') RETURNING id"
        ).fetchone()[0]
    store = tmp_path / "clips"
    with vision_conn(vision_db) as conn:
        rel = clips.record_clip(
            conn,
            site_id="site-test",
            recorder=rec,
            store=store,
            around=T0 + timedelta(seconds=20),
            alert_id=alert_id,
        )
    assert rel is not None
    with psycopg.connect(vision_db, autocommit=True) as admin:
        row = admin.execute(
            "SELECT cam_id, path, sha256, size_bytes, alert_id, end_ts - start_ts FROM clip"
        ).fetchone()
    assert row[0] == "cam1" and row[1] == rel and row[4] == alert_id
    assert row[2] == hashlib.sha256((store / rel).read_bytes()).hexdigest()
    assert row[3] == (store / rel).stat().st_size and row[5] == timedelta(seconds=20)


def test_the_service_reports_itself_ok_and_repeats_on_a_schedule():
    cam = CameraConfig("cam1", url="x", schedule=[Schedule(MOCK, "0.1.0", 1.0, "live")])
    pub = Collect()
    service = VisionService(
        site_id="site-dev",
        cameras=[cam],
        publisher=pub,
        make_grabber=lambda **kw: ScriptGrabber(1, **kw),
    )
    service.build()
    t0 = datetime(2026, 12, 5, 6, 0, tzinfo=UTC)
    service.tick(t0)
    service.tick(t0 + timedelta(seconds=10))  # too soon: no second message
    service.tick(t0 + timedelta(seconds=31))
    beats = [m[1] for m in pub.msgs if m[0] == "barn/site-dev/health/vision/v1"]
    assert len(beats) == 2
    assert all(b["component"] == "vision" and b["status"] == "ok" for b in beats)
    assert all(errors("system.health.v1", b) == [] for b in beats)
