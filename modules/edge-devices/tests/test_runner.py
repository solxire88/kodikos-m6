"""MQTT link, sources and the runner, with a fake paho client and scripted bytes (no broker)."""

import json
import os
import threading
from datetime import UTC, datetime, timedelta

import pytest

from barn_contracts import errors
from barn_edge_devices.adapter import UhfAdapter
from barn_edge_devices.buffer import BufferedPublisher
from barn_edge_devices.device import ReaderDevice
from barn_edge_devices.mqtt import MqttLink
from barn_edge_devices.runner import run
from barn_edge_devices.simulator import frame, serve
from barn_edge_devices.transport import Reconnecting, SourceClosed, TcpSource

EPC = "E2801160600002054C1D3A6B"
READ_T = "barn/site-dev/reader/reader-feed-1/read/v1"
STATUS_T = "barn/site-dev/reader/reader-feed-1/status/v1"


class FakePaho:
    """The slice of paho's Client that MqttLink uses."""

    def __init__(self, client_id):
        self.client_id, self.will, self.creds, self.sent = client_id, None, None, []
        self.on_connect = self.on_disconnect = None
        self.started = self.stopped = False
        self.rc = 0

    def username_pw_set(self, user, password):
        self.creds = (user, password)

    def will_set(self, topic, payload, qos, retain):
        self.will = (topic, json.loads(payload), qos, retain)

    def reconnect_delay_set(self, lo, hi):
        pass

    def connect_async(self, host, port, keepalive):
        self.target = (host, port, keepalive)

    def loop_start(self):
        self.started = True

    def loop_stop(self):
        self.stopped = True

    def disconnect(self):
        pass

    def publish(self, topic, payload, qos, retain):
        self.sent.append((topic, json.loads(payload), qos, retain))
        return type("Info", (), {"rc": self.rc})()

    # test helpers
    def broker_up(self):
        self.on_connect(self, None, {}, type("RC", (), {"is_failure": False})(), None)

    def broker_down(self):
        self.on_disconnect(self, None, {}, "lost", None)


def make_link(**kw):
    holder = {}

    def factory(cid):
        holder["c"] = FakePaho(cid)
        return holder["c"]

    link = MqttLink(host="mq", port=1883, client_id="edge-x", client_factory=factory, **kw)
    return link, holder["c"]


def test_will_and_credentials_are_set_before_connecting():
    device = ReaderDevice(
        site_id="site-dev", reader_id="reader-feed-1", adapter=UhfAdapter(), publisher=None
    )
    link, paho = make_link(username="barn", password="pw", will=device.last_will())
    assert paho.creds == ("barn", "pw")
    topic, payload, qos, retain = paho.will
    assert (topic, qos, retain) == (STATUS_T, 1, True)
    assert payload["status"] == "offline" and payload["last_will"] is True
    assert errors("device.status.v1", payload) == []
    assert not paho.started
    link.start()
    assert paho.started and paho.target == ("mq", 1883, 30)


def test_send_raises_when_the_link_is_down_and_publishes_qos1_when_up():
    link, paho = make_link()
    with pytest.raises(OSError):
        link.send("t", {"a": 1}, False)
    paho.broker_up()
    link.send("t", {"a": 1}, True)
    assert paho.sent == [("t", {"a": 1}, 1, True)]
    paho.rc = 4
    with pytest.raises(OSError):
        link.send("t", {"a": 2}, False)
    paho.broker_down()
    assert link.connected is False


def test_a_refused_connect_leaves_the_link_down():
    link, paho = make_link()
    paho.on_connect(paho, None, {}, type("RC", (), {"is_failure": True})(), None)
    assert link.connected is False


class Script:
    """Source that returns scripted chunks, then ends like the simulator does."""

    def __init__(self, chunks, on_read=None):
        self.chunks, self.on_read, self.closed = list(chunks), on_read, False

    def read(self, timeout_s):
        if self.on_read:
            self.on_read(len(self.chunks))
        if not self.chunks:
            raise SourceClosed
        return self.chunks.pop(0)

    def close(self):
        self.closed = True


def build():
    link, paho = make_link()
    buffer = BufferedPublisher(lambda t, p, r: link.send(t, p, r))
    buffer.set_connected(False)
    device = ReaderDevice(
        site_id="site-dev", reader_id="reader-feed-1", adapter=UhfAdapter(), publisher=buffer
    )
    return device, buffer, link, paho


def test_events_and_status_reach_the_broker_and_validate():
    device, buffer, link, paho = build()
    paho.broker_up()
    chunks = [frame("uhf", EPC, -60.0, 1)] * 4
    run(device, Script(chunks), buffer, link, threading.Event(), read_s=0.0)
    topics = [m[0] for m in paho.sent]
    assert READ_T in topics and STATUS_T in topics
    for topic, payload, _, _ in paho.sent:
        schema = "reader.event.v1" if topic == READ_T else "device.status.v1"
        assert errors(schema, payload) == [], topic
    assert paho.sent[-1][1]["status"] == "offline"  # orderly shutdown says so


