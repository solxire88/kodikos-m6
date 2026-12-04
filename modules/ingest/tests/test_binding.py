"""Brief 3.3: a read binds to a track only when exactly one track is in the reader's ROI
within ±2 s; otherwise identity stays unresolved."""

from datetime import timedelta

from barn_ingest.binding import inside
from tests.helpers import (
    HERD,
    IN_FEED,
    IN_GATE,
    OUTSIDE,
    at,
    frame,
    frames,
    pipeline,
    read,
    send,
    track_rows,
)


def run(messages, **settings):
    ing, repo = pipeline(**settings)
    for topic, payload in messages:
        assert send(ing, topic, payload), payload
    assert ing.finish()
    return ing, repo


def test_single_track_in_roi_binds():
    ing, repo = run([*frames(0, 6, [(7, IN_GATE)]), read(3, cow_index=5)])
    rows = track_rows(repo, 7)
    assert rows and all(r["cow_id"] == HERD[5].cow_id for r in rows)
    assert {r["id_method"] for r in rows} == {"rfid_bound"}
    assert max(r["id_confidence"] for r in rows) == 1.0
    assert ing.binder.stats.bound == 1


def test_two_tracks_in_roi_stay_unresolved():
    ing, repo = run([*frames(0, 6, [(7, IN_GATE), (8, [0.75, 0.55, 0.85, 0.95])]), read(3)])
    assert {r["id_method"] for r in repo.rows["track_obs"]} == {"unresolved"}
    assert {r["cow_id"] for r in repo.rows["track_obs"]} == {None}
    assert {r["id_confidence"] for r in repo.rows["track_obs"]} == {0.0}
    assert ing.binder.stats.ambiguous == 1


def test_track_outside_roi_is_not_a_candidate():
    _ing, repo = run([*frames(0, 6, [(7, IN_GATE), (8, OUTSIDE)]), read(3, cow_index=2)])
    assert {r["cow_id"] for r in track_rows(repo, 7)} == {HERD[2].cow_id}
    assert {r["id_method"] for r in track_rows(repo, 8)} == {"unresolved"}


def test_track_only_outside_the_window_is_not_a_candidate():
    # track seen until t=0.5 s, read at t=3 s: 2.5 s apart, outside ±2 s
    ing, repo = run([*frames(0, 0.5, [(7, IN_GATE)]), *frames(1, 6, [], seq0=10), read(3)])
    assert {r["id_method"] for r in track_rows(repo, 7)} == {"unresolved"}
    assert ing.binder.stats.no_track == 1


def test_window_edge_two_seconds_is_inside():
    _ing, repo = run([frame(1.0, [(7, IN_GATE)]), *frames(1.5, 8, [], seq0=1), read(3)])
    assert track_rows(repo, 7)[0]["id_method"] == "rfid_bound"


def test_read_before_its_frames_arrive_still_binds():
    """MQTT gives no ordering between topics: the read may arrive first."""
    _ing, repo = run([read(3, cow_index=1), *frames(0, 8, [(7, IN_GATE)])])
    assert {r["cow_id"] for r in track_rows(repo, 7)} == {HERD[1].cow_id}


def test_feed_fence_crowd_is_unresolved():
    crowd = [(i, [0.05 * i, 0.1, 0.05 * i + 0.04, 0.4]) for i in range(1, 6)]
    _ing, repo = run([*frames(0, 6, crowd), read(3, reader="reader-feed-1")])
    assert {r["id_method"] for r in repo.rows["track_obs"]} == {"unresolved"}


def test_feed_fence_single_cow_binds():
    _ing, repo = run([*frames(0, 6, [(3, IN_FEED)]), read(3, reader="reader-feed-1")])
    assert {r["id_method"] for r in track_rows(repo, 3)} == {"rfid_bound"}


def test_unknown_tag_binds_nothing():
    topic, payload = read(3)
    payload["tag_id"] = "E2801160600000000000FFFF"
    _ing, repo = run([*frames(0, 6, [(7, IN_GATE)]), (topic, payload)])
    assert {r["id_method"] for r in track_rows(repo, 7)} == {"unresolved"}
    assert repo.rows["reader_event"][0]["cow_id"] is None


def test_binding_follows_the_track_and_confidence_decays():
    msgs = [*frames(0, 6, [(7, IN_GATE)]), read(3, cow_index=4)]
    msgs += frames(600, 601, [(7, [0.2, 0.2, 0.3, 0.4])], seq0=100)  # same track, 10 min later
    _ing, repo = run(msgs, binding_half_life_s=300)
    later = [r for r in track_rows(repo, 7) if r["ts"] >= at(600)]
    assert later and all(r["cow_id"] == HERD[4].cow_id for r in later)
    assert all(0.24 < r["id_confidence"] < 0.26 for r in later)  # ~two half-lives


def test_cow_moves_to_a_new_track():
    """Track ID switch: the newest single-candidate read wins, the old track is released."""
    msgs = [*frames(0, 6, [(7, IN_GATE)]), read(3, cow_index=0)]
    msgs += [*frames(20, 26, [(9, IN_GATE)], seq0=50), read(23, cow_index=0)]
    msgs += frames(40, 41, [(7, OUTSIDE)], seq0=90)
    ing, repo = run(msgs)
    assert ing.binder.bindings.get(("cam1", 9)).cow_id == HERD[0].cow_id
    assert ("cam1", 7) not in ing.binder.bindings
    assert {r["id_method"] for r in track_rows(repo, 7) if r["ts"] >= at(40)} == {"unresolved"}


def test_silent_camera_decides_read_on_wall_clock():
    ing, _repo = pipeline()
    topic, payload = read(3)
    received = at(3)
    send(ing, topic, payload, received=received)
    ing.flush(received)
    assert ing.binder.held() == 1
    ing.flush(received + timedelta(seconds=6))
    assert ing.binder.held() == 0
    assert ing.binder.stats.no_track == 1


def test_frames_are_held_then_written():
    ing, repo = pipeline(hold_s=5)
    for topic, payload in frames(0, 4, [(7, IN_GATE)]):
        send(ing, topic, payload)
    ing.flush()
    assert repo.rows["track_obs"] == []  # watermark 4 s, nothing older than 4 - 5 s
    for topic, payload in frames(10, 10, [(7, IN_GATE)], seq0=100):
        send(ing, topic, payload)
    ing.flush()
    assert len(repo.rows["track_obs"]) == 9


def test_point_in_polygon():
    square = [[0.7, 0.5], [1.0, 0.5], [1.0, 1.0], [0.7, 1.0]]
    assert inside(0.85, 0.75, square)
    assert not inside(0.5, 0.75, square)
    assert not inside(0.85, 0.2, square)
