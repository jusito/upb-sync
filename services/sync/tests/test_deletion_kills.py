"""Fault injection in the deletion phase (plan deletion §10; DEL21, K1–K10).

Every mutating file operation of the storage layer is a numbered point (`helpers.kills`). Per area: a kill at every
point, a torn write at every `write`, an `OSError` (EACCES, ENOSPC, EIO) once at every point. After each case:
`state.json` is valid, no foreign path changed, every own file in `data/` is complete or gone; then two clean runs
equal the reference of clean runs without a fault (tree, state, stores).

A run here is what the CLI does around the deletion phase: the temp and part cleanup at the start, the source write
of the events (K5) and `deletion.run`.
"""

import errno
import hashlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from helpers.kills import Injector, Killed, injected, snapshot
from upb_sync import deletion
from upb_sync.deletion import CourseListing, CourseReading, Readings
from upb_sync_core.output.log import Log
from upb_sync_core.run import Area, AreaStatus
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import state as status
from upb_sync_core.storage.state import FileEntry
from upb_sync_core.storage.storage import Storage

NOW = "2026-11-07T10:00:00Z"
C, D = 980011, 980012
COURSE, OTHER = "data/WS2026-27/Kurs", "data/WS2026-27/Anderer"
FOREIGN = {"notiz.txt": b"meine Notiz", ".stignore": b"*.tmp", "x.sync-conflict-1.pdf": b"konflikt"}
ERRNOS = (errno.EACCES, errno.ENOSPC, errno.EIO)


@dataclass
class Scenario:
    """A start state (`build`) and the reading of every run."""

    build: callable
    readings: callable  # root → Readings
    areas: list
    events: callable = None  # root → events plans written by the "source" before the phase (K5)
    foreign: list = field(default_factory=list)  # folders that hold the foreign files


def _sha(body):
    return hashlib.sha256(body).hexdigest()


class Builder:
    def __init__(self, root):
        self.root = root
        for name in ("data", "state", "logs"):
            (root / name).mkdir(parents=True, exist_ok=True)
        self.state = status.State()
        self.state.health.update({f"panda:course:{c}:{m}": 0 for c in (C, D) for m in ("files", "sections",
                                                                                        "activities")})
        self.state.health.update({f"panda:announcements:{c}:announcements": 0 for c in (C, D)})

    def course(self, course, folder, semester="WS2026-27", role="student"):
        self.state.manifest["courses"][str(course)] = {"path": folder, "semester": semester, "shortname": "k",
                                                       "fullname": "k", "url": "u"}
        self.state.courses[str(course)] = {"semester": semester, "shortname": "k", "inprogress": False, "role": role}
        (self.root / folder).mkdir(parents=True, exist_ok=True)
        for name in ("instructions.md", "grades.md", "events.md"):
            (self.root / folder / name).write_text(name)
        (self.root / folder / "events.json").write_text('{"events": [], "version": 2}')
        (self.root / "state/events").mkdir(exist_ok=True)
        (self.root / f"state/events/course-{course}.json").write_text('{"events": [], "version": 2}')

    def section(self, sid, course, path, parent=None):
        self.state.manifest["sections"][str(sid)] = {"course": course, "parent": parent, "position": 1,
                                                     "title": "S", "path": path}
        (self.root / path).mkdir(parents=True, exist_ok=True)

    def activity(self, cmid, course, section, path, *, flat=False, module="resource"):
        entry = {"course": course, "section": section, "position": 1, "name": "A", "module": module, "url": "u",
                 "path": path}
        if flat:
            entry["file"] = True
        else:
            (self.root / path).mkdir(parents=True, exist_ok=True)
            (self.root / path / "instructions.md").write_text("i")
        self.state.manifest["activities"][str(cmid)] = entry

    def file(self, rel, source=None):
        body = f"Inhalt {rel}".encode() * 20
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_bytes(body)
        self.state.files.append(FileEntry(source or "/pluginfile.php/1/" + _sha(rel.encode())[:12], None, len(body),
                                          None, _sha(body), rel))

    def job(self, main, copies=(), course=C, key=None):
        key = key or _sha(main.encode())[:16]
        raw = self.root / "state/parts" / f"{key}.part"
        raw.parent.mkdir(exist_ok=True)
        raw.write_bytes(b"roh" * 10)
        self.state.parts[key] = {"source_identity": "2" * 64, "source_path": "vimp/m1", "target": main, "length": 30,
                                 "complete": True, "sha256": _sha(b"roh" * 10),
                                 "version": {"etag": None, "size": 30, "last_modified": None}, "etag": None,
                                 "total": 30}
        self.state.encoding_jobs[key] = {
            "inputs": [key], "source_content_sha256": "1" * 64, "source_path": "vimp/m1",
            "version": {"etag": None, "size": 30, "last_modified": None}, "source_identity": "2" * 64, "tracks": [],
            "audio": None, "duration": 3.0, "course": course, "cmid": None,
            "copies": [{"target": t, "course": c, "cmid": None} for t, c in copies], "since": "2026-11-01T10:00:00.000000Z"}

    def foreign(self, folder):
        for name, body in FOREIGN.items():
            (self.root / folder / name).write_bytes(body)
        (self.root / folder / ".stfolder").mkdir(exist_ok=True)

    def save(self):
        register = SecretRegister()
        status.save(Storage(self.root, register, Log.only_stderr(register, strict=True, stderr=io.StringIO())),
                    self.state)


