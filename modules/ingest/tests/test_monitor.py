"""Brief 4.4: three missed heartbeats or a last-will open a data_gap; the next heartbeat
closes it."""

from datetime import timedelta

from barn_ingest.config import Settings
from barn_ingest.pipeline import Ingestor
from barn_ingest.repository import MemoryRepository
from tests.helpers import at, directory, health, pipeline, send, status


def gaps(repo):
    return list(repo.gaps.values())


def test_three_missed_heartbeats_open_a_gap_from_the_last_one():
    ing, repo = pipeline()
    send(ing, *status(0))
    send(ing, *status(30))
    ing.tick(at(30 + 89))
    assert gaps(repo) == []  # under 3 x 30 s
    ing.tick(at(30 + 91))
    [gap] = gaps(repo)
    assert gap["scope"] == "reader-gate-1"
    assert gap["from_ts"] == at(30)
    assert gap["to_ts"] is None
    assert gap["reason_key"] == "gap.reason.device_silent"
    assert gap["reason_params"] == {"missed": 3, "interval_s": 30}


def test_next_heartbeat_closes_the_gap():
    ing, repo = pipeline()
    send(ing, *status(0))
    ing.tick(at(200))
    send(ing, *status(300))
    [gap] = gaps(repo)
    assert gap["to_ts"] == at(300)
    ing.tick(at(310))
    assert len(gaps(repo)) == 1  # no new gap right after recovery


def test_last_will_opens_a_gap_at_once():
    ing, repo = pipeline()
    send(ing, *status(0))
    send(ing, *status(30))
    # Will payloads are written at connect time, so ts is older than the last heartbeat.
    send(ing, *status(1, state="offline", last_will=True, reason_key="device.offline.last_will"))
    [gap] = gaps(repo)
    assert gap["from_ts"] == at(30)
    assert gap["reason_key"] == "gap.reason.last_will"
    assert gap["reason_params"]["device_reason"] == "device.offline.last_will"
    ing.tick(at(1000))
    assert len(gaps(repo)) == 1  # offline already has its gap; silence adds nothing
    send(ing, *status(1020))
    assert gaps(repo)[0]["to_ts"] == at(1020)


def test_retained_redelivery_changes_nothing():
    ing, repo = pipeline()
    send(ing, *status(0))
    ing.tick(at(200))
    send(ing, *status(0))  # broker resends the retained heartbeat on reconnect
    assert gaps(repo)[0]["to_ts"] is None


def test_silence_is_not_judged_while_a_backlog_drains():
    ing, repo = pipeline()
    send(ing, *status(0))
    ing.tick(at(500), idle=False)
    assert gaps(repo) == []


def test_component_down_and_up():
    ing, repo = pipeline()
    send(ing, *health(0, "vision-cam1", "ok"))
    send(ing, *health(10, "vision-cam1", "down"))
    send(ing, *health(70, "vision-cam1", "degraded"))
    [gap] = gaps(repo)
    assert (gap["scope"], gap["from_ts"], gap["to_ts"]) == ("vision-cam1", at(10), at(70))
    assert gap["reason_key"] == "gap.reason.component_down"
    ing.tick(at(10_000))
    assert len(gaps(repo)) == 1  # health has no heartbeat interval; never "silent"


def test_open_gaps_survive_a_restart():
    repo = MemoryRepository(directory())
    ing = Ingestor(Settings(), repo)
    send(ing, *status(0))
    ing.tick(at(200))
    ing2 = Ingestor(Settings(), repo)  # restart
    send(ing2, *status(250))
    ing2.tick(at(260))
    [gap] = gaps(repo)
    assert gap["to_ts"] == at(250)


def test_device_reported_clock_skew_is_flagged():
    ing, _repo = pipeline(clock_skew_warn_ms=3000)
    send(ing, *status(0, clock_skew_ms=4500))
    assert ing.monitor.skewed == {"reader-gate-1": 4500}
    send(ing, *status(30, clock_skew_ms=200))
    assert ing.monitor.skewed == {}


def test_future_dated_message_is_flagged_as_skew():
    ing, _repo = pipeline(clock_skew_warn_ms=3000)
    send(ing, *status(10), received=at(0))
    assert "reader-gate-1" in ing.monitor.skewed
    send(ing, *status(40), received=at(39))
    assert ing.health(at(40))["status"] == "degraded"


def test_old_heartbeats_after_a_restart_do_not_close_a_newer_gap():
    repo = MemoryRepository(directory())
    ing = Ingestor(Settings(), repo)
    send(ing, *status(0))
    send(ing, *status(100, state="offline", last_will=True))
    ing2 = Ingestor(Settings(), repo)  # restart, then a replay of older data arrives
    send(ing2, *status(30))
    assert gaps(repo)[0]["to_ts"] is None
    send(ing2, *status(130))
    assert gaps(repo)[0]["to_ts"] == at(130)


def test_old_heartbeats_arriving_now_are_not_silence():
    """A burst of old data (device buffer, fast replay) keeps arriving: nobody is silent."""
    ing, repo = pipeline()
    wall = at(86_400)  # a day after the events
    for i, s in enumerate(range(0, 300, 30)):
        send(ing, *status(s), received=wall + timedelta(seconds=i))
    ing.tick(wall + timedelta(seconds=15))
    assert gaps(repo) == []
    ing.tick(wall + timedelta(seconds=9 + 91))
    [gap] = gaps(repo)
    assert gap["from_ts"] == at(270)  # starts at the last heartbeat's own time


def test_retained_last_will_is_not_closed_by_older_heartbeats():
    """On connect the broker sends the retained will first; older queued data follows."""
    ing, repo = pipeline()
    send(ing, *status(700, state="offline", last_will=True))
    for s in (0, 30, 60):
        send(ing, *status(s))
    [gap] = gaps(repo)
    assert gap["to_ts"] is None
    send(ing, *status(730))
    assert gaps(repo)[0]["to_ts"] == at(730)


def test_a_gap_opened_by_another_process_is_picked_up_and_closed():
    ing, repo = pipeline()
    send(ing, *status(0))
    ing.tick(at(1))
    # a replay in another process opens a gap in the shared database
    gap_id = repo.open_gap("site-dev", "reader-gate-1", at(5), "gap.reason.last_will", {})
    send(ing, *status(40))  # this process does not know the gap yet: it stays open
    assert repo.gaps[gap_id]["to_ts"] is None
    ing.tick(at(1 + ing.s.directory_refresh_s + 1))  # sync is due
    send(ing, *status(ing.s.directory_refresh_s + 100))
    assert repo.gaps[gap_id]["to_ts"] is not None
