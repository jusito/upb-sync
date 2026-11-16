"""Deletion phase at the end of a full run (spec §5.6; plan deletion §3–§8; D280–D292).

Only own content is deleted (D281): a file with a state entry at its path, a path of a manifest entry, a generated file
with a reserved adapter name in a folder the manifest holds, an event store and its copy in `data/`. Only regular files
go (`Storage.delete_file`, never through a symlink), folders only by `rmdir` when empty
(`Storage.remove_empty_folder`); `Storage.delete` (`rmtree`) is never called. Nothing is read, changed or deleted
outside these paths; foreign content keeps its folder (`deletion_skipped`).

Order (D290): deletions in `data/` and `state/events/` first, then one state save that forgets what went, then the raw
files of dropped parts. A kill in between leaves entries on missing files: the next full run derives the same
deletions again and a missing file counts as deleted.
"""

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import PurePosixPath
from types import SimpleNamespace

from upb_sync_core import health
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import Area, AreaStatus
from upb_sync_core.storage import manifest as manifest_schema
from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput
from upb_sync_core.events import panda as events_panda
from upb_sync_core.events import tombstones
from upb_sync_core.events.merge import candidates as event_candidates
from upb_sync_core.events.model import Subsource
from upb_sync_core.events.store import read as read_store
from upb_sync.sources import paul as paul_source
from upb_sync.sources import uni_web as uni_web_source

INSTRUCTIONS = "instructions.md"
FEEDBACK = "feedback.md"
MY_SUBMISSION = "my-submission"
ONLINE_TEXT = "online-text.md"
ANNOUNCEMENTS = "announcements"


@dataclass(frozen=True)
class CourseReading:
    """What the run read of one course (plan §3.3): the basis of its file, activity, section and announcement
    deletions. Paths are relative to the root (`data/…`)."""

    course: int
    complete: bool  # the area `panda:course:<id>` is complete
    sections: frozenset[int]
    activities: frozenset[int]
    seen: frozenset[str]  # targets that a link of this run confirmed, loaded, resumed or queued
    kept: frozenset[str]  # subtrees the run did not read on purpose: nothing below them is due
    announcements: frozenset[int] | None  # IDs of the completely read news forum, else None
    metrics: dict = field(default_factory=dict)  # sections, activities, files (plan §4.1)


@dataclass
class Readings:
    """What the sources of a run read, collected by the CLI after every source has written."""

    courses: dict[int, CourseReading] = field(default_factory=dict)
    events: list = field(default_factory=list)  # (source name, events plan) in the order the sources wrote
    listing: "CourseListing | None" = None  # the course list of a run without course selection

    @classmethod
    def of(cls, sources) -> "Readings":
        readings = cls()
        for source in sources:
            readings.courses.update(getattr(source, "readings", {}))
            if getattr(source, "events_plan", None) is not None:
                readings.events.append((source.name, source.events_plan))
            if getattr(source, "listing", None) is not None:
                readings.listing = source.listing
        return readings


def _below(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder + "/")


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class _Area:
    """One area of the phase: its candidates, its verdict and what each candidate deletes."""

    name: str
    ids: list
    source: str | None
    metrics: dict
    local: dict
    candidates: dict  # key → callable that deletes it and returns True when everything of it went
    mass_rule: str = "mass"
    verdict: health.Verdict | None = None
    rule_before: str | None = None  # the rule of the deferral this run confirms
    os_error: bool = False  # a deletion of the area raised an OSError: the area is incomplete
    lines: list = field(default_factory=list)  # (ids, comparison, count): one `deleted` line per course
    failed: set = field(default_factory=set)
    done: Counter = field(default_factory=Counter)