def _reading(course, *, sections=(), activities=(), seen=(), kept=(), announcements=frozenset()):
    return CourseReading(course, True, frozenset(sections), frozenset(activities), frozenset(seen), frozenset(kept),
                         announcements, {"sections": len(sections), "activities": len(activities), "files": len(seen)})


def _course_areas(*courses):
    return [Area(f"panda:{kind}:{c}", AreaStatus.COMPLETE) for c in courses for kind in ("course", "announcements")]


def run_once(root, scenario, injector=None, monkeypatch=None):
    """One run as the CLI does it; with `injector` every storage operation is a numbered point."""
    register = SecretRegister()
    log = Log.only_stderr(register, strict=True, stderr=io.StringIO())
    storage = Storage(root, register, log)

    def body():
        storage.remove_temp_leftovers()
        try:
            status.remove_unreferenced_parts(storage)
        except (OSError, ValueError):
            pass
        readings = scenario.readings(root)
        areas = list(scenario.areas)
        if scenario.events is not None:
            try:
                areas += scenario.events(storage, readings)
            except OSError:  # the source failed (the CLI makes it an incomplete area): nothing is released
                readings.events.clear()
                areas.append(Area("panda", AreaStatus.INCOMPLETE))
        return deletion.run(storage, log, areas, readings, "full", now=NOW)

    if injector is None:
        return body()
    with injected(monkeypatch, injector):
        return body()


def picture(root):
    """Tree of data/, the state without nothing variable, the stores and raw files."""
    state = json.loads((root / "state/state.json").read_text())
    stores = {p.name: p.read_bytes() for p in sorted((root / "state/events").glob("*.json"))} \
        if (root / "state/events").is_dir() else {}
    parts = sorted(p.name for p in (root / "state/parts").glob("*")) if (root / "state/parts").is_dir() else []
    journal = sorted(p.name for p in (root / "state/temp-journal").glob("*")) \
        if (root / "state/temp-journal").is_dir() else []
    return snapshot(root, "data"), state, stores, parts, journal


def _check_after_fault(root, template, scenario):
    """state.json valid, foreign paths unchanged, every own file in data/ complete or gone."""
    status.parse(json.loads((root / "state/state.json").read_text()))
    before = snapshot(template, "data")
    after = snapshot(root, "data")
    for folder in scenario.foreign:
        for name, body in FOREIGN.items():
            assert (root / folder / name).read_bytes() == body, (folder, name)
    for rel, body in after.items():
        name = rel.rsplit("/", 1)[-1]
        if body is None or name.startswith(".tmp-"):
            continue  # a journaled temp file: the next start removes it
        if name in ("events.json", "events.md", "timetable.json"):
            if name != "events.md":
                json.loads(body)
            continue
        assert before.get(rel) == body, rel


class _ErrorThenKill(Injector):
    """K6 (DS-R2): `OSError` at point `at`, then a kill at point `kill`."""

    def __init__(self, at, kill, error):
        super().__init__(at=at, error=error)
        self.kill = kill

    def step(self, kind):
        what = super().step(kind)
        if what is None and self.count == self.kill:
            self.dead = True
            return "kill"
        return what


def run_matrix(tmp_path, monkeypatch, scenario, *, error_then_kill=False, prepare=0):
    """`prepare`: clean runs on the start state first (a deferral run, so that the matrix covers the confirming
    run that deletes)."""
    template = tmp_path / "template"
    scenario.build(Builder(template))
    for _ in range(prepare):
        run_once(template, scenario)
    reference = tmp_path / "reference"
    shutil.copytree(template, reference, symlinks=True)
    for _ in range(3):
        run_once(reference, scenario)
    expected = picture(reference)
    counter = Injector()
    probe = tmp_path / "probe"
    shutil.copytree(template, probe, symlinks=True)
    run_once(probe, scenario, counter, monkeypatch)
    kinds = list(counter.kinds)
    cases = [(k, Injector(at=k)) for k in range(1, len(kinds) + 1)]
    cases += [(k, Injector(at=k, torn=True)) for k in range(1, len(kinds) + 1) if kinds[k - 1] == "write"]
    cases += [(k, Injector(at=k, error=e)) for k in range(1, len(kinds) + 1) for e in ERRNOS]
    if error_then_kill:
        cases += [(k, _ErrorThenKill(k, j, errno.EACCES)) for k in range(1, len(kinds) + 1)
                  if kinds[k - 1] == "unlink" for j in range(k + 1, len(kinds) + 2)]
    failures = []
    for n, (k, injector) in enumerate(cases):
        v = tmp_path / f"case{n}"
        shutil.copytree(template, v, symlinks=True)
        try:
            run_once(v, scenario, injector, monkeypatch)
        except Killed:
            pass
        try:
            _check_after_fault(v, template, scenario)
            run_once(v, scenario)
            run_once(v, scenario)
            got = picture(v)
        except Exception as exc:  # noqa: BLE001 - every escaping exception is a finding
            failures.append((k, kinds[k - 1], type(injector).__name__, injector.error, type(exc).__name__,
                             str(exc)[:200]))
            continue
        if got != expected:
            failures.append((k, kinds[k - 1], injector.error, injector.torn, _difference(got, expected)))
        shutil.rmtree(v)
    return kinds, len(cases), failures


