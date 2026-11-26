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
    """Version 2 (plan calendar-confirmation §7, D321): `tasks` beside the calendar, no `deferred` (CC12)."""
    return {"version": 2, "calendar_sha256": SHA,
            "items": {NAME: {"key": "course-72243", "sha256": "b" * 64, "etag": '"e1"'},
                      "fedcba9876543210fedcba9876543210.ics": {"key": "general-WS2026-27", "sha256": "c" * 64,
                                                               "etag": None}},
            "last_round": {"time": "2026-11-05T10:00:00Z", "status": "complete", "digest": "d" * 64},
            "tasks": {"calendar_sha256": "f" * 64,
                      "items": {NAME: {"key": "course-72243", "sha256": "e" * 64, "etag": '"t1"'}}}}


def version_1():
    """The file of a build before the package: `deferred` with `kh2`/`kh3`, `last_round.status` `deferred`."""
    payload = valid()
    del payload["tasks"]
    payload.update(version=1, deferred={NAME: {"since": "2026-11-05T10:00:00Z", "rule": "kh2"},
                                        "foreign.ics": {"since": "2026-11-05T10:00:00Z", "rule": "kh3"}})
    payload["last_round"]["status"] = "deferred"
    return payload


def test_round_trip_through_the_storage_write_path(storage):
    state.save_calendar_state(storage, valid())
    path = storage.root / "state" / "calendar-sync.json"
    assert json.loads(path.read_text(encoding="utf-8")) == valid()
    assert state.load_calendar_state(storage) == valid()
    assert not [p for p in path.parent.iterdir() if p.name.startswith(".tmp-")]


def test_missing_is_none(storage):
    assert state.load_calendar_state(storage) is None


@pytest.mark.parametrize("change", [
    lambda d: d.update(extra=1), lambda d: d.update(version=3), lambda d: d.pop("items"), lambda d: d.pop("tasks"),
    lambda d: d.update(calendar_sha256="x"), lambda d: d["items"].update({"x.ics": d["items"][NAME]}),
    lambda d: d["items"][NAME].update(key="course-x"), lambda d: d["items"][NAME].update(sha256="b"),
    lambda d: d["items"][NAME].update(etag='no quotes'), lambda d: d["items"][NAME].update(extra=1),
    lambda d: d["items"][NAME].update(etag='"' + "x" * 300 + '"'),
    lambda d: d.update(deferred={}),
    lambda d: d["last_round"].update(status="done"), lambda d: d["last_round"].update(status="deferred"),
    lambda d: d["last_round"].update(digest="d"),
    lambda d: d.update(last_round={"time": "2026-11-05T10:00:00Z"}),
    lambda d: d["tasks"].update(extra=1), lambda d: d["tasks"].update(calendar_sha256="x"),
    lambda d: d["tasks"]["items"].update({"x.ics": d["tasks"]["items"][NAME]}),
    lambda d: d["tasks"]["items"][NAME].update(key="timetable-x"), lambda d: d.update(tasks=[]),
])
def test_unknown_field_or_invalid_value_counts_as_missing(storage, change):
    payload = valid()
    change(payload)
    (storage.root / "state" / "calendar-sync.json").write_text(json.dumps(payload), encoding="utf-8")
    assert state.load_calendar_state(storage) is None
    with pytest.raises(ValueError):
        state.save_calendar_state(storage, payload)


def test_task_of_a_general_store_is_valid_ct7(storage):
    """CT7 (plan calendar-tweaks §4; D348): registration tasks belong to `general-<sem>`."""
    payload = valid()
    payload["tasks"]["items"][NAME]["key"] = "general-WS2026-27"
    state.save_calendar_state(storage, payload)
    assert state.load_calendar_state(storage) == payload


def test_task_of_a_timetable_store_is_valid_eo_a(storage):
    """Plan env-options §A: review tasks belong to `timetable-<sem>`."""
    payload = valid()
    payload["tasks"]["items"][NAME]["key"] = "timetable-WS2026-27"
    state.save_calendar_state(storage, payload)
    assert state.load_calendar_state(storage) == payload


def test_task_item_may_carry_the_checkmark_stamp_kc1(storage):
    """Plan keep-checkmarks (D592): a task we wrote with the user's checkmark remembers its COMPLETED time."""
    payload = valid()
    payload["tasks"]["items"][NAME]["completed"] = "20261110T120000Z"
    state.save_calendar_state(storage, payload)
    assert state.load_calendar_state(storage) == payload


@pytest.mark.parametrize("change", [
    lambda d: d["items"][NAME].update(completed="20261110T120000Z"),  # an event of the calendar has none
    lambda d: d["tasks"]["items"][NAME].update(completed="2026-11-10T12:00:00Z"),
    lambda d: d["tasks"]["items"][NAME].update(completed=None),
])
def test_invalid_checkmark_stamp_counts_as_missing_kc1(storage, change):
    payload = valid()
    change(payload)
    (storage.root / "state" / "calendar-sync.json").write_text(json.dumps(payload), encoding="utf-8")
    assert state.load_calendar_state(storage) is None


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
    assert fresh == {"version": 2, "calendar_sha256": "e" * 64, "items": {}, "last_round": None,
                     "tasks": valid()["tasks"]}
    assert state.calendar_state_for(None, SHA) == {"version": 2, "calendar_sha256": SHA, "items": {},
                                                   "last_round": None, "tasks": None}


def test_another_task_list_url_discards_only_the_task_items():
    assert state.tasks_state_for(valid(), "f" * 64) == valid()["tasks"]
    assert state.tasks_state_for(valid(), "1" * 64) == {"calendar_sha256": "1" * 64, "items": {}}
    assert state.tasks_state_for({**valid(), "tasks": None}, "1" * 64) == {"calendar_sha256": "1" * 64, "items": {}}


def test_version_1_read_with_items_and_round_written_as_version_2_cc12(storage):
    path = storage.root / "state" / "calendar-sync.json"
    path.write_text(json.dumps(version_1()), encoding="utf-8")
    loaded = state.load_calendar_state(storage)
    assert loaded == {"version": 2, "calendar_sha256": SHA, "items": valid()["items"],
                      "last_round": {**valid()["last_round"], "status": "complete"}, "tasks": None}
    state.save_calendar_state(storage, loaded)
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 2


@pytest.mark.parametrize("change", [lambda d: d["deferred"][NAME].update(rule="kh0"), lambda d: d.update(extra=1),
                                    lambda d: d.pop("deferred"), lambda d: d.update(tasks=None)])
def test_invalid_version_1_counts_as_missing_cc12(storage, change):
    payload = version_1()
    change(payload)
    (storage.root / "state" / "calendar-sync.json").write_text(json.dumps(payload), encoding="utf-8")
    assert state.load_calendar_state(storage) is None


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