class _Phase:
    def __init__(self, storage, log, state, *, now: str):
        self.storage, self.log, self.state, self.now = storage, log, state, now
        self.root = storage.root
        self.failures: set[str] = set()  # paths whose deletion raised an OSError: they and their holders stay
        self.raw: set[str] = set()  # part keys whose raw files go after the state save
        self.skipped: Counter = Counter()  # (ids, comparison) → count
        self.forgotten: set[str] = set()  # areas of removed courses and stores: no baseline or deferral after them

    def forget(self, *names: str) -> None:
        """Health baselines and deferrals of areas whose course or store this run removed (code review round 1,
        DEL-R1: `run` applies it again after `_remember`, so a decided event area of the same run cannot bring them
        back)."""
        self.forgotten.update(names)
        prefixes = tuple(n + ":" for n in names)
        for key in [k for k in self.state.health if k.startswith(prefixes)]:
            del self.state.health[key]
        for name in names:
            self.state.deferred.pop(name, None)

    # File operations: only regular files and empty folders below data/

    def _error(self, rel, ids) -> None:
        self.failures.add(rel)
        self.log.event(level="error", step="delete", error=ErrorCode.OS_ERROR, ids=ids)

    def remove_file(self, rel: str, ids) -> str:
        """'gone' (deleted or missing), 'not_regular' (a symlink, folder or anything else stays) or 'failed'. A path
        that failed once in this run is not tried again."""
        if rel in self.failures:
            return "failed"
        try:
            if self.storage.delete_file(self.root / rel):
                return "gone"
        except PathInvalid:  # a symlink on the way: never followed
            pass
        except OSError:
            self._error(rel, ids)
            return "failed"
        self.skipped[(tuple(ids), "not_regular")] += 1
        return "not_regular"

    def remove_folder(self, rel: str, ids) -> bool:
        """True when the folder is gone; a folder with anything in it stays."""
        try:
            return self.storage.remove_empty_folder(self.root / rel)
        except PathInvalid:
            return False
        except OSError:
            self._error(rel, ids)
            return False

    def exists(self, rel: str) -> bool:
        try:
            self.storage._parts(self.root / rel, ("data",))
        except PathInvalid:
            return True  # a symlink on the way: something foreign is there
        return (self.root / rel).is_dir() or (self.root / rel).is_symlink() or (self.root / rel).exists()

    def failed_below(self, rel: str) -> bool:
        return any(_below(f, rel) for f in self.failures)

    # State index

    def targets(self) -> set[str]:
        """Every file, part and recipient target of the state (plan §3.3, §3.6)."""
        found = {f.local_path for f in self.state.files}
        found |= {p["target"] for p in self.state.parts.values() if p.get("target")}
        for job in self.state.encoding_jobs.values():
            found |= {c["target"] for c in job["copies"]}
        return found

    def manifest_paths(self) -> set[str]:
        return set(manifest_schema.paths(self.state.manifest))

    def own_left(self, rel: str, *, besides: str | None = None) -> bool:
        """Something own is still at or below `rel` (a target, another manifest path or a failed deletion)."""
        if self.failed_below(rel):
            return True
        if any(_below(t, rel) for t in self.targets()):
            return True
        return any(_below(p, rel) and p != besides for p in self.manifest_paths())

    def prune(self, rel: str, ids, stop: str) -> None:
        """`rmdir` the folders between a deleted file and `stop` (exclusive), as long as they are empty and no
        manifest path."""
        held = self.manifest_paths()
        folder = str(PurePosixPath(rel).parent)
        while _below(folder, stop) and folder != stop and folder not in held:
            if not self.remove_folder(folder, ids):
                return
            folder = str(PurePosixPath(folder).parent)

    # Targets (plan §3.3, §3.6)

    def drop_target(self, rel: str, ids, stop: str) -> bool:
        """The file at a target and its entries; a recipient of an encoding job leaves the job, the first remaining
        copy becomes the main target, a job without recipients goes with its input parts (raw files after the
        save). True when the target is forgotten."""
        if self.remove_file(rel, ids) == "failed":
            return False
        errors = len(self.failures)
        self.prune(rel, ids, stop)
        if len(self.failures) > errors:  # a folder on the way stays: the entry keeps the next run pruning
            return False
        state = self.state
        state.files = [f for f in state.files if f.local_path != rel]
        inputs = {k for job in state.encoding_jobs.values() for k in job["inputs"]}
        for key, part in list(state.parts.items()):
            if part.get("target") == rel and key not in inputs:  # an unfinished download
                del state.parts[key]
                self.raw.add(key)
        for key, job in list(state.encoding_jobs.items()):
            job["copies"] = [c for c in job["copies"] if c["target"] != rel]
            main = state.parts.get(job["inputs"][0], {}).get("target")
            if main != rel:
                continue
            if job["copies"]:  # promotion (DS-R7): keys, inputs and source content stay
                new = job["copies"].pop(0)
                for k in job["inputs"]:
                    if state.parts.get(k, {}).get("target") == rel:
                        state.parts[k]["target"] = new["target"]
                job["course"], job["cmid"] = new["course"], new["cmid"]
            else:
                del state.encoding_jobs[key]
                for k in job["inputs"]:
                    state.parts.pop(k, None)
                    self.raw.add(k)
        return True

    def drop_generated(self, rel: str, ids) -> bool:
        return self.remove_file(rel, ids) != "failed"

    # Saving

    def save(self) -> None:
        status.save(self.storage, self.state)
        for key in sorted(self.raw):
            if key not in self.state.parts and not any(key in j["inputs"] for j in self.state.encoding_jobs.values()):
                try:
                    self.storage.delete_part(self.root / "state" / "parts" / f"{key}.part")
                except (OSError, PathInvalid):
                    pass  # unreferenced: the cleanup at the next start removes it (plan known-bugs)


