from datetime import UTC, datetime, timedelta

from barn_contracts import errors
from barn_contracts.model_adapter import Context, CowModel, Detection, Frame, Zone
from barn_testkit.mqtt import FakeBroker
from barn_vision.main import DEMO_ZONES, demo_truth
from barn_vision.mock_model import MANIFEST, MockCowModel
from barn_vision.tracker import Tracker, iou
from barn_vision.worker import NO_FRAMES_S, CameraWorker
from barn_vision.zones import point_in_polygon, zone_for_bbox, zones_from_rows

T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
OBS = "barn/site-dev/cam/cam1/obs/v1"
HEALTH = "barn/site-dev/health/vision-cam1/v1"


def frame(seq: int, source: str = "sim") -> Frame:
    return Frame("cam1", seq, T0 + timedelta(seconds=seq / 2), 640, 360, "rgb", b"", source=source)


def det(x: float, p: float = 0.9) -> Detection:
    return Detection(bbox=(x, 0.2, x + 0.1, 0.4), cls="cow", det_p=p)


def truth() -> tuple[dict, ...]:
    return demo_truth(0)


def worker(model=None, broker=None, **kw):
    broker = broker or FakeBroker()
    model = model or MockCowModel(seed=1, miss_rate=0.0, id_switch_rate=0.0)
    model.load()
    return CameraWorker(
        site_id="site-dev",
        cam_id="cam1",
        model=model,
        publisher=broker,
        zones=DEMO_ZONES,
        started=T0,
        **kw,
    ), broker


# --- model ---


def test_mock_manifest_is_valid_and_it_implements_cow_model():
    assert errors("model-manifest", MANIFEST) == []
    assert isinstance(MockCowModel(), CowModel)


def test_mock_reads_truth_for_its_camera_only():
    model = MockCowModel(seed=1, miss_rate=0.0)
    model.load()
    other_cam = {"kind": "position", "position": {"cam_id": "cam9", "bbox": [0.1, 0.1, 0.2, 0.2]}}
    ctx = Context(site_id="site-dev", sim_truth=(*truth(), other_cam))
    got = model.predict(frame(0), ctx)
    assert len(got) == 2
    assert {d.behaviour.label for d in got} == {"eating", "none"}


def test_mock_misses_about_ten_percent_and_is_repeatable():
    def run(seed):
        m = MockCowModel(seed=seed, id_switch_rate=0.0)
        m.load()
        ctx = Context(site_id="s", sim_truth=truth())
        return [len(m.predict(frame(i), ctx)) for i in range(1000)]

    counts = run(3)
    assert counts == run(3)
    missed = 1 - sum(counts) / 2000
    assert 0.07 < missed < 0.13


def test_mock_confidence_flickers_and_stays_a_probability():
    m = MockCowModel(seed=2, miss_rate=0.0)
    m.load()
    ctx = Context(site_id="s", sim_truth=truth())
    ps = {round(d.det_p, 3) for i in range(30) for d in m.predict(frame(i), ctx)}
    assert len(ps) > 10 and all(0 <= p <= 1 for p in ps)


def test_mock_latency_uses_the_injected_sleep():
    slept = []
    m = MockCowModel(latency_s=0.2, sleep=slept.append)
    m.load()
    m.predict(frame(0), Context(site_id="s"))
    assert len(slept) == 1 and 0.1 <= slept[0] <= 0.3


def test_predict_before_load_raises():
    try:
        MockCowModel().predict(frame(0), Context(site_id="s"))
    except RuntimeError:
        return
    raise AssertionError("expected RuntimeError")


# --- tracker ---


def test_tracker_keeps_an_id_while_the_box_moves_a_little():
    t = Tracker()
    ids = [t.update([det(0.30 + 0.01 * i)])[0].track_id for i in range(5)]
    assert ids == [1] * 5


def test_tracker_gives_new_ids_to_new_cows_and_never_reuses_them():
    t = Tracker(max_age=1)
    assert [x.track_id for x in t.update([det(0.1), det(0.6)])] == [1, 2]
    t.update([])
    t.update([])
    t.update([])  # both tracks aged out
    assert t.update([det(0.1)])[0].track_id == 3


def test_tracker_survives_a_missed_frame_and_a_low_confidence_one():
    t = Tracker()
    first = t.update([det(0.3)])[0].track_id
    t.update([])  # missed
    assert t.update([det(0.31, p=0.3)])[0].track_id == first  # low-confidence second pass


def test_a_big_jump_is_an_id_switch():
    t = Tracker()
    a = t.update([det(0.1)])[0].track_id
    assert t.update([det(0.6)])[0].track_id != a


