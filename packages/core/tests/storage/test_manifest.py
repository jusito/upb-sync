"""Manifest in state.json (plan readability §4, RD4)."""

import io
import json

import pytest

from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import manifest, state
from upb_sync_core.storage.storage import Storage


@pytest.fixture
def storage(tmp_path):
    for name in ("data", "state", "logs"):
        (tmp_path / name).mkdir()
    register = SecretRegister()
    log = Log.open_in(tmp_path / "logs", register, strict=True, stderr=io.StringIO())
    yield Storage(tmp_path, register, log)
    log.close()


def example():
    m = manifest.empty()
    course = "data/WS2026-27/Real World Crypto Engineering"
    m["courses"]["72243"] = {"path": course, "semester": "WS2026-27", "shortname": "L.079.05704.WS2627",
                             "fullname": "L.079.05704 Real World Crypto Engineering(in English)",
                             "url": "https://panda.uni-paderborn.de/course/view.php?id=72243"}
    m["sections"]["869334"] = {"course": 72243, "parent": None, "position": 2, "title": "03 TLS",
                               "path": course + "/02 03 TLS"}
    m["activities"]["3516727"] = {"course": 72243, "section": 869334, "position": 5, "name": "Exercise 01",
                                  "module": "assign", "url": "https://panda.uni-paderborn.de/mod/assign/view.php?id=3516727",
                                  "path": course + "/02 03 TLS/05 Exercise 01", "status": {"Abgabestatus": "x"}}
    m["announcements"]["123456"] = {"course": 72243, "date": "2026-10-28", "title": "Titel",
                                    "path": course + "/announcements/2026-10-28 Titel.md"}
    m["grade_items"]["72243"] = {
        "category-67822": {"kind": "category", "parent": None, "position": 1, "name": "CTFs", "values": {}},
        "item-501234": {"kind": "item", "parent": "category-67822", "position": 2, "type": "Manueller Aspekt",
                        "name": "CSR CTF", "values": {"grade": "4,00", "range": "0–5"}, "feedback": "<p>gut</p>"},
        "cm-3516727": {"kind": "item", "parent": None, "position": 0, "name": "Exercise 01", "cmid": 3516727,
                       "values": {"grade": "8,50"}}}
    m["activities"]["3516728"] = {"course": 72243, "section": 869334, "position": 6, "name": "Test 01",
                                  "module": "quiz", "url": "https://panda.uni-paderborn.de/mod/quiz/view.php?id=3516728",
                                  "path": course + "/02 03 TLS/06 Test 01"}
    m["reviews"]["4959675"] = {"course": 72243, "cmid": 3516728, "number": 2,
                               "path": course + "/02 03 TLS/06 Test 01/review-2.md"}
    return m


def test_schema_roundtrip_in_state(storage):
    s = state.State(manifest=example())
    state.save(storage, s)
    raw = json.loads((storage.root / "state/state.json").read_text())
    assert set(raw["manifest"]) == {"courses", "sections", "activities", "announcements", "grade_items", "reviews"}
    assert raw["version"] == 2
    assert state.load(storage).manifest == example()


def test_state_without_reviews_is_read_as_empty(storage):
    """A state.json written before quiz-submissions (no `manifest.reviews`) stays readable; version stays 2."""
    m = example()
    del m["reviews"]
    raw = {"version": 2, "manifest": m}
    (storage.root / "state/state.json").write_text(json.dumps(raw))
    assert state.load(storage).manifest["reviews"] == {}
    assert state.parse(raw).manifest["reviews"] == {}


