"""OC21 (plan operator-config §5a.4; D217 (8)): the calendar service reads a state with a flat activity."""

from calendar_fixtures import World, event_json


def test_state_with_a_flat_activity_reads_like_without_oc21(tmp_path):
    activity = {"course": 72243, "section": 869334, "position": 1, "name": "Folie", "module": "resource",
                "url": "https://panda.uni-paderborn.de/mod/resource/view.php?id=3516727",
                "path": "data/WS2026-27/Krypto/01 Teil/01 Folie.pdf"}
    snapshots = []
    for flat in (False, True):
        world = World(tmp_path / str(flat))
        world.manifest["activities"]["3516727"] = {**activity, **({"file": True} if flat else {})}
        world.write_state()
        world.set_inventory("course-72243", [event_json("panda:event:930001", course=72243, activity=3516727)])
        snapshots.append(world.snapshot())
        world.close()
    plain, flat = snapshots
    assert flat.names == plain.names and flat.inventories == plain.inventories
    assert flat.digest == plain.digest and flat.invalid == plain.invalid == []


# Plan calendar-confirmation §7 (D321, D327): tombstones, markers, activity names, `submitted` and `finished`

import json  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    w.set_inventory("course-72243", [event_json("panda:event:1"), event_json("panda:event:2")])
    w.set_inventory("general-WS2026-27", [event_json("panda:event:3")])
    w.set_inventory("timetable-WS2026-27", [event_json("panda:event:4")])
    yield w
    w.close()


def test_tombstones_missing_valid_and_invalid(world):
    snap = world.snapshot()
    assert snap.tombstones == {} and not snap.tombstones_invalid
    world.set_tombstones({"course-72243": {"panda:event:9": "submission"}})
    snap = world.snapshot()
    assert snap.tombstones == {"course-72243": {"panda:event:9": {"at": "2026-11-05T09:00:00Z", "activity": None,
                                                                  "type": "submission"}}}
    for raw in ("{kaputt", json.dumps({"version": 1, "removed": {"kurs-1": {}}}), "x" * (8 * 1024 * 1024 + 1)):
        world.set_tombstones(raw=raw)
        snap = world.snapshot()
        assert snap.tombstones == {} and snap.tombstones_invalid


def test_marked_from_event_course_and_semester_candidates(world):
    assert world.snapshot().marked == frozenset()
    world.defer("event:course-72243:panda:event:2", "event:course-72243:panda:event:77")
    assert world.snapshot().marked == {("course-72243", "panda:event:2"), ("course-72243", "panda:event:77")}
    world.defer()
    world.defer("course:72243")
    assert world.snapshot().marked == {("course-72243", "panda:event:1"), ("course-72243", "panda:event:2")}
    world.defer()
    world.defer("semester:WS2026-27", "course:1")
    assert world.snapshot().marked == {("general-WS2026-27", "panda:event:3"), ("timetable-WS2026-27", "panda:event:4")}
    world.defer()
    world.defer("file:data/x.pdf", "activity:5", "section:6", "announcement:7", area="panda:course:72243")
    assert world.snapshot().marked == frozenset()


def test_activity_name_submitted_and_finished_reviews(world):
    course = "data/WS2026-27/Krypto"
    world.manifest["activities"]["3516727"] = {
        "course": 72243, "section": 1, "position": 1, "name": "Blatt 1", "module": "assign", "path": course + "/A",
        "url": "https://panda.uni-paderborn.de/mod/assign/view.php?id=3516727", "submitted": "2026-11-04T08:00:00Z"}
    world.manifest["reviews"] = {
        "1": {"course": 72243, "cmid": 3516728, "number": 2, "path": course + "/Q/review-2.md",
              "finished": "2026-11-03T08:00:00Z"},
        "2": {"course": 72243, "cmid": 3516728, "number": 1, "path": course + "/Q/review-1.md",
              "finished": "2026-11-02T08:00:00Z"},
        "3": {"course": 72243, "cmid": 3516729, "number": 1, "path": course + "/Q2/review-1.md"}}
    world.write_state()
    snap = world.snapshot()
    assert snap.names.activities["3516727"] == {"url": "https://panda.uni-paderborn.de/mod/assign/view.php?id=3516727",
                                                "name": "Blatt 1", "submitted": "2026-11-04T08:00:00Z"}
    assert snap.finished == {3516728: ["2026-11-02T08:00:00Z", "2026-11-03T08:00:00Z"]}


def test_digest_follows_tombstones_markers_activities_and_reviews_only(world):
    digests = [world.snapshot().digest]

    def changed():
        digests.append(world.snapshot().digest)
        return digests[-1] != digests[-2]
    world.defer("file:data/x.pdf", area="panda:course:72243")
    assert not changed()  # a deferral that marks nothing
    world.defer("event:course-72243:panda:event:1")
    assert changed()
    world.set_tombstones({"course-72243": {"panda:event:9": "submission"}})
    assert changed()
    world.manifest["activities"]["5"] = {"course": 72243, "section": 1, "position": 1, "name": "A", "module": "quiz",
                                         "url": "https://panda.uni-paderborn.de/mod/quiz/view.php?id=5",
                                         "path": "data/WS2026-27/Krypto/A"}
    world.write_state()
    assert changed()
    world.manifest["activities"]["5"]["name"] = "B"
    world.write_state()
    assert changed()
    world.manifest["reviews"] = {"1": {"course": 72243, "cmid": 5, "number": 1,
                                       "path": "data/WS2026-27/Krypto/A/review-1.md"}}
    world.write_state()
    assert not changed()  # a review without `finished` completes nothing
    world.manifest["reviews"]["1"]["finished"] = "2026-11-02T08:00:00Z"
    world.write_state()
    assert changed()
    assert not changed()
