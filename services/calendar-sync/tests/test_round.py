"""CS6 round part (plan calendar-sync §6; D98, D105) against the CalDAV mock, with systematic kill points.

Every operation that could lose or duplicate calendar entries is cut at every request boundary (before the
server applies the request and after it applied it, before the client saw the answer); a fresh service then
continues from the persisted service state. The end state must equal the target set exactly: no duplicate,
no lost target, no foreign leftover, and never an unconditional write.
"""

import httpx
import pytest

from calendar_fixtures import World, event_json
from helpers.dav_mock import DavMock
from upb_sync_calendar_sync import ical, service


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    yield w
    w.close()


def names_for(world):
    return {ical.item_name(key, e["id"]) + ".ics" for key, events in world.inventories.items() for e in events
            if e["time"]["kind"] != "unknown"}


def populate(world, n=5, key="course-72243"):
    world.set_inventory(key, [event_json(f"panda:event:{i + 1}", f"Termin {i}", day=1 + i % 28) for i in range(n)])


def assert_conditions(world):
    for r in world.mock.writes():
        if r.method == "PUT":
            assert ("if-match" in r.headers) != ("if-none-match" in r.headers), r
            assert r.headers.get("if-none-match", "*") == "*"
        if r.method == "DELETE":
            assert "if-match" in r.headers and "if-none-match" not in r.headers
            assert r.path != world.mock.calendar_path()


def test_first_round_creates_the_calendar_and_every_event(world):
    populate(world)
    result = world.calendar().round(world.snapshot(), service.NOW if hasattr(service, "NOW") else None)
    assert result.status == "complete" and result.metrics["items_created"] == 5
    assert set(world.mock.names()) == names_for(world)
    assert_conditions(world)
    st = world.service_state()
    assert set(st["items"]) == names_for(world) and all(e["etag"] for e in st["items"].values())
    lines = world.lines()
    assert [l["step"] for l in lines if l.get("step") in ("calendar_created", "calendar_adopted")] == ["calendar_created"]
    (end,) = [l for l in lines if l.get("step") == "reconcile_end" and "comparison" in l]
    assert end["comparison"] == "complete" and end["value"] == 5


def test_unchanged_inventory_zero_writes_and_exactly_two_requests_on_the_next_round(world):
    populate(world)
    world.calendar().round(world.snapshot())
    before = len(world.mock.requests)
    calendar = world.calendar()  # a new process: discovery (K1) and the listing (K3), no write
    calendar.round(world.snapshot())
    tasks = world.mock.calendar_path("upb-sync-tasks/")
    assert [(r.method, r.headers.get("depth")) for r in world.mock.requests[before:]] == [("PROPFIND", "0")] * 3 + [
        ("PROPFIND", "1"), ("PROPFIND", "0"), ("PROPFIND", "1")]
    count = len(world.mock.requests)
    calendar.round(world.snapshot())  # the same process: URLs cached → K1 on each and K3 (§10; calendar-confirmation H8)
    assert [(r.method, r.path, r.headers.get("depth")) for r in world.mock.requests[count:]] == [
        ("PROPFIND", world.mock.calendar_path(), "0"), ("PROPFIND", world.mock.calendar_path(), "1"),
        ("PROPFIND", tasks, "0"), ("PROPFIND", tasks, "1")]
    assert len(world.mock.writes()) == 2 + 5  # MKCALENDAR of both collections and the five PUTs of the first round
    ends = [l for l in world.lines() if l.get("step") == "reconcile_end"]
    assert ends[-1]["comparison"] == "complete" and ends[-1]["count"] == 5 and "metric" in ends[-1]


def test_round_without_change_writes_exactly_one_reconcile_end_line_even_with_a_skipped_event(world):
    populate(world, 2)
    events = world.inventories["course-72243"] + [event_json("panda:event:50", "ohne Zeit", kind="unknown")]
    world.set_inventory("course-72243", events)
    calendar = world.calendar()
    first = calendar.round(world.snapshot())
    assert first.metrics["items_skipped"] == 1
    assert {l.get("metric") for l in world.lines() if l.get("step") == "reconcile_end"} == {
        "calendar_events", "items_created", "items_skipped"}
    before = len(world.lines())
    calendar.round(world.snapshot())
    new = [l for l in world.lines()[before:] if l.get("step") == "reconcile_end"]
    assert len(new) == 1 and new[0]["comparison"] == "complete" and new[0]["count"] == 2


def test_changed_event_updated_with_if_match_and_foreign_resource_deleted(world):
    populate(world)
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.mock.add_item("foreign.ics")
    events = world.inventories["course-72243"]
    events[0]["title"] = "geändert"
    world.set_inventory("course-72243", events)
    result = calendar.round(world.snapshot())
    assert result.metrics["items_updated"] == 1 and result.metrics["items_deleted"] == 1
    assert set(world.mock.names()) == names_for(world)
    assert_conditions(world)