@pytest.mark.parametrize("change", [
    lambda m: m.update(fremd={}),
    lambda m: m["courses"]["72243"].update(fremd=1),
    lambda m: m["courses"].update({"x": m["courses"]["72243"]}),
    lambda m: m["sections"]["869334"].update(path="data/../x"),
    lambda m: m["sections"]["869334"].update(path="logs/x"),
    lambda m: m["activities"]["3516727"].update(path=m["sections"]["869334"]["path"]),
    lambda m: m["activities"]["3516727"].update(status={"a": 1}),
    lambda m: m["grade_items"]["72243"].update({"row-1": {}}),
    lambda m: m["grade_items"]["72243"]["item-501234"].update(kind="other"),
    lambda m: m.update(submissions={}),
    lambda m: m["announcements"]["123456"].update(date="28.10.2026"),
    lambda m: m["reviews"]["4959675"].update(fremd=1),
    lambda m: m["reviews"]["4959675"].pop("cmid"),
    lambda m: m["reviews"]["4959675"].update(number=0),
    lambda m: m["reviews"]["4959675"].update(number="2"),
    lambda m: m["reviews"]["4959675"].update(path="submissions/x/review-2.md"),
    lambda m: m["reviews"]["4959675"].update(path=m["reviews"]["4959675"]["path"].replace("review-2", "review-3")),
    lambda m: m["reviews"].update({"4959676": {**m["reviews"]["4959675"], "path": m["reviews"]["4959675"]["path"]}}),
    lambda m: m["reviews"].update({"4959676": {**m["reviews"]["4959675"],
                                               "path": m["reviews"]["4959675"]["path"].replace("06 Test", "07 Test")}}),
    lambda m: m["reviews"].update({"x": m["reviews"]["4959675"]}),
])
def test_unknown_keys_and_invalid_values_rejected(storage, change):
    m = example()
    change(m)
    with pytest.raises(ValueError):
        manifest.check(m)
    with pytest.raises(ValueError):
        state.save(storage, state.State(manifest=m))


def test_carry_moves_every_path_below(storage):
    s = state.State(manifest=example())
    course = "data/WS2026-27/Real World Crypto Engineering"
    s.files.append(state.FileEntry("/pluginfile.php/1/a.pdf", None, 1, None, "0" * 64,
                                   course + "/02 03 TLS/05 Exercise 01/a.pdf"))
    s.parts["a" * 16] = {"target": course + "/02 03 TLS/v.mp4", "source_path": "vimp/m1"}
    s.encoding_jobs["a" * 16] = {"copies": [{"target": course + "/x.mp4", "course": 1, "cmid": None},
                                            {"target": "data/WS2026-27/Real World Crypto Engineering 2/x.mp4",
                                             "course": 2, "cmid": None}]}
    manifest.carry(s, course, "data/SS2027/RWCE")
    assert s.manifest["courses"]["72243"]["path"] == "data/SS2027/RWCE"
    assert s.manifest["activities"]["3516727"]["path"] == "data/SS2027/RWCE/02 03 TLS/05 Exercise 01"
    assert s.manifest["announcements"]["123456"]["path"] == "data/SS2027/RWCE/announcements/2026-10-28 Titel.md"
    assert s.files[0].local_path == "data/SS2027/RWCE/02 03 TLS/05 Exercise 01/a.pdf"
    assert s.parts["a" * 16]["target"] == "data/SS2027/RWCE/02 03 TLS/v.mp4"
    assert [c["target"] for c in s.encoding_jobs["a" * 16]["copies"]] == [
        "data/SS2027/RWCE/x.mp4", "data/WS2026-27/Real World Crypto Engineering 2/x.mp4"]
    assert s.manifest["reviews"]["4959675"]["path"] == "data/SS2027/RWCE/02 03 TLS/06 Test 01/review-2.md"


# UD5 (plan user-decisions §4.2, D155): phase, finished, close, grade and sha256 of a loaded review

REVIEW_FIELDS = {"phase": "after_close", "finished": "2026-10-24T17:13:00Z", "close": "2026-11-02T22:59:00Z",
                 "grade": "a" * 64, "sha256": "b" * 64}


@pytest.mark.parametrize("fields", [REVIEW_FIELDS, {**REVIEW_FIELDS, "grade": None},
                                    {"phase": "immediately_after", "grade": None, "sha256": "c" * 64},
                                    {"phase": "later_while_open"}, {}])
