from barn_contracts import errors
from barn_testkit.contracts import examples
from barn_testkit.db import migration_files, split_migration
from barn_testkit.herd import sample_herd
from barn_testkit.mqtt import FakeBroker, topic_matches
from barn_testkit.streams import observation_stream, reader_stream


def test_examples_load():
    assert examples("cow.observation.v1")


def test_streams_are_valid_contract_messages():
    for msg in observation_stream(5):
        assert errors("cow.observation.v1", msg) == []
    herd = sample_herd(3)
    for msg in reader_stream([c.uhf_tag for c in herd]):
        assert errors("reader.event.v1", msg) == []


def test_sample_herd_is_deterministic():
    assert sample_herd(5, seed=1) == sample_herd(5, seed=1)


def test_fake_broker_wildcards():
    broker = FakeBroker()
    got = []
    broker.subscribe("barn/+/cam/+/obs/v1", lambda t, p: got.append(t))
    broker.publish("barn/site-dev/cam/cam1/obs/v1", {"x": 1})
    broker.publish("barn/site-dev/reader/r1/read/v1", {"x": 2})
    assert got == ["barn/site-dev/cam/cam1/obs/v1"]
    assert topic_matches("barn/#", "barn/a/b")


def test_migrations_have_up_and_down():
    files = migration_files()
    assert files
    for f in files:
        up, down = split_migration(f)
        assert up.strip() and down.strip()