def test_messages_wait_while_the_broker_is_away_and_replay_in_order_after():
    device, buffer, link, paho = build()  # broker never came up yet
    seen = []

    def on_read(left):
        if left == 2:  # the broker comes back part-way through
            paho.broker_up()
        seen.append(left)

    chunks = [frame("uhf", EPC, -60.0, 1) + b"" for _ in range(3)]
    run(device, Script(chunks, on_read), buffer, link, threading.Event(), read_s=0.0)
    events = [m for m in paho.sent if m[0] == READ_T]
    assert len(events) == 1 and events[0][1]["read_count"] == 3
    assert buffer.pending == 0 and buffer.dropped == 0


def test_stop_event_ends_the_loop_and_closes_the_device():
    device, buffer, link, paho = build()
    paho.broker_up()
    stop = threading.Event()

    class Forever:
        def read(self, t):
            stop.set()
            return b""

        def close(self):
            pass

    run(device, Forever(), buffer, link, stop, read_s=0.0)
    assert paho.sent[-1][1]["status"] == "offline"


def test_reconnecting_reopens_after_a_lost_link_with_backoff():
    sleeps = []
    attempts = {"n": 0}

    class Flaky:
        def __init__(self):
            self.calls = 0

        def read(self, t):
            self.calls += 1
            if self.calls == 2:
                raise ConnectionResetError("unplugged")
            return b"x"

        def close(self):
            pass

    def opener():
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise ConnectionRefusedError("down")
        return Flaky()

    src = Reconnecting(opener, sleep=sleeps.append)
    assert src.read(1.0) == b""  # first open refused
    assert src.read(1.0) == b"x"
    assert src.read(1.0) == b""  # link lost
    assert src.reconnects == 1
    assert src.read(1.0) == b"x"  # reopened
    assert sleeps == [1.0]


def test_stop_on_close_ends_a_simulator_stream():
    class Done:
        def read(self, t):
            raise SourceClosed

        def close(self):
            pass

    src = Reconnecting(lambda: Done(), stop_on_close=True)
    with pytest.raises(SourceClosed):
        src.read(0.1)


def test_end_to_end_through_a_tcp_simulator():
    server, port = serve("uhf", [EPC, "E2801160600002054C1D3A6C"], seed=1)
    try:
        device, buffer, link, paho = build()
        paho.broker_up()
        src = Reconnecting(lambda: TcpSource("127.0.0.1", port), stop_on_close=True)
        run(device, src, buffer, link, threading.Event(), read_s=0.5)
    finally:
        server.shutdown()
    tags = {m[1]["tag_id"] for m in paho.sent if m[0] == READ_T}
    assert tags == {EPC, "E2801160600002054C1D3A6C"}


@pytest.mark.skipif(not os.environ.get("TEST_MQTT_HOST"), reason="needs a broker (TEST_MQTT_HOST)")
def test_against_a_real_broker():
    import time

    import paho.mqtt.client as mqtt
    from paho.mqtt.enums import CallbackAPIVersion

    host = os.environ["TEST_MQTT_HOST"]
    port = int(os.environ.get("TEST_MQTT_PORT", "1883"))
    got: list[tuple[str, dict]] = []
    sub = mqtt.Client(CallbackAPIVersion.VERSION2, client_id="edge-test-sub")
    if os.environ.get("TEST_MQTT_USER"):
        sub.username_pw_set(os.environ["TEST_MQTT_USER"], os.environ.get("TEST_MQTT_PASSWORD", ""))
    sub.on_message = lambda c, u, m: got.append((m.topic, json.loads(m.payload)))
    sub.connect(host, port)
    sub.subscribe("barn/site-dev/reader/reader-it/#", qos=1)
    sub.loop_start()
    link = MqttLink(
        host=host,
        port=port,
        client_id="edge-reader-it",
        username=os.environ.get("TEST_MQTT_USER", ""),
        password=os.environ.get("TEST_MQTT_PASSWORD", ""),
    )
    buffer = BufferedPublisher(lambda t, p, r: link.send(t, p, r))
    buffer.set_connected(False)
    device = ReaderDevice(
        site_id="site-dev",
        reader_id="reader-it",
        adapter=UhfAdapter(),
        publisher=buffer,
        source="sim",
        started=datetime.now(UTC) - timedelta(seconds=5),
    )
    link.start()
    try:
        for _ in range(50):
            if link.connected:
                break
            time.sleep(0.1)
        assert link.connected
        run(
            device,
            Script([frame("uhf", EPC, -60.0, 1)] * 3),
            buffer,
            link,
            threading.Event(),
            read_s=0.0,
        )
        time.sleep(1.0)
    finally:
        link.stop()
        sub.loop_stop()
    topics = {t for t, _ in got}
    assert "barn/site-dev/reader/reader-it/read/v1" in topics
    assert "barn/site-dev/reader/reader-it/status/v1" in topics