def test_412_continues_and_asks_for_another_round_then_warns_after_three(world):
    populate(world, 2)
    calendar = world.calendar()
    calendar.round(world.snapshot())
    target = ical.item_name("course-72243", "panda:event:1") + ".ics"
    path = world.mock.calendar_path() + target
    events = world.inventories["course-72243"]
    for n in range(3):
        events[0]["title"] = f"neu {n}"
        world.set_inventory("course-72243", events)
        world.mock.status_for[("PUT", path)] = 412
        result = calendar.round(world.snapshot())
        assert result.again and result.metrics["items_failed"] == 0
        assert result.precondition_failed == (n == 2)
    assert any(l.get("error") == "dav_precondition_failed" for l in world.lines())
    del world.mock.status_for[("PUT", path)]
    result = calendar.round(world.snapshot())
    assert not result.again and result.status == "complete" and calendar.preconditions == {}


def test_missing_etag_on_put_taken_from_the_next_listing_without_put(world):
    world.mock.put_etag = "none"
    populate(world, 3)
    calendar = world.calendar()
    calendar.round(world.snapshot())
    assert all(e["etag"] is None for e in world.service_state()["items"].values())
    writes = len(world.mock.writes())
    result = calendar.round(world.snapshot())
    assert len(world.mock.writes()) == writes and result.metrics["items_unchanged"] == 3
    assert all(e["etag"] for e in world.service_state()["items"].values())


def test_rewritten_data_no_permanent_put(world):
    world.mock.rewrite = True
    populate(world, 3)
    calendar = world.calendar()
    for _ in range(3):
        calendar.round(world.snapshot())
    assert len(world.mock.writes()) == 2 + 3  # MKCALENDAR of both collections and one PUT per event, then never


def test_lost_service_state_one_put_with_if_match_per_target(world):
    populate(world, 4)
    world.calendar().round(world.snapshot())
    (world.root / "state" / "calendar-sync.json").unlink()
    writes = len(world.mock.writes())
    world.calendar().round(world.snapshot())
    new = world.mock.writes()[writes:]
    assert [r.method for r in new] == ["PUT"] * 4 and all("if-match" in r.headers for r in new)


def test_children_without_etag_and_collections_never_deleted(world):
    populate(world, 1)
    world.mock.add_calendar()
    path = world.mock.add_item("noetag.ics")
    world.mock.without_etag.add(path)
    world.mock.add_calendar(segment="upb-sync/sub/")
    world.calendar().round(world.snapshot())
    assert path in world.mock.items and world.mock.calendar_path("upb-sync/sub/") in world.mock.calendars
    errors = [l.get("error") for l in world.lines()]
    assert "dav_response_invalid" in errors and "dav_calendar_invalid" in errors


def test_kh4_three_of_twenty_puts_fail_round_ends_without_delete(world):
    populate(world, 20)
    world.mock.add_calendar()
    world.mock.add_item("foreign.ics")
    for i in range(3):
        world.mock.status_for[("PUT", world.mock.calendar_path() + ical.item_name("course-72243", f"panda:event:{i + 1}")
                               + ".ics")] = 409
    result = world.calendar().round(world.snapshot())
    assert result.status == "incomplete" and result.metrics["items_failed"] == 3
    assert not any(r.method == "DELETE" for r in world.mock.requests)
    assert "foreign.ics" in world.mock.names()


@pytest.mark.parametrize("status, error", [(503, "dav_status"), (401, "dav_auth_failed")])
def test_transient_or_auth_error_ends_the_round_and_keeps_progress(world, status, error):
    populate(world, 4)
    paths = sorted(world.mock.calendar_path() + n for n in names_for(world))
    world.mock.status_for[("PUT", paths[2])] = status
    with pytest.raises(service.RoundEnded) as ended:
        world.calendar().round(world.snapshot())
    assert ended.value.error.value == error
    st = world.service_state()
    assert set(st["items"]) == {p.rsplit("/", 1)[1] for p in paths[:2]} and st["last_round"]["status"] == "incomplete"


def test_calendar_gone_since_the_last_round_is_discovered_and_created_again(world):
    populate(world, 2)
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.mock.calendars.clear()
    world.mock.items.clear()
    result = calendar.round(world.snapshot())
    assert result.status == "complete" and set(world.mock.names()) == names_for(world)
    assert [l["step"] for l in world.lines() if l.get("step", "").startswith("calendar_c")] == ["calendar_created"] * 2