# Course content (plan §3.3)

def _course_areas(phase: _Phase, reading: CourseReading, course_path: str) -> list[_Area]:
    state = phase.state
    m = state.manifest
    course = reading.course
    ids = [course]
    activities = {int(k): e for k, e in m["activities"].items() if e["course"] == course}
    sections = {int(k): e for k, e in m["sections"].items() if e["course"] == course}
    announcements = {int(k): e for k, e in m["announcements"].items() if e["course"] == course}
    reviews = [e for e in m["reviews"].values() if e["course"] == course]
    protected = set(reading.kept)
    if reading.announcements is None:
        protected.add(f"{course_path}/{ANNOUNCEMENTS}")
    vanished = {cmid: e for cmid, e in activities.items() if cmid not in reading.activities}
    d40 = {}
    for cmid, entry in vanished.items():
        keep = {p for r in reviews if r["cmid"] == cmid for p in (r["path"], r["path"].removesuffix(".md"))}
        if not entry.get("file") and (phase.root / entry["path"] / FEEDBACK).is_file():
            keep.add(f"{entry['path']}/{FEEDBACK}")
        if keep:
            d40[cmid] = keep
            protected |= keep
    gone_news = {} if reading.announcements is None else {
        i: e for i, e in announcements.items() if i not in reading.announcements}
    protected |= {e["path"].removesuffix(".md") for e in gone_news.values()}  # attachments go with their post
    targets = sorted(t for t in phase.targets() if _below(t, course_path))
    files = [t for t in targets if t not in reading.seen and not any(_below(t, p) for p in protected)]

    def file(rel):
        return lambda: phase.drop_target(rel, ids, course_path)

    def activity(cmid, entry):
        def run():  # after the files: its targets are file candidates of the same area
            path, keep = entry["path"], d40.get(cmid, set())
            if entry.get("file"):
                if not phase.failed_below(path) and path not in phase.targets():
                    phase.drop_generated(path, ids)
            else:
                phase.drop_generated(f"{path}/{INSTRUCTIONS}", ids)
                phase.drop_generated(f"{path}/{MY_SUBMISSION}/{ONLINE_TEXT}", ids)
                phase.remove_folder(f"{path}/{MY_SUBMISSION}", ids)
            if keep:  # D283: the entry and the D40 content stay until the course is deleted
                return not phase.failed_below(path)
            if not entry.get("file"):
                phase.remove_folder(path, ids)
            if phase.own_left(path, besides=path):
                return False
            if phase.exists(path):
                phase.skipped[(tuple(ids), "foreign_content")] += 1
            del m["activities"][str(cmid)]
            return True
        return run

    def section(sid, entry):
        def run():
            path = entry["path"]
            phase.remove_folder(path, ids)
            if phase.own_left(path, besides=path):
                return False
            if phase.exists(path):
                phase.skipped[(tuple(ids), "foreign_content")] += 1
            del m["sections"][str(sid)]
            return True
        return run

    def announcement(i, entry):
        def run():
            md, stem = entry["path"], entry["path"].removesuffix(".md")
            for t in sorted(t for t in phase.targets() if _below(t, stem)):
                phase.drop_target(t, ids, stem)
            phase.drop_generated(md, ids)
            phase.remove_folder(stem, ids)
            if phase.own_left(stem) or phase.failed_below(md):
                return False
            if phase.exists(stem):
                phase.skipped[(tuple(ids), "foreign_content")] += 1
            del m["announcements"][str(i)]
            phase.remove_folder(f"{course_path}/{ANNOUNCEMENTS}", ids)
            return True
        return run

    candidates = {f"file:{t}": file(t) for t in files}
    candidates.update({f"activity:{cmid}": activity(cmid, e) for cmid, e in vanished.items()})
    # deepest sections last in the order of execution: a subsection before its parent
    for sid, e in sorted(sections.items(), key=lambda item: -item[1]["path"].count("/")):
        if sid not in reading.sections:
            candidates[f"section:{sid}"] = section(sid, e)
    course_area = _Area(f"panda:course:{course}", ids, "panda", dict(reading.metrics),
                        {"file": len(targets), "activity": len(activities), "section": len(sections)}, candidates)
    result = [course_area]
    if reading.announcements is not None:
        result.append(_Area(f"panda:announcements:{course}", ids, "panda",
                            {"announcements": len(reading.announcements)}, {"announcement": len(announcements)},
                            {f"announcement:{i}": announcement(i, e) for i, e in gone_news.items()}))
    return result


