import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import publish  # noqa: E402
from test_validate import EXPECTED, SIMS, _game  # noqa: E402


class FakeDownload:
    def __init__(self, data: bytes):
        self._data = data

    def readall(self) -> bytes:
        return self._data


class FakeContainer:
    def __init__(self):
        self.blobs: dict[str, bytes] = {}

    def upload_blob(self, name, data, overwrite=False, content_settings=None):
        if name in self.blobs and not overwrite:
            raise ResourceExistsError(name)
        self.blobs[name] = data.encode() if isinstance(data, str) else data

    def download_blob(self, name):
        if name not in self.blobs:
            raise ResourceNotFoundError(name)
        return FakeDownload(self.blobs[name])


@pytest.fixture
def storage(monkeypatch):
    staging, web = FakeContainer(), FakeContainer()
    monkeypatch.setattr(publish, "_service", lambda: None)
    monkeypatch.setattr(publish, "_containers", lambda _service: (staging, web))
    return staging, web


def _payload(generated_at: datetime | None = None) -> dict:
    ts = (generated_at or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    return {"generated_at": ts, "season": 2026, "week": 14, "n_sims": SIMS, "games": [_game(g) for g in EXPECTED]}


def test_valid_run_is_staged_then_published(storage):
    staging, web = storage
    result = publish.stage_validate_publish(_payload(), EXPECTED, SIMS)

    assert result["validation"]["passed"]
    assert len(staging.blobs) == 1
    latest = json.loads(web.blobs[publish.LATEST_BLOB])
    assert latest["run_id"] == result["run_id"]
    assert "data/history/2026_wk14.json" in web.blobs


def test_invalid_run_is_not_published(storage):
    staging, web = storage
    bad = _payload()
    bad["games"][0]["away_win_prob"] = 0.9  # probabilities no longer sum to 1

    with pytest.raises(publish.ValidationFailed) as exc:
        publish.stage_validate_publish(bad, EXPECTED, SIMS)

    assert not exc.value.validation["passed"]
    assert web.blobs == {}  # site untouched
    staged = json.loads(next(iter(staging.blobs.values())))
    assert staged["validation"]["passed"] is False  # failure report kept in staging


def test_cooldown_returns_recent_run(storage):
    publish.stage_validate_publish(_payload(), EXPECTED, SIMS)
    assert publish.get_recent(cooldown_minutes=10) is not None


def test_cooldown_expired(storage):
    publish.stage_validate_publish(_payload(datetime.now(timezone.utc) - timedelta(minutes=11)), EXPECTED, SIMS)
    assert publish.get_recent(cooldown_minutes=10) is None


def test_cooldown_with_nothing_published(storage):
    assert publish.get_recent(cooldown_minutes=10) is None