def test_foreign_names_the_policy_rejects_are_not_planned_and_do_not_trip_kh4(world):
    """Code review round 1, F4: foreign names outside the path rule (request-policy §1.3) are never sent; one
    warning per round names their count; they count neither as failures (KH4) nor as deletions."""
    populate(world, 2)
    world.mock.add_calendar()
    for name in ("a@b.ics", "x+y.ics", "z!.ics", "plain.ics"):
        world.mock.add_item(name)
    calendar = world.calendar()
    for _ in range(2):
        result = calendar.round(world.snapshot())
        assert result.status == "complete" and result.metrics["items_failed"] == 0
    assert result.metrics["items_deleted"] == 0
    deletes = [r.path.rsplit("/", 1)[1] for r in world.mock.requests if r.method == "DELETE"]
    assert deletes == ["plain.ics"]
    assert set(world.mock.names()) == names_for(world) | {"a@b.ics", "x+y.ics", "z!.ics"}
    warnings = [l for l in world.lines() if l.get("step") == "foreign_unremovable"]
    assert [(w["level"], w["count"]) for w in warnings] == [("warning", 3), ("warning", 3)]
    assert not any(l.get("error") == "policy_path" for l in world.lines())


def test_never_deletes_the_calendar_url_and_never_writes_outside(world):
    populate(world, 2)
    world.mock.add_calendar()
    world.mock.add_item("foreign.ics")
    world.calendar().round(world.snapshot())
    for r in world.mock.writes():
        assert r.path.startswith(world.mock.calendar_path()) and r.path != world.mock.calendar_path() or \
            r.method == "MKCALENDAR"


class Kill(BaseException):
    """A hard stop of the process at a request boundary (SIGKILL); nothing after it runs."""


def scenario(world):
    """Calendar with own, stale and foreign entries and a changed target: every kind of write in one round."""
    populate(world, 6)
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.mock.add_item("foreign.ics")
    events = world.inventories["course-72243"]
    events[1]["title"] = "geändert"
    world.set_inventory("course-72243", events[:5] + [event_json("panda:event:999", "Neu", day=27)])
    world.set_tombstones({"course-72243": {"panda:event:6": "submission"}})  # the sync removed it (D326)
    world.set_inventory("general-WS2026-27", [event_json("uni-web:WS2026-27:semester", "Semester", kind="date",
                                                                 source="uni-web", subsources=["uni-web"],
                                                                 type="semester")])


@pytest.mark.parametrize("phase", ["before", "after"])
def test_kill_at_every_request_boundary_converges_without_loss_or_duplicate(tmp_path, phase):
    probe = World(tmp_path / "probe")
    scenario(probe)
    start = len(probe.mock.requests)
    probe.calendar().round(probe.snapshot())
    total = len(probe.mock.requests) - start
    target = set(probe.mock.names())
    probe.close()
    assert total >= 5
    for k in range(total):
        w = World(tmp_path / f"{phase}-{k}")
        scenario(w)
        seen = []

        def hook(request, k=k, seen=seen):
            seen.append(request)
            if len(seen) == k + 1:
                raise Kill
        if phase == "before":
            w.mock.before_request = hook
        else:
            w.mock.after_request = hook
        with pytest.raises(Kill):
            w.calendar().round(w.snapshot())
        w.mock.before_request = w.mock.after_request = None
        for _ in range(3):  # a new process continues from the persisted state
            result = w.calendar().round(w.snapshot())
        assert result.status == "complete", (phase, k)
        assert set(w.mock.names()) == target == names_for(w), (phase, k)
        assert len(w.mock.names()) == len(target)
        assert_conditions(w)
        assert set(w.service_state()["items"]) == target
        w.close()


def test_kill_while_saving_the_service_state_keeps_the_old_file_valid(world, monkeypatch):
    populate(world, 3)
    world.calendar().round(world.snapshot())
    before = world.service_state()
    from upb_sync_core.storage import storage as storage_module

    def killed(*a, **kw):
        raise Kill
    monkeypatch.setattr(storage_module.os, "replace", killed)
    events = world.inventories["course-72243"]
    events[0]["title"] = "neu"
    world.set_inventory("course-72243", events)
    with pytest.raises(Kill):
        world.calendar().round(world.snapshot())
    monkeypatch.undo()
    assert world.service_state() == before
    result = world.calendar().round(world.snapshot())
    assert result.status == "complete" and set(world.mock.names()) == names_for(world)


def test_stop_flag_ends_the_round_after_the_running_request(world):
    populate(world, 5)
    count = []

    def stopping():
        return len(world.mock.writes()) >= 3
    result = world.calendar(stopping=stopping).round(world.snapshot())
    assert result.status == "incomplete" and len(world.mock.writes()) == 3
    assert world.service_state()["last_round"]["status"] == "incomplete"
