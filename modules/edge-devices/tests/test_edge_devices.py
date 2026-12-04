from datetime import UTC, datetime, timedelta

import pytest

from barn_contracts import errors
from barn_edge_devices.adapter import FdxbAdapter, RawRead, UhfAdapter
from barn_edge_devices.buffer import BufferedPublisher
from barn_edge_devices.dedup import Deduper
from barn_edge_devices.device import HEARTBEAT_S, ReaderDevice
from barn_edge_devices.main import FDXB_TAGS, UHF_TAGS, main
from barn_edge_devices.simulator import frame, passes, read_tcp, serve
from barn_edge_devices.wearable import WearableStub
from barn_testkit.mqtt import FakeBroker

T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
EPC = "E2801160600002054C1D3A6B"
READ_T = "barn/site-dev/reader/reader-feed-1/read/v1"
STATUS_T = "barn/site-dev/reader/reader-feed-1/status/v1"


def at(s: float) -> datetime:
    return T0 + timedelta(seconds=s)


def read(s: float, tag=EPC, antenna=1, rssi=-60.0) -> RawRead:
    return RawRead(at(s), tag, "uhf_epc", antenna, rssi)


# --- adapters ---


def test_uhf_adapter_parses_lines_and_normalises_the_epc():
    a = UhfAdapter()
    (r,) = a.feed(b"UHF,e2801160600002054c1d3a6b,-58.5,2\r\n", T0)
    assert (r.tag_id, r.tag_type, r.antenna, r.rssi) == (EPC, "uhf_epc", 2, -58.5)
    assert a.feed(b"UHF,%s,-70\n" % EPC.encode(), T0)[0].antenna == 1  # antenna defaults to 1


def test_fdxb_adapter_parses_15_digits_and_reports_the_default_rssi():
    a = FdxbAdapter(default_rssi_dbm=-55.0)
    (r,) = a.feed(b"FDXB,985112345678901,3\r\n", T0)
    assert (r.tag_id, r.tag_type, r.antenna, r.rssi) == ("985112345678901", "lf_fdx_b", 3, -55.0)


def test_frames_split_across_chunks_are_reassembled():
    a = UhfAdapter()
    assert a.feed(b"UHF,E2801160", T0) == []
    assert a.feed(b"600002054C1D3A6B,-60\r", T0) == []
    assert len(a.feed(b"\nUHF,E2801160600002054C1D3A6C,-61\r\n", T0)) == 2


@pytest.mark.parametrize(
    "line",
    [
        b"UHF,XYZ,-60\n",  # not hex
        b"UHF,E2801160600002054C1D3A6B,-200\n",  # rssi out of range
        b"UHF,E2801160600002054C1D3A6B,-60,99\n",  # antenna out of range
        b"UHF,E2801160600002054C1D3A6B,abc\n",
        b"FDXB,12345\n",  # not 15 digits
        b"HELLO\n",
    ],
)
def test_malformed_lines_are_counted_and_skipped(line):
    for adapter in (UhfAdapter(), FdxbAdapter()):
        assert adapter.feed(line, T0) == [] and adapter.malformed == 1


def test_noise_without_a_newline_cannot_grow_the_buffer_forever():
    a = UhfAdapter()
    a.feed(b"x" * 1000, T0)
    assert a.malformed == 1 and a.feed(b"UHF,E2801160600002054C1D3A6B,-60\n", T0)


# --- dedup ---


def test_a_burst_of_reads_becomes_one_event_with_a_count_and_the_best_rssi():
    d = Deduper(window_s=2)
    for i, rssi in enumerate((-70, -55, -62)):
        assert d.add(read(i * 0.2, rssi=rssi)) == []
    assert d.flush(at(1.0)) == []  # still within the window
    (m,) = d.flush(at(3.0))
    assert (m.read_count, m.rssi, m.ts) == (3, -55, at(0))


def test_a_gap_longer_than_the_window_starts_a_new_event():
    d = Deduper(window_s=2)
    d.add(read(0))
    (first,) = d.add(read(5))
    assert first.read_count == 1
    assert d.flush_all()[0].ts == at(5)


def test_a_long_dwell_is_cut_every_max_span():
    d = Deduper(window_s=2, max_span_s=10)
    out = [m for s in range(0, 25) for m in d.add(read(s))]
    assert [m.read_count for m in out] == [10, 10]
    assert d.flush_all()[0].read_count == 5


