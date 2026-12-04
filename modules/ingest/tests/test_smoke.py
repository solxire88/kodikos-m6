import json
from pathlib import Path

import pytest

from barn_ingest import __version__
from barn_ingest.main import main

FIXTURE = Path(__file__).parents[1] / "fixtures" / "sim-demo-milking-6min.jsonl.gz"


def test_version(capsys):
    assert __version__
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == __version__


def test_live_mode_needs_a_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(SystemExit):
        main([])


def test_replay_fixture_dry_run(capsys):
    """The committed simulator recording goes through with no rejects."""
    assert main(["--replay", str(FIXTURE), "--dry-run"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["rejected"] == {}
    assert summary["written"]["reader_event"] == 70
    assert summary["written"]["track_obs"] > 1000
    # The recording ends with the simulator shutting down: every device sends its last-will.
    assert summary["gaps_opened"] >= 40


def _write(tmp_path, messages):
    path = tmp_path / "stream.jsonl"
    path.write_text("".join(json.dumps({"topic": t, "payload": p}) + "\n" for t, p in messages))
    return path


def test_replay_takes_gaps_from_explicit_status_only(tmp_path):
    """A backfill sends status changes, not heartbeats: that is not silence."""
    from barn_ingest.config import Settings
    from barn_ingest.main import replay
    from barn_ingest.pipeline import Ingestor
    from barn_ingest.repository import MemoryRepository
    from tests.helpers import directory, read, status

    msgs = [status(0), *(read(s) for s in range(0, 3600, 60))]
    path = _write(tmp_path, msgs)
    quiet = replay(path, Ingestor(Settings(), MemoryRepository(directory())), flush_every=10)
    assert quiet["gaps_opened"] == 0
    strict = replay(
        path, Ingestor(Settings(), MemoryRepository(directory())), 10, judge_silence=True
    )
    assert strict["gaps_opened"] == 1