def test_review_fields_valid(storage, fields):
    m = example()
    m["reviews"]["4959675"].update(fields)
    manifest.check(m)
    state.save(storage, state.State(manifest=m))
    assert state.load(storage).manifest["reviews"]["4959675"] == {**example()["reviews"]["4959675"], **fields}


@pytest.mark.parametrize("change", [
    {"phase": "during"}, {"phase": None}, {"grade": "A" * 64}, {"grade": "a" * 63}, {"grade": 1},
    {"sha256": None}, {"sha256": "g" * 64}, {"finished": "2026-10-24T17:13:00"}, {"finished": "2026-10-24T17:13:05Z"},
    {"close": "2026-11-02 22:59"}, {"close": None}, {"unknown": 1},
])
def test_review_fields_invalid(storage, change):
    m = example()
    m["reviews"]["4959675"].update({**REVIEW_FIELDS, **change})
    with pytest.raises(ValueError):
        manifest.check(m)


def test_retired_submission_sections_are_dropped_ud10(storage):
    """UD10 (D154): a state.json with `submissions`/`submission_courses` loads; the next save writes it without them;
    the check stays strict."""
    m = example()
    m["submissions"] = {"3516727": {"course": 72243, "path": "submissions/WS2026-27/X/Exercise 01"}}
    m["submission_courses"] = {"72243": "submissions/WS2026-27/X"}
    (storage.root / "state/state.json").write_text(json.dumps({"version": 2, "manifest": m}))
    loaded = state.load(storage)
    assert "submissions" not in loaded.manifest and "submission_courses" not in loaded.manifest
    state.save(storage, loaded)
    raw = json.loads((storage.root / "state/state.json").read_text())
    assert set(raw["manifest"]) == set(manifest.SECTIONS) and "submissions" not in raw["manifest"]
    assert raw["version"] == 2
    with pytest.raises(ValueError):
        manifest.check({**loaded.manifest, "submissions": {}})


# OC21 (plan operator-config §5a.4; D217 (5)): an activity can be a single file with `file: true`.

def _flat(m):
    entry = m["activities"]["3516727"]
    entry.update(module="resource", path=entry["path"] + ".pdf", file=True)
    entry.pop("status")
    return m


def test_flat_activity_is_valid_oc21(storage):
    m = _flat(example())
    manifest.check(m)
    state.save(storage, state.State(manifest=m))
    assert state.load(storage).manifest["activities"]["3516727"]["file"] is True
    manifest.check(example())  # a state without `file` stays valid


@pytest.mark.parametrize("change", [
    lambda m: m["activities"]["3516727"].update(file=False),
    lambda m: m["activities"]["3516727"].update(file="true"),
    lambda m: m["activities"]["3516727"].update(file=1),
    lambda m: m["sections"]["869334"].update(file=True),
    lambda m: m["courses"]["72243"].update(file=True),
])
def test_flat_activity_invalid_forms_oc21(change):
    m = _flat(example())
    change(m)
    with pytest.raises(ValueError):
        manifest.check(m)


# CC19 (plan calendar-confirmation §6.3, D323): optional `submitted` at an activity, UTC to the minute

def test_submitted_stamp_valid_cc19(storage):
    m = example()
    m["activities"]["3516727"]["submitted"] = "2026-11-07T10:12:00Z"
    manifest.check(m)
    state.save(storage, state.State(manifest=m))
    assert state.load(storage).manifest["activities"]["3516727"]["submitted"] == "2026-11-07T10:12:00Z"


@pytest.mark.parametrize("value", ["2026-11-07T10:12:30Z", "2026-11-07T10:12:00+00:00", "", None, 1, True])
def test_submitted_stamp_invalid_cc19(value):
    m = example()
    m["activities"]["3516727"]["submitted"] = value
    with pytest.raises(ValueError):
        manifest.check(m)