def test_different_antennas_and_tags_are_separate_events():
    d = Deduper()
    d.add(read(0, antenna=1))
    d.add(read(0, antenna=2))
    d.add(read(0, tag="E2801160600002054C1D3A6C"))
    assert len(d.flush_all()) == 3


# --- buffer ---


def test_messages_wait_during_an_outage_and_replay_in_order():
    sent = []
    pub = BufferedPublisher(lambda t, p, r: sent.append((t, p["n"], r)))
    pub.publish("a", {"n": 1})
    pub.set_connected(False)
    for n in (2, 3, 4):
        pub.publish("a", {"n": n})
    assert sent == [("a", 1, False)] and pub.pending == 3
    assert pub.set_connected(True) == 3
    assert [s[1] for s in sent] == [1, 2, 3, 4] and pub.pending == 0


def test_only_the_newest_retained_message_per_topic_is_kept_and_sent_first():
    sent = []
    pub = BufferedPublisher(lambda t, p, r: sent.append((t, p["n"], r)))
    pub.set_connected(False)
    pub.publish("data", {"n": 1})
    pub.publish("status", {"n": 1}, retain=True)
    pub.publish("status", {"n": 2}, retain=True)
    pub.set_connected(True)
    assert sent == [("status", 2, True), ("data", 1, False)]


def test_the_queue_is_bounded_and_counts_what_it_dropped():
    pub = BufferedPublisher(lambda t, p, r: None, max_items=3)
    pub.set_connected(False)
    for n in range(5):
        pub.publish("a", {"n": n})
    assert (pub.pending, pub.dropped) == (3, 2)


def test_a_failing_send_buffers_the_message_and_marks_the_link_down():
    link_up = False
    sent = []

    def send(t, p, r):
        if not link_up:
            raise ConnectionError("broker away")
        sent.append(p["n"])

    pub = BufferedPublisher(send)
    pub.publish("a", {"n": 1})
    assert pub.connected is False and pub.pending == 1
    link_up = True
    assert pub.set_connected(True) == 1 and sent == [1]


def test_a_replay_that_fails_midway_keeps_the_rest():
    calls = []

    def send(t, p, r):
        calls.append(p["n"])
        if len(calls) == 2:
            raise ConnectionError("dropped again")

    pub = BufferedPublisher(send)
    pub.set_connected(False)
    for n in (1, 2, 3):
        pub.publish("a", {"n": n})
    pub.set_connected(True)
    assert pub.connected is False and pub.pending == 2  # message 1 sent, 2 failed and stays


# --- reader device ---


def device(adapter=None, broker=None, **kw):
    broker = broker or FakeBroker()
    return (
        ReaderDevice(
            site_id="site-dev",
            reader_id="reader-feed-1",
            adapter=adapter or UhfAdapter(),
            publisher=broker,
            source="sim",
            started=T0,
            **kw,
        ),
        broker,
    )


def test_a_cow_pass_becomes_one_valid_event_with_read_count():
    dev, broker = device()
    for i in range(5):
        dev.feed(frame("uhf", EPC, -60 + i, 1), at(i * 0.2))
    dev.tick(at(1.0))
    assert broker.messages(READ_T) == []  # still open
    dev.tick(at(4.0))
    (event,) = broker.messages(READ_T)
    assert errors("reader.event.v1", event) == []
    assert (event["read_count"], event["rssi"], event["tag_type"], event["seq"]) == (
        5,
        -56,
        "uhf_epc",
        0,
    )


def test_sequence_numbers_are_monotonic_per_reader():
    dev, broker = device()
    for tag in UHF_TAGS:
        dev.feed(frame("uhf", tag, -60, 1), at(0))
    dev.tick(at(10))
    assert sorted(m["seq"] for m in broker.messages(READ_T)) == [0, 1, 2]


def test_heartbeat_every_30_seconds_is_retained_and_valid():
    dev, broker = device()
    dev.tick(at(0))
    dev.tick(at(HEARTBEAT_S - 1))
    assert len(broker.messages(STATUS_T)) == 1
    dev.tick(at(HEARTBEAT_S))
    assert len(broker.messages(STATUS_T)) == 2
    assert all(retain for t, _, retain in broker.published if t == STATUS_T)
    status = broker.messages(STATUS_T)[-1]
    assert errors("device.status.v1", status) == []
    assert (status["status"], status["uptime_s"], status["heartbeat_interval_s"]) == (
        "online",
        30,
        30,
    )