# Events (plan §3.5): one area `events:<store>` per store, released per store and candidate

_RESOLVE = {"panda": lambda plan, delete: events_panda.resolve_panda(plan, delete)[0],
            "paul": uni_web_source.resolve_sources, "uni-web": uni_web_source.resolve_sources}
_WRITE = {"panda": events_panda.write_panda, "paul": paul_source.write_paul, "uni-web": uni_web_source.write_uni_web}
_PANDA_AREAS = {"panda:events-ics": Subsource.PANDA_ICS, "panda:events-month-view": Subsource.PANDA_MONTH_VIEW}


def _released(name, plan, areas) -> frozenset:
    """Subsources of a source whose areas are complete in this run (after H4); nothing after a failed write."""
    mine = [a for a in areas if a.name == name or a.name.startswith(name + ":") or a.name.startswith("rules")]
    if any(a.error is ErrorCode.REQUEST_FAILURE_RATE or a.name in (f"{name}:write", "panda:events-write")
           for a in mine if a.status is AreaStatus.INCOMPLETE):
        return frozenset()
    sources = _PANDA_AREAS if name == "panda" else plan.area_sources
    incomplete = {sources[a.name] for a in mine if a.name in sources and a.status is not AreaStatus.COMPLETE}
    return frozenset(plan.complete - incomplete)


def _current(storage, plan):
    """The plan with every store as it is on disk now: the sources of this run wrote before."""
    files = {key: replace(d, inventory=read_store(storage, key, d.path)) for key, d in plan.files.items()}
    return replace(plan, files=files)


def _event_ids(key: str) -> str:
    return key.split(":", 2)[2]


def _store_ids(store: str):
    return [int(store.removeprefix("course-"))] if store.startswith("course-") else []


def _event_areas(phase: _Phase, readings: Readings, areas) -> tuple[list[_Area], list]:
    """The areas of every store of this run's plans with candidates, metrics and local inventory."""
    stores, jobs = {}, []
    for name, plan in readings.events:
        released = _released(name, plan, areas)
        jobs.append((name, plan, released))
        if not released:
            continue
        current = _current(phase.storage, plan)
        resolution = _RESOLVE[name](current, released)
        found = event_candidates(current, resolution)
        for store, r in resolution.items():
            entry = stores.setdefault(store, {"candidates": set(), "metrics": {}, "source": name})
            entry["candidates"] |= {f"event:{store}:{i}" for i in found[store]}
            entry["local"] = len(current.files[store].inventory.events)
            for sub in sorted(released & set(current.files[store].coverage)):
                entry["metrics"][f"{sub.value}:events"] = sum(sub in t.subsources for t in r.final)
    result = []
    for store, entry in sorted(stores.items()):
        if not entry["metrics"]:
            continue
        noop = lambda: True  # noqa: E731 - events go in one write per source (`_write_events`)
        result.append(_Area(f"events:{store}", _store_ids(store), "panda" if store.startswith("course-") else None,
                            entry["metrics"], {"event": entry["local"]},
                            {k: noop for k in sorted(entry["candidates"])}))
    return result, jobs