def test_iou_basics():
    assert iou((0, 0, 1, 1), (0, 0, 1, 1)) == 1.0
    assert iou((0, 0, 0.5, 0.5), (0.6, 0.6, 1, 1)) == 0.0


# --- zones ---


def test_point_in_polygon_and_zone_assignment():
    square = ((0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (0.0, 0.5))
    assert point_in_polygon((0.2, 0.2), square) and not point_in_polygon((0.7, 0.2), square)
    assert zone_for_bbox((0.3, 0.1, 0.45, 0.35), DEMO_ZONES) == "feed_alley"
    assert zone_for_bbox((0.55, 0.55, 0.8, 0.75), DEMO_ZONES) == "lying_area"
    assert zone_for_bbox((0.1, 0.1, 0.2, 0.2), (Zone("x", ((0.5, 0.5), (1, 0.5), (1, 1))),)) is None


def test_zones_from_config_rows():
    rows = [{"zone_name": "water", "roi": [[0, 0], [1, 0], [1, 1]]}]
    assert zones_from_rows(rows) == (Zone("water", ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0))),)


# --- worker ---


def test_every_published_observation_validates_and_names_model_and_shadow():
    w, broker = worker()
    for i in range(20):
        w.process(frame(i), truth())
    messages = broker.messages(OBS)
    assert len(messages) == 20
    assert all(errors("cow.observation.v1", m) == [] for m in messages)
    assert {m["model"]["name"] for m in messages} == {"mock-cow-behaviour"}
    assert {m["shadow"] for m in messages} == {False}
    assert {m["source"] for m in messages} == {"sim"}
    assert [t["zone"] for t in messages[0]["tracks"]] == ["feed_alley", "lying_area"]


def test_shadow_mode_marks_observations_shadow():
    w, broker = worker(mode="shadow")
    w.process(frame(0), truth())
    assert broker.messages(OBS)[0]["shadow"] is True


def test_track_ids_stay_stable_across_frames():
    w, broker = worker()
    for i in range(10):
        w.process(frame(i), truth())
    ids = [tuple(t["track_id"] for t in m["tracks"]) for m in broker.messages(OBS)]
    assert set(ids) == {(1, 2)}


def test_a_failing_model_publishes_nothing_and_degrades_health():
    class Broken:
        manifest = MANIFEST

        def load(self):  # pragma: no cover
            pass

        def predict(self, frame, ctx):
            raise ValueError("boom")

    w, broker = worker(model=Broken())
    for i in range(3):
        assert w.process(frame(i), truth()) is None
    assert broker.messages(OBS) == []
    health = w.health(T0 + timedelta(seconds=2))
    assert health["status"] == "degraded"


def test_invalid_observations_are_dropped_not_published():
    class Bad:
        manifest = {**MANIFEST, "name": "bad"}  # noqa: RUF012

        def load(self):  # pragma: no cover
            pass

        def predict(self, frame, ctx):
            return [Detection(bbox=(0.1, 0.1, 0.2, 0.2), cls="cow", det_p=1.5)]  # not a probability

    w, broker = worker(model=Bad())
    assert w.process(frame(0), truth()) is None
    assert broker.messages(OBS) == [] and w.dropped_invalid == 1


def test_no_frames_for_ten_seconds_publishes_down_health_retained():
    w, broker = worker()
    w.process(frame(0), truth())
    w.tick(T0)
    assert broker.messages(HEALTH)[-1]["status"] == "ok"
    w.tick(T0 + timedelta(seconds=NO_FRAMES_S - 1))  # still within the limit, no repeat
    assert len(broker.messages(HEALTH)) == 1
    later = T0 + timedelta(seconds=NO_FRAMES_S + 1)
    sent = w.tick(later)
    assert sent["status"] == "down"
    topic, payload, retain = broker.published[-1]
    assert (topic, retain) == (HEALTH, True)
    assert errors("system.health.v1", payload) == []
    frames = next(c for c in payload["checks"] if c["name"] == "frames")
    assert frames["message_key"] == "health.vision.no_frames"
    assert payload["source"] == "sim"


def test_a_camera_that_never_sent_a_frame_goes_down_too():
    w, _ = worker()
    assert w.health(T0 + timedelta(seconds=NO_FRAMES_S + 1))["status"] == "down"


def test_health_heartbeat_repeats_after_thirty_seconds_and_recovery_is_published():
    w, broker = worker()
    w.process(frame(0), truth())
    w.tick(T0)
    w.tick(T0 + timedelta(seconds=31))  # silent 31 s: status changed to down
    w.process(Frame("cam1", 99, T0 + timedelta(seconds=32), 640, 360, "rgb", b"", "sim"), truth())
    w.tick(T0 + timedelta(seconds=32))
    assert [m["status"] for m in broker.messages(HEALTH)] == ["ok", "down", "ok"]