def _difference(got, expected):
    names = ("data", "state", "stores", "parts", "journal")
    out = []
    for name, a, b in zip(names, got, expected):
        if a != b:
            if isinstance(a, dict):
                out.append((name, sorted(set(a) ^ set(b)), sorted(k for k in set(a) & set(b) if a[k] != b[k])[:5]))
            else:
                out.append((name, a, b))
    return out


POINTS = {}  # area → number of points, written into the closing note of the plan


def _record(name, kinds, cases):
    POINTS[name] = (len(kinds), cases)
    print(f"{name}: {len(kinds)} points, {cases} cases")


# K1 a vanished file: file, part of an unfinished download, job recipients (copy, promotion, all gone)

A1 = f"{COURSE}/01 S/Folien"
MAIN1, COPY1 = f"{A1}/v1.mp4", f"{OTHER}/v1.mp4"
MAIN2, COPY2 = f"{A1}/v2.mp4", f"{A1}/v2-kopie.mp4"
MAIN3 = f"{A1}/v3.mp4"


def _k1_build(b):
    b.course(C, COURSE)
    b.course(D, OTHER)
    b.section(10, C, f"{COURSE}/01 S")
    b.activity(1, C, 10, A1)
    b.file(f"{A1}/a.pdf")
    b.file(f"{A1}/b.pdf")
    for n in range(10):  # seen files: the vanished ones stay below the mass guard
        b.file(f"{A1}/keep{n}.pdf")
    b.file(f"{A1}/sub/c.pdf")
    b.state.parts["f" * 16] = {"target": f"{A1}/d.pdf", "source_path": "/pluginfile.php/1/d.pdf", "length": 3}
    (b.root / "state/parts").mkdir(exist_ok=True)
    (b.root / "state/parts" / ("f" * 16 + ".part")).write_bytes(b"abc")
    b.job(MAIN1, [(COPY1, D)])  # main vanishes, the copy in D stays: promotion
    b.job(MAIN2, [(COPY2, C)])  # the copy vanishes
    b.job(MAIN3)  # all recipients vanish
    b.file(MAIN1, "vimp/m1")  # an older encoded version at the vanishing main target
    b.foreign(A1)
    b.save()


def _k1_readings(root):
    keep = {f"{A1}/keep{n}.pdf" for n in range(10)}
    return Readings(courses={C: _reading(C, sections={10}, activities={1}, seen={f"{A1}/b.pdf", MAIN2, *keep}),
                             D: _reading(D, seen={COPY1})})


def test_k1_vanished_file_part_and_job_recipients(tmp_path, monkeypatch):
    scenario = Scenario(_k1_build, _k1_readings, _course_areas(C, D), foreign=[A1])
    kinds, cases, failures = run_matrix(tmp_path, monkeypatch, scenario)
    _record("K1", kinds, cases)
    assert {"unlink", "rename"} <= set(kinds) and not failures, failures[:5]
    reference = tmp_path / "reference"
    state = status.load(Storage(reference, SecretRegister(), Log.only_stderr(SecretRegister(), strict=True,
                                                                             stderr=io.StringIO())))
    jobs = {state.parts[j["inputs"][0]]["target"]: j["copies"] for j in state.encoding_jobs.values()}
    assert jobs == {COPY1: [], MAIN2: []}
    assert sorted(f.local_path for f in state.files) == sorted([f"{A1}/b.pdf", *(f"{A1}/keep{n}.pdf" for n in range(10))])


# K2 activities without and with D40 content, flat and folder; K3 section and subsection; K4 announcement

def _k2_build(b):
    b.course(C, COURSE)
    b.section(10, C, f"{COURSE}/01 S")
    b.section(11, C, f"{COURSE}/01 S/01 U", parent=10)
    b.section(12, C, f"{COURSE}/02 Weg")
    b.activity(1, C, 10, f"{COURSE}/01 S/Folien")
    b.file(f"{COURSE}/01 S/Folien/a.pdf")
    (b.root / COURSE / "01 S/Folien/my-submission").mkdir()
    (b.root / COURSE / "01 S/Folien/my-submission/online-text.md").write_text("t")
    b.activity(2, C, 10, f"{COURSE}/01 S/Blatt.pdf", flat=True)
    b.file(f"{COURSE}/01 S/Blatt.pdf")
    b.activity(3, C, 10, f"{COURSE}/01 S/Test", module="quiz")
    b.state.manifest["reviews"]["5"] = {"course": C, "cmid": 3, "number": 1, "path": f"{COURSE}/01 S/Test/review-1.md"}
    (b.root / COURSE / "01 S/Test/review-1.md").write_text("Review")
    (b.root / COURSE / "01 S/Test/feedback.md").write_text("Gut")
    b.file(f"{COURSE}/01 S/Test/review-1/bild.png")
    b.file(f"{COURSE}/01 S/Test/aufgabe.pdf")
    b.activity(4, C, 12, f"{COURSE}/02 Weg/Alt")
    b.foreign(f"{COURSE}/01 S/Folien")
    b.save()


def _k2_readings(root):
    return Readings(courses={C: _reading(C, sections={10}, activities=set(), seen=set())})