def _write_events(phase: _Phase, event_areas: list[_Area], jobs) -> list[Area]:
    """The second write of every source with the released IDs per store; what really left the store counts as
    deleted, everything else of `execute` as failed (it stays deferred when it was confirmed)."""
    executable = {a.name.removeprefix("events:"): frozenset(_event_ids(k) for k in a.verdict.execute)
                  for a in event_areas}
    before = {}
    environment = SimpleNamespace(storage=phase.storage, register=phase.storage._register, log=phase.log)
    problems = []
    for name, plan, released in jobs:
        if not released:
            continue
        current = _current(phase.storage, plan)
        for key, d in current.files.items():
            before.setdefault(key, {t.id for t in d.inventory.events})
        own = {k: executable.get(k, frozenset()) for k, d in current.files.items() if d.inventory.status != "locked"}
        written = _WRITE[name](environment, current, phase.state, complete=released, delete=released, executable=own)
        problems += [a for a in written if a.status is AreaStatus.INCOMPLETE and a.name.endswith("write")]
    for area in event_areas:
        store = area.name.removeprefix("events:")
        path = next(d.path for _, plan, _ in jobs for k, d in plan.files.items() if k == store)
        after = {t.id for t in read_store(phase.storage, store, path).events}
        for key in area.verdict.execute:
            if _event_ids(key) in before.get(store, set()) - after:
                area.done["events"] += 1
            else:
                area.failed.add(key)
    return problems


# Courses and semester parts (plan §5; D287, D288)

_GENERATED = ("instructions.md", "events.json", "events.md", "grades.md", "feedback.md")
_SEMESTER = re.compile(r"WS[0-9]{4}-[0-9]{2}|SS[0-9]{4}")


def _semester_index(semester: str) -> int | None:
    """… SS2026 < WS2026-27 < SS2027 …; None for anything else (`unassigned`)."""
    if not isinstance(semester, str) or _SEMESTER.fullmatch(semester) is None:
        return None
    return 2 * int(semester[2:6]) + semester.startswith("WS")


@dataclass(frozen=True)
class CourseListing:
    """The complete course list of a run without course selection (plan §5.1): `listed` every course in it, `kept`
    those spec §5.4 keeps from this run's list alone (in progress, in the window or later, extra course,
    unassigned), `oldest` the oldest semester of the window, `delivered` event stores a source wrote events into in
    this run (D302)."""

    listed: frozenset[int]
    kept: frozenset[int]
    oldest: str
    delivered: frozenset[str] = frozenset()

    def before_window(self, semester: str) -> bool:
        index = _semester_index(semester)
        return index is not None and index < _semester_index(self.oldest)


def _store_path(phase, key):
    return phase.root / "state" / "events" / f"{key}.json"


def _drop_store(phase: _Phase, key: str, ids) -> bool:
    """The authoritative store of a course or semester; on success the key goes to `retired_stores` (D289)."""
    try:
        phase.storage.delete_state(_store_path(phase, key))
    except (OSError, PathInvalid):
        phase._error(f"state/events/{key}.json", ids)
        return False
    status.retire_store(phase.state, key, phase.now)
    try:  # its tombstones go with it (D326); left ones delete nothing (D1 needs the store) and a rebuild drops them
        tombstones.forget(phase.storage, key)
    except (OSError, PathInvalid, SecretInOutput):
        pass
    return True


def _forget_course_areas(phase: _Phase, course: int) -> None:
    phase.forget(f"panda:course:{course}", f"panda:announcements:{course}", f"events:course-{course}")