def test_last_will_is_a_valid_offline_status_for_the_status_topic():
    dev, _ = device()
    topic, payload = dev.last_will(at(0))
    assert topic == STATUS_T and errors("device.status.v1", payload) == []
    assert (payload["status"], payload["last_will"]) == ("offline", True)


def test_orderly_close_sends_open_passes_then_offline():
    dev, broker = device()
    dev.feed(frame("uhf", EPC, -60, 1), at(0))
    dev.close(at(1))
    assert len(broker.messages(READ_T)) == 1
    assert broker.messages(STATUS_T)[-1]["status"] == "offline"
    assert "last_will" not in broker.messages(STATUS_T)[-1]


def test_fdxb_device_publishes_lf_events():
    dev, broker = device(adapter=FdxbAdapter())
    dev.feed(frame("fdxb", FDXB_TAGS[0], 0, 2), at(0))
    dev.close(at(1))
    (event,) = broker.messages(READ_T)
    assert (event["tag_type"], event["tag_id"], event["antenna"]) == ("lf_fdx_b", FDXB_TAGS[0], 2)
    assert errors("reader.event.v1", event) == []


def test_a_nonconforming_event_is_dropped_not_published():
    dev, broker = device()
    dev.deduper.add(RawRead(at(0), "NOTHEX", "uhf_epc", 1, -60.0))  # bypasses the adapter
    dev.tick(at(5))
    assert broker.messages(READ_T) == [] and dev.dropped_invalid == 1


# --- simulator over TCP, end to end ---


@pytest.mark.parametrize(
    ("kind", "tags", "adapter"), [("uhf", UHF_TAGS, UhfAdapter), ("fdxb", FDXB_TAGS, FdxbAdapter)]
)
def test_tcp_simulator_into_a_device_gives_one_event_per_pass(kind, tags, adapter):
    server, port = serve(kind, tags, seed=3)
    try:
        dev, broker = device(adapter=adapter())
        clock = {"t": 0.0}

        def on_bytes(data: bytes) -> None:
            clock["t"] += 0.05
            dev.feed(data, at(clock["t"]))

        read_tcp("127.0.0.1", port, on_bytes)
        dev.close(at(clock["t"] + 3))
    finally:
        server.shutdown()
        server.server_close()
    events = broker.messages(READ_T)
    assert sorted(e["tag_id"] for e in events) == sorted(tags)
    expected = {t: len(b) for t, b in zip(tags, passes(kind, tags, seed=3), strict=True)}
    assert {e["tag_id"]: e["read_count"] for e in events} == expected
    assert all(errors("reader.event.v1", e) == [] for e in events)


# --- wearable ---


def test_wearable_messages_validate_and_fever_mode_runs_hot():
    broker = FakeBroker()
    normal = WearableStub(site_id="site-dev", device_id="collar-1", publisher=broker, seed=1)
    fever = WearableStub(
        site_id="site-dev", device_id="collar-2", publisher=broker, seed=1, fever=True
    )
    n, f = normal.publish_reading(at(0)), fever.publish_reading(at(0))
    for msg in (n, f, normal.publish_status(at(0))):
        assert errors(msg["schema"].replace(".v1", ".v1"), msg) == []
    temp = {m["device_id"]: m["readings"][0]["value"] for m in (n, f)}
    assert 37.5 < temp["collar-1"] < 39.5 and temp["collar-2"] > 39.0
    assert (
        broker.published[-1][0] == "barn/site-dev/device/collar-1/status/v1"
        and broker.published[-1][2]
    )


def test_demo_with_an_outage_loses_no_event(capsys):
    import json

    assert main(["demo", "--kind", "fdxb", "--outage"]) == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    tags = [m["payload"]["tag_id"] for m in lines if m["topic"] == READ_T]
    assert sorted(tags) == sorted(FDXB_TAGS)
    times = [m["payload"]["ts"] for m in lines if m["topic"] == READ_T]
    assert times == sorted(times)  # replay keeps event order