def test_k2_k3_activities_and_sections(tmp_path, monkeypatch):
    scenario = Scenario(_k2_build, _k2_readings, _course_areas(C), foreign=[f"{COURSE}/01 S/Folien"])
    kinds, cases, failures = run_matrix(tmp_path, monkeypatch, scenario, prepare=1)
    _record("K2+K3", kinds, cases)
    assert {"unlink", "rmdir"} <= set(kinds) and not failures, failures[:5]


def _k4_build(b):
    b.course(C, COURSE)
    for i in (7, 8):
        stem = f"{COURSE}/announcements/2026-10-0{i} N{i}"
        b.state.manifest["announcements"][str(i)] = {"course": C, "date": f"2026-10-0{i}", "title": "N",
                                                     "path": stem + ".md"}
        (b.root / stem).parent.mkdir(parents=True, exist_ok=True)
        (b.root / (stem + ".md")).write_text("N")
        b.file(f"{stem}/a{i}.pdf")
    b.save()


def test_k4_announcement(tmp_path, monkeypatch):
    scenario = Scenario(_k4_build, lambda root: Readings(courses={C: _reading(C, announcements=frozenset({8}),
                                                                              seen={f"{COURSE}/announcements/2026-10-08 N8/a8.pdf"})}),
                        _course_areas(C))
    kinds, cases, failures = run_matrix(tmp_path, monkeypatch, scenario)
    _record("K4", kinds, cases)
    assert "unlink" in kinds and not failures, failures[:5]


# K5 events: a move of E from course-<id> (A) to general-<sem> (B) and the removal of a candidate in A

def _k5_build(b):
    b.save()
    _k5_source(b.root, first=True)


def _k5_targets(root):
    from upb_sync_core.events.panda import PandaDestinations

    return PandaDestinations({980001: root / "data/WS2026-27/A"}, {})


def _k5_raw(*, first):
    from datetime import UTC, datetime
    from test_deletion_run import EVENTS_NOW, moodle_event
    from upb_sync_core.events.panda import PandaEventsRaw

    t = lambda day: datetime(2026, 10, day, 10, tzinfo=UTC)  # noqa: E731
    if first:
        events = [moodle_event(9000005, 980001, t(5)), moodle_event(9000006, 980001, t(6))]
    else:  # E's course becomes unknown: it moves to general; 9000006 vanished
        events = [moodle_event(9000005, 1, t(5))]
    months = {(2026, 10): {"weeks": [{"days": [{"events": events}]}]}}
    return PandaEventsRaw(b"BEGIN:VCALENDAR\nEND:VCALENDAR", EVENTS_NOW, months, EVENTS_NOW, ())


def _k5_source(root, *, first=False, storage=None):
    """Prepare and write as the PANDA source does; returns (plan, areas)."""
    from types import SimpleNamespace
    from test_deletion_run import EVENTS_NOW
    from upb_sync_core.events.panda import prepare_panda, write_panda

    register = SecretRegister()
    log = Log.only_stderr(register, strict=True, stderr=io.StringIO())
    storage = storage or Storage(root, register, log)
    u = SimpleNamespace(storage=storage, register=storage._register, log=storage._log)
    plan = prepare_panda(u, _k5_raw(first=first), _k5_targets(root), now=EVENTS_NOW)
    state = status.load(storage)
    areas = write_panda(u, plan, state, complete=plan.complete, delete=plan.complete if first else frozenset())
    status.save(storage, state)
    if first:  # the baseline of both stores
        state = status.load(storage)
        state.health.update({"events:course-980001:panda-ics:events": 0, "events:course-980001:panda-month-view:events": 0,
                             "events:general-WS2026-27:panda-ics:events": 0,
                             "events:general-WS2026-27:panda-month-view:events": 0})
        status.save(storage, state)
    return plan, areas


def _stores(root):
    from upb_sync_core.events.store import state_path  # noqa: F401

    found = {}
    for key in ("course-980001", "general-WS2026-27"):
        path = root / f"state/events/{key}.json"
        found[key] = {e["id"] for e in json.loads(path.read_text())["events"]} if path.exists() else set()
    return found


def test_k5_events_move_between_stores_and_a_removal(tmp_path, monkeypatch):
    holder = {}

    def events(storage, readings):
        plan, areas = _k5_source(storage.root, storage=storage)
        readings.events.append(("panda", plan))
        holder["plan"] = plan
        return areas

    scenario = Scenario(_k5_build, lambda root: Readings(), [], events=events)
    template = tmp_path / "t0"
    scenario.build(Builder(template))
    kinds, cases, failures = run_matrix(tmp_path, monkeypatch, scenario)
    _record("K5", kinds, cases)
    assert not failures, failures[:5]
    assert _stores(tmp_path / "reference") == {"course-980001": set(), "general-WS2026-27": {"panda:event:9000005"}}
    # the invariant at every write boundary: E is in A or B or both, never in neither
    counter = Injector()
    probe = tmp_path / "probe2"
    shutil.copytree(template, probe)
    run_once(probe, scenario, counter, monkeypatch)
    for k in range(1, counter.count + 1):
        for injector in (Injector(at=k), Injector(at=k, error=errno.EIO)):
            v = tmp_path / f"inv{k}-{injector.error}"
            shutil.copytree(template, v)
            try:
                run_once(v, scenario, injector, monkeypatch)
            except Killed:
                pass
            stores = _stores(v)
            assert "panda:event:9000005" in stores["course-980001"] | stores["general-WS2026-27"], k
            shutil.rmtree(v)