def _delete_course(phase: _Phase, course: int, area: _Area) -> bool:
    """D287 (2) with the resumption contract (DS-R2): every single deletion stands alone; what went is forgotten,
    what failed keeps its entries and holders, the course stays in the manifest until nothing own of it is left."""
    state, m, ids = phase.state, phase.state.manifest, [course]
    folder = m["courses"][str(course)]["path"]
    mine = {kind: {k: e for k, e in m[kind].items() if e["course"] == course}
            for kind in ("sections", "activities", "announcements", "reviews")}
    files = 0
    for t in sorted(t for t in phase.targets() if _below(t, folder)):
        if phase.drop_target(t, ids, folder):
            files += 1
    folders = {folder} | {e["path"] for e in mine["sections"].values()}
    folders |= {e["path"] for e in mine["activities"].values() if not e.get("file")}
    for path in sorted(folders):
        for name in _GENERATED:
            phase.drop_generated(f"{path}/{name}", ids)
        phase.drop_generated(f"{path}/{MY_SUBMISSION}/{ONLINE_TEXT}", ids)
    for kind in ("reviews", "announcements"):
        for e in mine[kind].values():
            phase.drop_generated(e["path"], ids)
    for e in mine["activities"].values():
        if e.get("file") and e["path"] not in phase.targets():
            phase.drop_generated(e["path"], ids)
    store = _drop_store(phase, f"course-{course}", ids)
    stems = {e["path"].removesuffix(".md") for kind in ("reviews", "announcements") for e in mine[kind].values()}
    extra = {f"{p}/{MY_SUBMISSION}" for p in folders} | {f"{folder}/{ANNOUNCEMENTS}"}
    for path in sorted(folders | stems | extra, key=lambda p: (-p.count("/"), p)):
        if phase.exists(path):
            phase.remove_folder(path, ids)
    for kind in ("reviews", "announcements", "activities", "sections"):
        for key, e in sorted(mine[kind].items(), key=lambda item: -item[1]["path"].count("/")):
            path = e["path"]
            stem = path.removesuffix(".md") if kind in ("reviews", "announcements") else path
            if not phase.failed_below(path) and not phase.own_left(stem, besides=path):
                del m[kind][key]
    left = any(e["course"] == course for kind in mine for e in m[kind].values())
    if not store or left or phase.own_left(folder, besides=folder):
        return False
    if phase.exists(folder):
        phase.skipped[(tuple(ids), "foreign_content")] += 1
    else:
        phase.prune(folder, ids, "data")  # the semester folder, when nothing else is in it
    del m["courses"][str(course)]
    m["grade_items"].pop(str(course), None)
    state.courses.pop(str(course), None)
    _forget_course_areas(phase, course)
    area.lines.append((ids, "course", files))
    return True


def _delete_semester(phase: _Phase, semester: str, area: _Area) -> bool:
    """D288: the general part and both stores of a semester before the window, once no course folder of it is left."""
    base = f"data/{semester}"
    if any(_below(e["path"], base) for e in phase.state.manifest["courses"].values()):
        return False
    errors = len(phase.failures)
    ok = all(phase.drop_generated(f"{base}/general/{name}", []) for name in ("events.json", "events.md",
                                                                           "timetable.json", "modules.md"))
    ok = all([_drop_store(phase, f"{kind}-{semester}", []) for kind in ("general", "timetable")]) and ok
    for path in (f"{base}/general", base):
        if phase.exists(path):
            phase.remove_folder(path, [])
    if phase.exists(f"{base}/general"):
        phase.skipped[((), "foreign_content")] += 1
    ok = ok and len(phase.failures) == errors  # a folder that failed keeps the baselines, which name it again
    if ok:
        phase.forget(*(f"events:{kind}-{semester}" for kind in ("general", "timetable")))
        area.lines.append(([], "semester", 1))
    return ok


def _semesters(phase: _Phase) -> set[str]:
    """Semesters with a general part in `data/`, a store in `state/events/` or a baseline of such a store: after a
    kill between deleting a semester part and the state save only the baseline still names it, so the next run
    retires its stores (D290)."""
    found = {p.parent.name for p in (phase.root / "data").glob("*/general") if p.is_dir() and not p.is_symlink()}
    found |= {p.stem.split("-", 1)[1] for p in (phase.root / "state" / "events").glob("*.json")
              if p.stem.startswith(("general-", "timetable-"))}
    found |= {k.split(":")[1].split("-", 1)[1] for k in phase.state.health
              if k.startswith(("events:general-", "events:timetable-"))}
    return {s for s in found if _SEMESTER.fullmatch(s)}


