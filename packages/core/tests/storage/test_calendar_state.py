"""CS14 (plan calendar-sync §8): service state `state/calendar-sync.json` with an allowlist; service lock."""

import io
import json
import os

import pytest

from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import lock, state
from upb_sync_core.storage.storage import Storage

SHA = "a" * 64
NAME = "0123456789abcdef0123456789abcdef.ics"


@pytest.fixture
def storage(tmp_path):
    for name in ("data", "state", "logs"):
        (tmp_path / name).mkdir()
    register = SecretRegister()
    log = Log.open_in(tmp_path / "logs", register, strict=True, stderr=io.StringIO())
    yield Storage(tmp_path, register, log)
    log.close()


def valid():
    return {"version": 1, "calendar_sha256": SHA,
            "items": {NAME: {"key": "course-72243", "sha256": "b" * 64, "etag": '"e1"'},
                      "fedcba9876543210fedcba9876543210.ics": {"key": "general-WS2026-27", "sha256": "c" * 64,
                                                               "etag": None}},
            "deferred": {NAME: {"since": "2026-11-05T10:00:00Z", "rule": "kh2"},
                         "foreign.ics": {"since": "2026-11-05T10:00:00Z", "rule": "kh3"}},
            "last_round": {"time": "2026-11-05T10:00:00Z", "status": "deferred", "digest": "d" * 64}}


def test_round_trip_through_the_storage_write_path(storage):
    state.save_calendar_state(storage, valid())
    path = storage.root / "state" / "calendar-sync.json"
    assert json.loads(path.read_text(encoding="utf-8")) == valid()
    assert state.load_calendar_state(storage) == valid()
    assert not [p for p in path.parent.iterdir() if p.name.startswith(".tmp-")]


def test_missing_is_none(storage):
    assert state.load_calendar_state(storage) is None


@pytest.mark.parametrize("change", [
    lambda d: d.update(extra=1), lambda d: d.update(version=2), lambda d: d.pop("items"),
    lambda d: d.update(calendar_sha256="x"), lambda d: d["items"].update({"x.ics": d["items"][NAME]}),
    lambda d: d["items"][NAME].update(key="course-x"), lambda d: d["items"][NAME].update(sha256="b"),
    lambda d: d["items"][NAME].update(etag='no quotes'), lambda d: d["items"][NAME].update(extra=1),
    lambda d: d["items"][NAME].update(etag='"' + "x" * 300 + '"'),
    lambda d: d["deferred"][NAME].update(rule="kh0"), lambda d: d["deferred"][NAME].update(since="yesterday"),
    lambda d: d["deferred"].update({"a/b": {"since": "2026-11-05T10:00:00Z", "rule": "kh2"}}),
    lambda d: d["last_round"].update(status="done"), lambda d: d["last_round"].update(digest="d"),
    lambda d: d.update(last_round={"time": "2026-11-05T10:00:00Z"}),
])
def test_unknown_field_or_invalid_value_counts_as_missing(storage, change):
    payload = valid()
    change(payload)
    (storage.root / "state" / "calendar-sync.json").write_text(json.dumps(payload), encoding="utf-8")
    assert state.load_calendar_state(storage) is None
    with pytest.raises(ValueError):
        state.save_calendar_state(storage, payload)


def test_not_json_or_unreadable_counts_as_missing(storage):
    path = storage.root / "state" / "calendar-sync.json"
    path.write_text("{", encoding="utf-8")
    assert state.load_calendar_state(storage) is None
    path.unlink()
    path.mkdir()
    assert state.load_calendar_state(storage) is None


def test_another_calendar_url_discards_the_items():
    kept = state.calendar_state_for(valid(), SHA)
    assert kept == valid()
    fresh = state.calendar_state_for(valid(), "e" * 64)
    assert fresh == {"version": 1, "calendar_sha256": "e" * 64, "items": {}, "deferred": {}, "last_round": None}
    assert state.calendar_state_for(None, SHA)["items"] == {}


def test_secret_in_the_service_state_not_written(storage):
    storage._register.remember("synthetic-secret-etag")
    payload = valid()
    payload["items"][NAME]["etag"] = '"synthetic-secret-etag"'
    from upb_sync_core.storage.storage import SecretInOutput
    with pytest.raises(SecretInOutput):
        state.save_calendar_state(storage, payload)
    assert not (storage.root / "state" / "calendar-sync.json").exists()


def test_service_lock_exclusive_and_cloexec(tmp_path):
    (tmp_path / "state").mkdir()
    lock.check(tmp_path, lock.CALENDAR)
    held = lock.take(tmp_path, lock.CALENDAR)
    assert os.get_inheritable(held.fd) is False
    with pytest.raises(lock.Blocked):
        lock.take(tmp_path, lock.CALENDAR, wait_time=0, tick=0)
    other = lock.take(tmp_path, lock.STORAGE, wait_time=0)  # a different lock file
    other.release()
    held.release()
    lock.take(tmp_path, lock.CALENDAR, wait_time=0).release()
    assert lock.CALENDAR == ".calendar-sync.lock"