# KS1–KS4 (plan calendar-confirmation §9.1, D326): tombstones at every point of a store write. A tombstone appears
# only after the store no longer holds its ID and goes before the store holds it again, so a fault leaves at most a
# missing tombstone, never a stale one; a rebuild without predecessor starts without old tombstones.

def _ks_raw(events):
    from datetime import UTC, datetime
    from test_deletion_run import EVENTS_NOW, moodle_event
    from upb_sync_core.events.panda import PandaEventsRaw

    found = [moodle_event(i, course, datetime(2026, 10, i % 20 + 1, 10, tzinfo=UTC)) for i, course in events]
    return PandaEventsRaw(b"BEGIN:VCALENDAR\nEND:VCALENDAR", EVENTS_NOW,
                          {(2026, 10): {"weeks": [{"days": [{"events": found}]}]}}, EVENTS_NOW, ())


def _ks_events(delivered):
    def events(storage, readings):
        from types import SimpleNamespace
        from test_deletion_run import EVENTS_NOW
        from upb_sync_core.events.panda import prepare_panda, write_panda

        u = SimpleNamespace(storage=storage, register=storage._register, log=storage._log)
        plan = prepare_panda(u, _ks_raw(delivered), _k5_targets(storage.root), now=EVENTS_NOW)
        state = status.load(storage)
        areas = write_panda(u, plan, state, complete=plan.complete, delete=frozenset())
        status.save(storage, state)
        readings.events.append(("panda", plan))
        return areas
    return events


def _tombstone_book(root):
    from upb_sync_core.events import tombstones
    path = root / "state" / tombstones.FILE
    if not path.exists():
        return {}
    return {k: set(v) for k, v in tombstones.parse(json.loads(path.read_text())).items()}


def _no_stale_tombstone(root):
    """KS3 included: the file parses (never half written); no tombstone names an ID its state copy holds."""
    for key, ids in _tombstone_book(root).items():
        path = root / f"state/events/{key}.json"
        held = {e["id"] for e in json.loads(path.read_text())["events"]} if path.exists() else set()
        assert not ids & held, (key, ids & held)


A_FIRST = [(9000005, 980001), (9000006, 980001), (9000007, 980001)]
A_MOVED = [(9000005, 1), (9000007, 980001)]  # E moves to general (phase 1 keeps both copies, KS4), 6 goes


def _ks_template(root, variant):
    b = Builder(root)
    b.save()
    run_once(root, Scenario(lambda b: None, lambda r: Readings(), [], events=_ks_events(A_FIRST)))
    state = json.loads((root / "state/state.json").read_text())
    state["health"].update({f"events:{k}:{s}:events": 0 for k in ("course-980001", "general-WS2026-27")
                            for s in ("panda-ics", "panda-month-view")})
    (root / "state/state.json").write_text(json.dumps(state))
    if variant == "remove":
        return A_MOVED
    run_once(root, Scenario(lambda b: None, lambda r: Readings(), [], events=_ks_events(A_MOVED)))
    assert _tombstone_book(root) == {"course-980001": {"panda:event:9000005", "panda:event:9000006"}}
    if variant == "rebuild":  # the state copy of A is lost: the next write has no predecessor (KS2a)
        (root / "state/events/course-980001.json").unlink()
        return A_MOVED
    return [(9000005, 1), (9000006, 980001), (9000007, 980001)]  # 6 comes back (KS2)


@pytest.mark.parametrize("variant", ["remove", "readd", "rebuild"])
def test_ks_tombstones_at_every_point_never_stale(tmp_path, monkeypatch, variant):
    template = tmp_path / "template"
    delivered = _ks_template(template, variant)
    scenario = Scenario(lambda b: None, lambda r: Readings(), [], events=_ks_events(delivered))
    reference = tmp_path / "reference"
    shutil.copytree(template, reference)
    for _ in range(3):
        run_once(reference, scenario)
    expected, expected_book = picture(reference), _tombstone_book(reference)
    _no_stale_tombstone(reference)
    counter = Injector()
    probe = tmp_path / "probe"
    shutil.copytree(template, probe)
    run_once(probe, scenario, counter, monkeypatch)
    kinds = list(counter.kinds)
    cases = [Injector(at=k) for k in range(1, len(kinds) + 1)]
    cases += [Injector(at=k, torn=True) for k in range(1, len(kinds) + 1) if kinds[k - 1] == "write"]
    cases += [Injector(at=k, error=errno.EIO) for k in range(1, len(kinds) + 1)]
    failures = []
    for n, injector in enumerate(cases):
        v = tmp_path / f"ks{n}"
        shutil.copytree(template, v)
        try:
            run_once(v, scenario, injector, monkeypatch)
        except Killed:
            pass
        try:
            _no_stale_tombstone(v)
            run_once(v, scenario)
            run_once(v, scenario)
            _no_stale_tombstone(v)
            book = _tombstone_book(v)
            assert all(book.get(k, set()) <= ids for k, ids in expected_book.items()) and set(book) <= set(
                expected_book) | {"general-WS2026-27"}, (book, expected_book)
            assert picture(v) == expected
        except Exception as exc:  # noqa: BLE001 - every escaping exception is a finding
            failures.append((injector.at, kinds[injector.at - 1], injector.torn, injector.error, str(exc)[:300]))
        shutil.rmtree(v)
    _record(f"KS-{variant}", kinds, len(cases))
    assert not failures, failures[:5]
    if variant == "rebuild":
        assert "course-980001" not in expected_book  # old tombstones of A never survive a rebuild
    else:
        assert expected_book == {"course-980001": {"panda:event:9000005", "panda:event:9000006"}
                                 if variant == "remove" else {"panda:event:9000005"}}