def _course_list_area(phase: _Phase, listing: CourseListing, delivered: set[str]) -> _Area:
    """Area `panda:course-list` (plan §5.1, §5.2): due courses of spec §5.4 row 6 and semester parts before the
    window; the window protection counts both against all units."""
    state, m = phase.state, phase.state.manifest
    area = _Area("panda:course-list", [], "panda", {"courses": len(listing.listed)}, {}, {}, mass_rule="window")
    units, due = 0, []
    for key, entry in sorted(m["courses"].items(), key=lambda item: int(item[0])):
        course = int(key)
        if _below(entry["path"], "data/unassigned") or state.courses.get(key, {}).get("role") != "student":
            continue  # rows 5 and 1a: a stored role teaching, unclear or none protects (D301)
        units += 1
        if course not in listing.kept:
            due.append(course)
    remaining = {e["path"] for k, e in m["courses"].items() if int(k) not in due}
    semesters = sorted(_semesters(phase))
    units += len(semesters)
    for course in due:
        area.candidates[f"course:{course}"] = lambda course=course: _delete_course(phase, course, area)
    for semester in semesters:
        if (listing.before_window(semester) and not any(_below(p, f"data/{semester}") for p in remaining)
                and not {f"general-{semester}", f"timetable-{semester}"} & (delivered | listing.delivered)):
            area.candidates[f"semester:{semester}"] = lambda semester=semester: _delete_semester(phase, semester, area)
    area.local = {"unit": units}
    return area


# Decision, execution and logs

_ORDER = {"announcement": 0, "file": 1, "activity": 2, "section": 3, "event": 4, "course": 5, "semester": 6}


def _decide(phase: _Phase, area: _Area, scope: str) -> None:
    prefix = area.name + ":"
    baseline = {k[len(prefix):]: v for k, v in phase.state.health.items() if k.startswith(prefix)}
    before = phase.state.deferred.get(area.name, {}).get("candidates", [])
    area.verdict = health.decide(area.name, baseline or None, area.metrics, area.local, set(area.candidates),
                                 set(before), scope, mass_rule=area.mass_rule)


def _execute(phase: _Phase, area: _Area) -> None:
    position = {key: n for n, key in enumerate(area.candidates)}
    errors = len(phase.failures)
    for key in sorted(area.verdict.execute, key=lambda k: (_ORDER[health.kind(k)], position[k])):
        if area.candidates[key]():
            area.done[health.kind(key)] += 1
        else:
            area.failed.add(key)
    area.os_error = len(phase.failures) > errors


def _remember(phase: _Phase, area: _Area) -> bool:
    """Deferred candidates and baseline of a decided area; True when it stays deferred."""
    v, state = area.verdict, phase.state
    before = state.deferred.get(area.name)
    remaining = set(v.defer) | (set(v.confirmed) & area.failed)
    if remaining:
        rule = v.rule if v.defer else before["rule"]
        since = before["since"] if before else phase.now
        state.deferred[area.name] = {"since": since, "rule": rule, "candidates": sorted(remaining)}
    else:
        state.deferred.pop(area.name, None)
    if v.set_baseline and not remaining and not area.failed:
        prefix = area.name + ":"
        for key in [k for k in state.health if k.startswith(prefix)]:
            del state.health[key]
        state.health.update({prefix + metric: value for metric, value in area.metrics.items()})
    return bool(v.defer)


def _log(phase: _Phase, area: _Area) -> None:
    v, log = area.verdict, phase.log
    for ids, comparison, count in area.lines:
        log.event(step="deleted", source=area.source, ids=ids, comparison=comparison, count=count)
    for kind, count in sorted(area.done.items()):
        if kind not in ("course", "semester"):  # one line per course and semester part instead
            log.event(step="deleted", source=area.source, ids=area.ids, comparison=kind, count=count)
    if v.confirmed - area.failed:
        log.event(step="deletion_confirmed", source=area.source, ids=area.ids, comparison=area.rule_before,
                  count=len(v.confirmed - area.failed))
    if v.defer:
        log.event(level="warning", step="deletion_deferred", error=ErrorCode.DELETION_DEFERRED, source=area.source,
                  ids=area.ids, comparison=v.rule, metric=_metric(v.metric), value=v.value, count=len(v.defer))