@pytest.mark.parametrize("variant", ["remove", "readd", "rebuild"])
def test_ks_calendar_after_a_kill_deletes_only_after_tombstones_and_never_after_a_rebuild(tmp_path, monkeypatch,
                                                                                          variant):
    """§9.1 for every row: after a kill at any point the calendar never deletes a resource whose ID the store still
    holds or that the sync did not remove (no task without a removed due event either); then a loss of the state
    copy and a rebuild without the IDs in question deletes nothing."""
    from upb_sync_core.events.store import write
    from upb_sync_calendar_sync import ical, tasks

    template = tmp_path / "template"
    delivered = _ks_template(template, variant)
    scenario = Scenario(lambda b: None, lambda r: Readings(), [], events=_ks_events(delivered))
    counter = Injector()
    probe = tmp_path / "probe"
    shutil.copytree(template, probe)
    run_once(probe, scenario, counter, monkeypatch)
    failures, deleting = [], 0
    for k in range(1, counter.count + 1):
        v = tmp_path / f"kc{k}"
        shutil.copytree(template, v)
        mock, round_, lines, log = _calendar(v)
        try:
            round_()  # the calendar of the state before the run
            try:
                run_once(v, scenario, Injector(at=k), monkeypatch)
            except Killed:
                pass
            start = len(mock.requests)
            round_()
            deleted = {r.path.rsplit("/", 1)[1] for r in mock.requests[start:] if r.method == "DELETE"}
            book = _tombstone_book(v)
            stores = {}
            for key in ("course-980001", "general-WS2026-27"):
                path = v / f"state/events/{key}.json"
                stores[key] = {e["id"] for e in json.loads(path.read_text())["events"]} if path.exists() else set()
            allowed = {ical.item_name(key, i) + ".ics" for key, ids in book.items() for i in ids - stores.get(key, set())}
            allowed |= {tasks.task_name(key, 9900000 + int(i.rsplit(":", 1)[1]) % 1000) + ".ics"
                        for key, ids in book.items() for i in ids - stores.get(key, set())}
            held = {ical.item_name(key, i) + ".ics" for key, ids in stores.items() for i in ids}
            if not deleted <= allowed or deleted & held:
                failures.append((k, counter.kinds[k - 1], sorted(deleted - allowed), sorted(deleted & held)))
            deleting += bool(deleted)
            # loss of the state copy of A and a rebuild without the IDs in question: nothing goes
            register = SecretRegister()
            storage = Storage(v, register, Log.only_stderr(register, strict=True, stderr=io.StringIO()))
            (v / "state/events/course-980001.json").unlink(missing_ok=True)
            write(storage, register, "course-980001", v / "data/WS2026-27/A/events.json", [])
            start = len(mock.requests)
            round_()
            if any(r.method == "DELETE" for r in mock.requests[start:]):
                failures.append((k, counter.kinds[k - 1], "delete after the rebuild"))
        finally:
            log.close()
        shutil.rmtree(v)
    assert not failures, failures[:5]
    assert deleting if variant == "remove" else True  # the matrix covers rounds that delete after tombstones
    _record(f"KS-calendar-{variant}", counter.kinds, counter.count)


# K6 course deletion (with OSError then kill, DS-R2); K7 semester part

def _k6_build(b):
    b.course(C, "data/SS2025/Alt")
    b.section(10, C, "data/SS2025/Alt/01 S")
    b.activity(1, C, 10, "data/SS2025/Alt/01 S/A")
    b.file("data/SS2025/Alt/01 S/A/a.pdf")
    b.file("data/SS2025/Alt/01 S/A/b.pdf")
    (b.root / "data/SS2025/general").mkdir(parents=True)
    for name in ("events.json", "events.md", "timetable.json"):
        (b.root / "data/SS2025/general" / name).write_text("{}" if name.endswith(".json") else "x")
    for key in ("general-SS2025", "timetable-SS2025"):
        (b.root / f"state/events/{key}.json").write_text('{"events": [], "version": 2}')
        b.state.health[f"events:{key}:rules:events"] = 0  # the baselines the event areas set
    b.course(D, OTHER)
    b.foreign(OTHER)
    b.state.health["panda:course-list:courses"] = 0
    b.save()


def _k6_readings(root):
    return Readings(listing=CourseListing(frozenset({C, D}), frozenset({D}), "WS2026-27"))


def test_k6_k7_course_and_semester_part(tmp_path, monkeypatch):
    scenario = Scenario(_k6_build, _k6_readings, [Area("panda:course-list", AreaStatus.COMPLETE)], foreign=[OTHER])
    kinds, cases, failures = run_matrix(tmp_path, monkeypatch, scenario, error_then_kill=True)
    _record("K6+K7", kinds, cases)
    assert {"unlink", "rmdir"} <= set(kinds) and not failures, failures[:5]
    reference = json.loads((tmp_path / "reference/state/state.json").read_text())
    assert set(reference["retired_stores"]) == {f"course-{C}", "general-SS2025", "timetable-SS2025"}
    assert not (tmp_path / "reference/data/SS2025").exists()