def _metric(name: str | None) -> str | None:
    """A log identifier: `panda-ics:events` → `panda_ics_events`."""
    return None if name is None else "".join(c if c.isalnum() else "_" for c in name)


def run(storage, log, areas: list[Area], readings: Readings, scope: str, *, now: str | None = None) -> list[Area]:
    """The deletion phase (plan §3.1): returns the areas with deferred and failed ones changed. A partial run
    changes nothing."""
    if scope != health.FULL:
        return areas
    status_of = {a.name: a.status for a in areas}
    try:
        state = status.load(storage)
    except (OSError, ValueError):
        log.event(level="error", step="delete", error=ErrorCode.STORAGE_WRITE_ERROR)
        return [*areas, Area("deletion", AreaStatus.INCOMPLETE, ErrorCode.STORAGE_WRITE_ERROR)]
    phase = _Phase(storage, log, state, now=now or _now())
    decided: list[_Area] = []
    for course, reading in sorted(readings.courses.items()):
        entry = state.manifest["courses"].get(str(course))
        if entry is None:
            continue
        for area in _course_areas(phase, reading, entry["path"]):
            if status_of.get(area.name) is AreaStatus.COMPLETE:
                decided.append(area)
    event_areas, jobs = _event_areas(phase, readings, areas)
    for area in [*decided, *event_areas]:
        _decide(phase, area, scope)
        area.rule_before = state.deferred.get(area.name, {}).get("rule")
    for area in decided:
        _execute(phase, area)
    problems = _write_events(phase, event_areas, jobs)
    decided += event_areas
    if readings.listing is not None and status_of.get("panda:course-list") is AreaStatus.COMPLETE:
        delivered = {k for _, plan in readings.events for k, d in plan.files.items() if d.new}
        course_list = _course_list_area(phase, readings.listing, delivered)
        _decide(phase, course_list, scope)
        course_list.rule_before = state.deferred.get(course_list.name, {}).get("rule")
        _execute(phase, course_list)
        decided.append(course_list)
    if status_of.get("uni-web:table") is AreaStatus.COMPLETE:  # the baseline of the minimum rule (D286 (2))
        rows = next((plan.metrics.get("uniweb_rows") for name, plan in readings.events if name == "uni-web"), None)
        if rows is not None:
            state.health["uni-web:table:rows"] = rows
    deferred, failed = set(), set()
    for area in decided:
        if area.name not in phase.forgotten and _remember(phase, area):
            deferred.add(area.name)
        if area.os_error:
            failed.add(area.name)
    phase.forget(*phase.forgotten)
    try:
        phase.save()
    except (OSError, ValueError, PathInvalid, SecretInOutput):
        log.event(level="error", step="delete", error=ErrorCode.STORAGE_WRITE_ERROR)
        return [*areas, Area("deletion", AreaStatus.INCOMPLETE, ErrorCode.STORAGE_WRITE_ERROR)]
    for area in decided:
        _log(phase, area)
    for (ids, comparison), count in sorted(phase.skipped.items()):
        log.event(step="deletion_skipped", ids=list(ids), comparison=comparison, count=count)
    result = []
    for a in areas:
        if a.name in failed:
            a = Area(a.name, AreaStatus.INCOMPLETE, ErrorCode.OS_ERROR)
        elif a.name in deferred and a.status is AreaStatus.COMPLETE:
            a = Area(a.name, AreaStatus.DEFERRED, ErrorCode.DELETION_DEFERRED)
        result.append(a)
    known = {a.name for a in areas}
    result += problems
    result += [Area(n, AreaStatus.INCOMPLETE, ErrorCode.OS_ERROR) for n in sorted(failed - known)]
    result += [Area(n, AreaStatus.DEFERRED, ErrorCode.DELETION_DEFERRED) for n in sorted(deferred - known - failed)]
    return result