# K8 a kill in the middle of a confirmed deletion: the next run goes on without a new deferral

def _k8_build(b):
    b.course(C, COURSE)
    b.section(10, C, f"{COURSE}/01 S")
    b.activity(1, C, 10, f"{COURSE}/01 S/A")
    names = [f"{COURSE}/01 S/A/{n}.pdf" for n in "abcdef"]
    for n in names:
        b.file(n)
    b.state.deferred[f"panda:course:{C}"] = {"since": NOW, "rule": "mass",
                                            "candidates": sorted(f"file:{n}" for n in names[:4])}
    b.save()


def test_k8_confirmed_deletion_goes_on_without_a_new_deferral(tmp_path, monkeypatch):
    seen = {f"{COURSE}/01 S/A/{n}.pdf" for n in "ef"}
    scenario = Scenario(_k8_build, lambda root: Readings(courses={C: _reading(C, sections={10}, activities={1},
                                                                              seen=seen)}), _course_areas(C))
    kinds, cases, failures = run_matrix(tmp_path, monkeypatch, scenario)
    _record("K8", kinds, cases)
    assert not failures, failures[:5]
    template = tmp_path / "template"
    for k in range(1, len(kinds) + 1):
        v = tmp_path / f"k8-{k}"
        shutil.copytree(template, v)
        try:
            run_once(v, scenario, Injector(at=k), monkeypatch)
        except Killed:
            pass
        areas = run_once(v, scenario)
        assert all(a.status is AreaStatus.COMPLETE for a in areas), (k, areas)
        assert json.loads((v / "state/state.json").read_text())["deferred"] == {}
        shutil.rmtree(v)


def _calendar(root):
    """The calendar service against the CalDAV mock (as `calendar_fixtures` of the calendar tests builds it)."""
    import base64
    import httpx
    from helpers.dav_mock import HOST, PORT, DavMock
    from upb_sync_core.net import rules
    from upb_sync_core.net.client import DavClient
    from upb_sync_core.net.transport import Transport
    from upb_sync_calendar_sync import dav, ical, service, snapshot as calendar_snapshot

    mock = DavMock()
    register = SecretRegister()
    authorization = "Basic " + base64.b64encode(f"{mock.user}:{mock.secret}".encode()).decode()
    register.remember(mock.secret)
    register.remember(authorization.split()[1])
    log = Log.open_in(root / "logs", register, strict=True, stderr=io.StringIO(), prefix="calendar-")
    dav_rules = rules.DavRules(HOST, PORT, "/", ical.mkcalendar_body(dav.DISPLAYNAME),
                               ical.mkcalendar_body(dav.TASKS_DISPLAYNAME, "VTODO"))

    def round_():
        client = DavClient(dav_rules, log, Transport(httpx.MockTransport(mock.handle)), authorization)
        calendar = service.Calendar(Storage(root, register, log), log, register, client, dav_rules)
        calendar.round(calendar_snapshot.read(root))

    def lines():
        return [json.loads(z) for p in (root / "logs").glob("calendar-*.log") for z in p.read_text().splitlines()]

    return mock, round_, lines, log


def test_k10_calendar_round_between_kill_and_the_next_runs(tmp_path, monkeypatch):
    root = tmp_path / "k10"
    _k6_build(Builder(root))
    events = [{"id": f"panda:event:{20 + i}", "source": "panda", "subsources": ["panda-ics"], "type": "submission",
               "title": "Termin", "time": {"kind": "time-point", "start": f"2026-11-0{3 + i}T10:00:00+01:00"},
               "binding": True, "attribution": "safe", "fetched": "2026-11-01T00:00:00Z"} for i in range(3)]
    (root / f"state/events/course-{C}.json").write_text(json.dumps({"version": 2, "events": events}))
    state = json.loads((root / "state/state.json").read_text())
    state["runs"] = [{"time": "2026-11-04T10:00:00Z", "exit_code": 0, "scope": "full"}]
    (root / "state/state.json").write_text(json.dumps(state))
    mock, round_, lines, log = _calendar(root)
    try:
        round_()
        assert len(mock.names()) == 3
        scenario = Scenario(_k6_build, _k6_readings, [Area("panda:course-list", AreaStatus.COMPLETE)])
        counter = Injector()
        probe = tmp_path / "probe"
        shutil.copytree(root, probe)
        run_once(probe, scenario, counter, monkeypatch)
        save = max(i for i, kind in enumerate(counter.kinds, 1) if kind == "create")  # the state save
        try:
            run_once(root, scenario, Injector(at=save), monkeypatch)
        except Killed:
            pass
        assert not (root / f"state/events/course-{C}.json").exists()
        before = len(mock.requests)
        round_()
        assert len(mock.names()) == 3  # missing without retired_stores: no tombstone, no DELETE (D8, CC17)
        assert not any(r.method == "DELETE" for r in mock.requests[before:])
        assert not any(z.get("step") == "calendar_deletion_deferred" for z in lines())
        run_once(root, scenario)
        run_once(root, scenario)
        assert f"course-{C}" in json.loads((root / "state/state.json").read_text())["retired_stores"]
        round_()
        assert mock.names() == {}
    finally:
        log.close()


# A real SIGKILL in three phases (plan §10)

DRIVER = """
import io, os, sys, time
sys.path[:0] = [os.environ['TESTS_PATH'], os.environ['SYNC_TESTS_PATH']]
from pathlib import Path
import test_deletion_kills as k
from upb_sync_core.storage import storage as storage_module
root = Path(os.environ['ROOT'])
phase = os.environ['PHASE']
if phase == 'unlink':
    real = storage_module.os.unlink
    def held(path, *a, **kw):
        real(path, *a, **kw)
        (root / 'marker').touch(); time.sleep(60)
    storage_module.os.unlink = held
elif phase == 'save':
    real_save = k.status.save
    def held_save(storage, state):
        (root / 'marker').touch(); time.sleep(60)
    k.deletion.status.save = held_save
else:
    real_replace = storage_module.os.replace
    def held_replace(src, dst, *a, **kw):
        if str(dst).endswith('.json') and '/state/events/' in str(dst):
            (root / 'marker').touch(); time.sleep(60)
        return real_replace(src, dst, *a, **kw)
    storage_module.os.replace = held_replace
scenario = k.SCENARIOS[os.environ['SCENARIO']]
k.run_once(root, scenario)
"""


@pytest.mark.parametrize("phase, name", [("unlink", "K6"), ("save", "K6"), ("store", "K5")])
def test_real_sigkill_then_two_runs_equal_the_reference(tmp_path, phase, name):
    from helpers.paths import TESTS

    scenario = SCENARIOS[name]
    template = tmp_path / "template"
    scenario.build(Builder(template))
    reference = tmp_path / "reference"
    shutil.copytree(template, reference)
    for _ in range(3):
        run_once(reference, scenario)
    root = tmp_path / "killed"
    shutil.copytree(template, root)
    env = {**os.environ, "ROOT": str(root), "PHASE": phase, "SCENARIO": name, "TESTS_PATH": str(TESTS),
           "SYNC_TESTS_PATH": str(Path(__file__).parent), "PYTHONPATH": os.pathsep.join(
               [str(TESTS), str(Path(__file__).parent)])}
    process = subprocess.Popen([sys.executable, "-c", DRIVER], env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    end = time.monotonic() + 60
    while not (root / "marker").exists():
        assert process.poll() is None, process.communicate()[1][-2000:]
        assert time.monotonic() < end
        time.sleep(0.02)
    process.send_signal(signal.SIGKILL)
    process.wait(timeout=20)
    (root / "marker").unlink()
    _check_after_fault(root, template, scenario)
    run_once(root, scenario)
    run_once(root, scenario)
    assert picture(root) == picture(reference)


def _k5_scenario():
    def events(storage, readings):
        plan, areas = _k5_source(storage.root, storage=storage)
        readings.events.append(("panda", plan))
        return areas
    return Scenario(_k5_build, lambda root: Readings(), [], events=events)


SCENARIOS = {"K6": Scenario(_k6_build, _k6_readings, [Area("panda:course-list", AreaStatus.COMPLETE)],
                            foreign=[OTHER]),
             "K5": _k5_scenario()}


# K9 an older version over three runs: the deletion phase of the run that sees the new version, then rename and fold

def _media_picture(root):
    state = json.loads((root / "state/state.json").read_text())
    files = sorted((f["local_path"], f["sha256"]) for f in state["files"])
    return snapshot(root, "data"), state["manifest"]["activities"], files, state["deferred"]


@pytest.mark.parametrize("text", [True, False], ids=["folder", "fold"])
def test_k9_older_version_kill_in_the_deletion_phase(panda, net, monkeypatch, tmp_path, text):
    from helpers.media_course import MediaCourse, NOW as PANDA_NOW
    from test_deletion_run import _resource_course
    from upb_sync.sources.panda import PandaSource

    course = MediaCourse(panda, net)
    _resource_course(course)

    def full(root, injector=None):
        u = course.environment(root)
        u.storage.remove_temp_leftovers()
        source = PandaSource(now=PANDA_NOW)
        areas = source.sync(u)
        if injector is None:
            return deletion.run(u.storage, u.log, areas, Readings.of([source]), "full", now=NOW)
        with injected(monkeypatch, injector):
            return deletion.run(u.storage, u.log, areas, Readings.of([source]), "full", now=NOW)

    template = tmp_path / "template"
    for name in ("data", "state"):
        (template / name).mkdir(parents=True)
    full(template)
    _resource_course(course, text=text, version=2)
    reference = tmp_path / "reference"
    shutil.copytree(template, reference)
    for _ in range(3):
        full(reference)
    expected = _media_picture(reference)
    counter = Injector()
    probe = tmp_path / "probe"
    shutil.copytree(template, probe)
    full(probe, counter)
    assert "unlink" in counter.kinds
    failures = []
    for k in range(1, counter.count + 1):
        for injector in (Injector(at=k), Injector(at=k, error=errno.EACCES)):
            v = tmp_path / f"k{k}-{injector.error}"
            shutil.copytree(template, v)
            try:
                full(v, injector)
            except Killed:
                pass
            full(v)
            full(v)
            if _media_picture(v) != expected:
                failures.append((k, counter.kinds[k - 1], injector.error))
            shutil.rmtree(v)
    _record(f"K9-{'folder' if text else 'fold'}", counter.kinds, 2 * counter.count)
    assert not failures, failures
