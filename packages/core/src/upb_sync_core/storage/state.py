"""State schema (notes §4) and atomic writing via the storage.

Only these fields: per file the source path without query, ETag, size, Last-Modified,
SHA-256 and local path; source IDs with semester assignment (`courses`);
fetch times and intervals per subsource (`fetches`); health metrics and
deferred deletions; time and exit code of the last runs.
A itself writes only `runs`. In addition the encoding queue `encoding_jobs`, the reported marker
`encoding_reports` and the service state `state/encoding-service.json` (plan Medien-zweistufig §4).
Version 2: English keys (plan readability §3.3, §3.4); version 1 is read only by the migration.
"""

import json
import math
import re
import secrets
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path

from upb_sync_core.storage import manifest as manifest_schema
from upb_sync_core.storage.storage import STATE, Storage
from upb_sync_core.output.errors import ErrorCode

VERSION = 2
SERVICE_VERSION = 2
FILE = "state.json"
MAX_RUNS = 100
_SHA256 = re.compile(r"[0-9a-f]{64}")
_PART_FIELDS = frozenset({"source_identity", "source_path", "target", "etag", "total", "length",
                         "complete", "version", "sha256", "format_id"})
_TRACK_FIELDS = frozenset({"format_id", "size", "last_modified", "etag", "source_identity", "content_key"})
_VERSION_FIELDS = frozenset({"size", "last_modified", "etag"})
_KEY = re.compile(r"[0-9a-f]{16}")
_EPOCH = re.compile(r"[0-9a-f]{32}")
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{6})?Z")
SOURCE_CONTENT_PATH = re.compile(r"vimp/(?:m[1-9][0-9]*|k[0-9a-f]{16})|youtube/[A-Za-z0-9_-]{11}")
_JOB_FIELDS = frozenset({"inputs", "source_content_sha256", "source_path", "version", "source_identity", "tracks",
                             "audio", "duration", "course", "cmid", "copies", "since"})
_COPY_FIELDS = frozenset({"target", "course", "cmid"})
_ERROR_CODES = frozenset(f.value for f in ErrorCode)
SERVICE_FILE = "encoding-service.json"
# Written by the sync while it renames the folders of a course (plan readability §5.4, review N5): after a hard kill
# it lets the next sync recover, and the encoding service waits while it exists (N6).
PLACEMENT_FILE = "placement.json"


def _check_identity(val):
    if val is not None and (not isinstance(val, str) or not _SHA256.fullmatch(val)):
        raise ValueError("source_identity")


def timestamp(time: datetime) -> str:
    return time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def from_timestamp(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _check(condition, was):
    if not condition:
        raise ValueError(was)


def _is_time(w) -> bool:
    if not isinstance(w, str) or _TIME.fullmatch(w) is None:
        return False
    try:
        datetime.fromisoformat(w)
    except ValueError:
        return False
    return True


def _is_id(w) -> bool:
    return type(w) is int and w > 0


def _is_key(w) -> bool:
    return isinstance(w, str) and _KEY.fullmatch(w) is not None


def _is_sha(w) -> bool:
    return isinstance(w, str) and _SHA256.fullmatch(w) is not None


def _is_text(w) -> bool:
    return w is None or isinstance(w, str)


def is_data_path(w) -> bool:
    """Relative path below `data/` without empty, `.` or `..` components."""
    if not isinstance(w, str) or "\x00" in w:
        return False
    parts = w.split("/")
    return len(parts) >= 2 and parts[0] == "data" and all(t not in ("", ".", "..") for t in parts)


def _check_job(entry_key, a):
    _check(_is_key(entry_key) and isinstance(a, dict) and set(a) == _JOB_FIELDS, "job schema")
    e = a["inputs"]
    _check(isinstance(e, list) and 1 <= len(e) <= 2 and len(set(e)) == len(e)
            and all(_is_key(k) for k in e) and e[0] == entry_key, "job inputs")
    _check(_is_sha(a["source_content_sha256"]), "job source content")
    _check(isinstance(a["source_path"], str) and not any(z in a["source_path"] for z in "?#"), "source path without query")
    v = a["version"]
    _check(isinstance(v, dict) and set(v) == _VERSION_FIELDS and _is_text(v["etag"])
            and _is_text(v["last_modified"]) and (v["size"] is None or (type(v["size"]) is int and v["size"] >= 0)),
            "job version")
    _check_identity(a["source_identity"])
    _check(isinstance(a["tracks"], list), "track schema")
    for track in a["tracks"]:
        _check(isinstance(track, dict) and not set(track) - _TRACK_FIELDS, "track schema")
        _check_identity(track.get("source_identity"))
        _check_identity(track.get("content_key"))
    _check(a["audio"] in (None, "copy", "aac"), "job audio")
    d = a["duration"]
    _check(d is None or (type(d) in (int, float) and math.isfinite(d) and d >= 0), "job duration")
    _check(_is_id(a["course"]) and (a["cmid"] is None or _is_id(a["cmid"])), "job IDs")
    _check(isinstance(a["copies"], list), "job copies")
    for k in a["copies"]:
        _check(isinstance(k, dict) and set(k) == _COPY_FIELDS and is_data_path(k["target"]) and _is_id(k["course"])
                and (k["cmid"] is None or _is_id(k["cmid"])), "job copies")
    _check(_is_time(a["since"]), "job time")


def _check_encoding(encoding_jobs):
    _check(isinstance(encoding_jobs, dict), "job schema")
    for entry_key, a in encoding_jobs.items():
        _check_job(entry_key, a)


def _check_reports(reports):
    _check(isinstance(reports, dict), "marker schema")
    for course, marker in reports.items():
        _check(isinstance(course, str) and re.fullmatch(r"[1-9][0-9]*", course) is not None and isinstance(marker, dict)
                and set(marker) == {"epoch", "number"} and isinstance(marker["epoch"], str)
                and _EPOCH.fullmatch(marker["epoch"]) is not None
                and type(marker["number"]) is int and marker["number"] >= 0, "marker schema")


def _check_parts(parts):
    for part in parts.values():
        if not isinstance(part, dict) or set(part) - _PART_FIELDS:
            raise ValueError("part schema")
        _check_identity(part.get("source_identity"))
        if "source_path" in part and any(z in part["source_path"] for z in "?#"):
            raise ValueError("source path without query")
        if "version" in part and (not isinstance(part["version"], dict) or set(part["version"]) - _VERSION_FIELDS):
            raise ValueError("part version")


@dataclass
class FileEntry:
    source_path: str
    etag: str | None
    size: int | None
    last_modified: str | None
    sha256: str
    local_path: str

    encoded: bool = False
    tracks: list[dict] = field(default_factory=list)
    source_identity: str | None = None
    source_content_sha256: str | None = None

    def __post_init__(self) -> None:
        if "?" in self.source_path or "#" in self.source_path:
            raise ValueError("source path without query")
        _check_identity(self.source_identity)
        if self.source_content_sha256 is not None and (
            not isinstance(self.source_content_sha256, str)
            or not _SHA256.fullmatch(self.source_content_sha256)
            or self.encoded is not True
            or SOURCE_CONTENT_PATH.fullmatch(self.source_path) is None
        ):
            raise ValueError("source_content_sha256")
        for track in self.tracks:
            if not isinstance(track, dict) or set(track) - _TRACK_FIELDS:
                raise ValueError("track schema")
            _check_identity(track.get("source_identity"))
            _check_identity(track.get("content_key"))
        if not _SHA256.fullmatch(self.sha256):
            raise ValueError("sha256")


SCOPES = ("full", "partial")


@dataclass
class Run:
    """One regular run; `scope` (plan calendar-sync §7, D117) is `full` without source and course selection,
    otherwise `partial`. Entries written before the field have none and count as `partial` (`run_scope`)."""

    time: str
    exit_code: int
    scope: str | None = None

    def __post_init__(self):
        if self.scope is not None and self.scope not in SCOPES:
            raise ValueError("run scope")


def _run(unparsed: dict) -> Run:
    if "scope" in unparsed and unparsed["scope"] not in SCOPES:
        raise ValueError("run scope")
    return Run(**unparsed)


def run_scope(run: Run) -> str:
    return run.scope or "partial"


@dataclass
class State:
    files: list[FileEntry] = field(default_factory=list)
    parts: dict[str, dict] = field(default_factory=dict)
    courses: dict[str, dict] = field(default_factory=dict)
    fetches: dict[str, dict] = field(default_factory=dict)
    health: dict[str, float] = field(default_factory=dict)
    deferred: dict[str, dict] = field(default_factory=dict)
    runs: list[Run] = field(default_factory=list)
    encoding_jobs: dict[str, dict] = field(default_factory=dict)
    encoding_reports: dict[str, dict] = field(default_factory=dict)
    manifest: dict = field(default_factory=manifest_schema.empty)
    retired_stores: dict[str, str] = field(default_factory=dict)


_FIELDS = {f.name for f in fields(State)}

# Plan deletion §4.1, §4.5, §6 (D284, D289): health baselines `<area>:<metric>`, deferred deletion candidates per area
# and the event stores the sync removed on purpose (for the calendar service).
EVENTS_KEY = re.compile(r"course-[1-9][0-9]{0,17}|(?:general|timetable)-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})")
_SUBSOURCES = r"panda-ics|panda-month-view|panda-html|panda-assignment-page|paul-ics|paul-exams|uni-web|rules"
AREA = re.compile(r"panda:course-list|panda:(?:course|announcements):[1-9][0-9]{0,17}|uni-web:table|events:(?:"
                  + EVENTS_KEY.pattern + ")")
_HEALTH_KEY = re.compile(r"(?:panda:course-list:courses|panda:course:[1-9][0-9]{0,17}:(?:sections|activities|files)"
                         r"|panda:announcements:[1-9][0-9]{0,17}:announcements|uni-web:table:rows"
                         r"|events:(?:" + EVENTS_KEY.pattern + r"):(?:" + _SUBSOURCES + r"):events)")
DEFERRAL_RULES = ("h2", "h3", "mass", "window")
CANDIDATE_KINDS = ("file", "activity", "section", "announcement", "event", "course", "semester")
_RETIRED_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
MAX_RETIRED = 500


def is_health_key(key) -> bool:
    return isinstance(key, str) and _HEALTH_KEY.fullmatch(key) is not None


def _check_health(health) -> dict:
    """Numbers only; keys outside the pattern (version 1 leftovers) load and are dropped by `save`."""
    _check(isinstance(health, dict) and all(isinstance(k, str) and type(v) in (int, float) and math.isfinite(v)
                                            for k, v in health.items()), "health schema")
    return dict(health)


def _is_candidate(key) -> bool:
    kind, _, rest = key.partition(":") if isinstance(key, str) else ("", "", "")
    return kind in CANDIDATE_KINDS and rest != "" and "\x00" not in rest


def _check_deferred(deferred) -> dict:
    """An object per area; the never written list of older states counts as empty only when it is empty."""
    if isinstance(deferred, list):
        _check(not deferred, "deferred schema")
        return {}
    _check(isinstance(deferred, dict), "deferred schema")
    for area, entry in deferred.items():
        _check(isinstance(area, str) and area != "" and isinstance(entry, dict)
               and set(entry) == {"since", "rule", "candidates"} and _is_time(entry["since"])
               and entry["rule"] in DEFERRAL_RULES and isinstance(entry["candidates"], list) and entry["candidates"]
               and all(_is_candidate(k) for k in entry["candidates"])
               and len(set(entry["candidates"])) == len(entry["candidates"]), "deferred schema")
    return {area: {**entry, "candidates": sorted(entry["candidates"])} for area, entry in deferred.items()}


def _check_retired(retired, *, bounded=True) -> dict:
    _check(isinstance(retired, dict) and all(
        isinstance(k, str) and EVENTS_KEY.fullmatch(k) is not None and isinstance(v, str)
        and _RETIRED_TIME.fullmatch(v) is not None and _is_time(v) for k, v in retired.items()), "retired stores")
    _check(not bounded or len(retired) <= MAX_RETIRED, "retired stores")
    return dict(retired)


def _newest(retired: dict) -> dict:
    return dict(sorted(retired.items(), key=lambda item: (item[1], item[0]))[-MAX_RETIRED:])


def retire_store(state: "State", key: str, time: str) -> None:
    """The sync removed the event store `key` on purpose (D289); at most 500 entries, the oldest go."""
    state.retired_stores[key] = time
    state.retired_stores = _newest(state.retired_stores)


def load(storage: Storage) -> State:
    path = storage.root / STATE / FILE
    if not path.exists():
        return State()
    with open(path, encoding="utf-8") as file:
        unparsed = json.load(file)
    return parse(unparsed)


def parse(unparsed) -> State:
    """The strict reader of `load` on an already decoded state.json (also for the calendar snapshot)."""
    if not isinstance(unparsed, dict) or unparsed.get("version") != VERSION or set(unparsed) - _FIELDS - {"version"}:
        raise ValueError("state schema")
    _check_parts(unparsed.get("parts", {}))
    _check_encoding(unparsed.get("encoding_jobs", {}))
    _check_reports(unparsed.get("encoding_reports", {}))
    manifest = manifest_schema.complete(unparsed.get("manifest", manifest_schema.empty()))
    manifest_schema.check(manifest)
    return State(
        files=[FileEntry(**d) for d in unparsed.get("files", [])],
        parts=dict(unparsed.get("parts", {})),
        courses=dict(unparsed.get("courses", {})),
        fetches=dict(unparsed.get("fetches", {})),
        health=_check_health(unparsed.get("health", {})),
        deferred=_check_deferred(unparsed.get("deferred", {})),
        runs=[_run(l) for l in unparsed.get("runs", [])],
        encoding_jobs=dict(unparsed.get("encoding_jobs", {})),
        encoding_reports=dict(unparsed.get("encoding_reports", {})),
        manifest=manifest,
        retired_stores=_check_retired(unparsed.get("retired_stores", {})),
    )


def save(storage: Storage, state: State) -> None:
    for entry in state.files:
        entry.__post_init__()  # Entries/tracks are mutable during the run.
    _check_parts(state.parts)
    _check_encoding(state.encoding_jobs)
    _check_reports(state.encoding_reports)
    manifest_schema.check(state.manifest)
    health = {k: v for k, v in _check_health(state.health).items() if is_health_key(k)}
    deferred = _check_deferred(state.deferred)
    retired = _newest(_check_retired(state.retired_stores, bounded=False))
    payload = {"version": VERSION, **asdict(state), "health": health, "deferred": deferred}
    if retired:
        payload["retired_stores"] = retired
    else:
        del payload["retired_stores"]
    for entry in payload["files"]:
        if entry["source_content_sha256"] is None:
            del entry["source_content_sha256"]
    for run in payload["runs"]:
        if run["scope"] is None:
            del run["scope"]
    storage.write_json(storage.root / STATE / FILE, payload)


def record_run(storage: Storage, *, exit_code: int, scope: str, time: str | None = None) -> None:
    state = load(storage)
    time = time or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    state.runs = [*state.runs, Run(time=time, exit_code=exit_code, scope=scope)][-MAX_RUNS:]
    save(storage, state)


def remove_unreferenced_parts(storage: Storage) -> int:
    """Raw files that neither `parts` nor the input of an open job references (plan known-bugs); under the storage
    lock."""
    state = load(storage)
    return storage.remove_part_leftovers({*state.parts, *(e for a in state.encoding_jobs.values() for e in a["inputs"])})


# Service state state/encoding-service.json: written only by the encoding service, read by the sync (plan §4.3).

_SERVICE_FIELDS = frozenset({"version", "epoch", "next_number", "heartbeat", "attempt", "failures",
                            "discarded", "retries"})


def newer_service_state() -> dict:
    return {"version": SERVICE_VERSION, "epoch": secrets.token_hex(16), "next_number": 1, "heartbeat": None, "attempt": None,
            "failures": {}, "discarded": [], "retries": {}}


def _is_message(m, fields) -> bool:
    return (isinstance(m, dict) and set(m) == fields and _is_id(m["number"]) and _is_id(m["course"])
            and (m["cmid"] is None or _is_id(m["cmid"])) and m["error"] in _ERROR_CODES)


def check_service_state(d) -> None:
    _check(isinstance(d, dict) and set(d) == _SERVICE_FIELDS and d["version"] == SERVICE_VERSION and isinstance(d["epoch"], str)
            and _EPOCH.fullmatch(d["epoch"]) is not None and _is_id(d["next_number"])
            and (d["heartbeat"] is None or _is_time(d["heartbeat"])), "service state")
    v = d["attempt"]
    _check(v is None or (isinstance(v, dict) and set(v) == {"job", "source_content_sha256", "started", "interrupted"}
                          and _is_key(v["job"]) and _is_sha(v["source_content_sha256"])
                          and _is_time(v["started"]) and (v["interrupted"] is None or _is_time(v["interrupted"]))),
            "service state attempt")
    _check(isinstance(d["failures"], dict) and all(
        _is_key(k) and isinstance(f, dict) and set(f) == {"source_content_sha256", "since", "count"}
        and _is_sha(f["source_content_sha256"]) and _is_time(f["since"]) and _is_id(f["count"])
        for k, f in d["failures"].items()), "service state failures")
    _check(isinstance(d["discarded"], list) and all(
        _is_message(m, {"number", "job", "course", "cmid", "error", "time"}) and _is_key(m["job"])
        and _is_time(m["time"]) for m in d["discarded"]), "service state discarded")
    _check(isinstance(d["retries"], dict) and all(
        _is_key(k) and _is_message(m, {"number", "course", "cmid", "error", "count", "last"})
        and _is_id(m["count"]) and _is_time(m["last"]) for k, m in d["retries"].items()),
        "service state retries")


def load_service_state(storage: Storage) -> dict | None:
    """Missing or invalid → None; the sync treats it as missing, the service starts anew."""
    try:
        with open(storage.root / STATE / SERVICE_FILE, encoding="utf-8") as file:
            payload = json.load(file)
        check_service_state(payload)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return payload


def save_service_state(storage: Storage, payload: dict) -> None:
    check_service_state(payload)
    storage.write_json(storage.root / STATE / SERVICE_FILE, payload)


# Calendar service state state/calendar-sync.json: written only by the calendar service under its service lock
# (plan calendar-sync §8). Allowlist; an unknown field or an invalid value counts as missing (§6.4).

CALENDAR_FILE = "calendar-sync.json"
CALENDAR_VERSION = 2
# Version 2 (plan calendar-confirmation §7, D321): `tasks` for the task list, no `deferred`; version 1 is read.
_CALENDAR_FIELDS = frozenset({"version", "calendar_sha256", "items", "last_round", "tasks"})
_CALENDAR_FIELDS_1 = frozenset({"version", "calendar_sha256", "items", "deferred", "last_round"})
_ITEM_NAME = re.compile(r"[0-9a-f]{32}\.ics")
_RESOURCE_NAME = re.compile(r"[A-Za-z0-9._~%!$&'()*+,;=:@-]{1,255}")
_EVENTS_KEY = re.compile(r"course-[1-9][0-9]{0,17}|(?:general|timetable)-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})")
# Task keys: course stores, general stores for registration phases (plan calendar-tweaks §4, D348) and timetable stores
# for review tasks (plan env-options §A)
_TASK_KEY = re.compile(r"course-[1-9][0-9]{0,17}|(?:general|timetable)-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})")
_ETAG = re.compile(r'(?:W/)?"[\x21\x23-\x7e]*"')
_STAMP = re.compile(r"[0-9]{8}T[0-9]{6}Z")


def _is_etag(w) -> bool:
    return w is None or (isinstance(w, str) and len(w) <= 256 and _ETAG.fullmatch(w) is not None)


def new_calendar_state(calendar_sha256: str, tasks: dict | None = None) -> dict:
    return {"version": CALENDAR_VERSION, "calendar_sha256": calendar_sha256, "items": {}, "last_round": None,
            "tasks": tasks}


def _check_items(items, keys, *, tasks=False) -> None:
    """`tasks`: an item may also carry `completed`, the COMPLETED time of the user's checkmark we wrote (D592)."""
    fields = {"key", "sha256", "etag"}
    _check(isinstance(items, dict) and all(
        isinstance(n, str) and _ITEM_NAME.fullmatch(n) and isinstance(e, dict)
        and set(e) in (fields, fields | {"completed"} if tasks else fields)
        and isinstance(e["key"], str) and keys.fullmatch(e["key"]) and _is_sha(e["sha256"])
        and _is_etag(e["etag"]) and ("completed" not in e or (isinstance(e["completed"], str)
                                                              and _STAMP.fullmatch(e["completed"])))
        for n, e in items.items()), "calendar state items")


def _check_round(r, statuses) -> None:
    _check(r is None or (isinstance(r, dict) and set(r) == {"time", "status", "digest"} and _is_time(r["time"])
                         and r["status"] in statuses and _is_sha(r["digest"])), "calendar state last round")


def check_calendar_state(d) -> None:
    _check(isinstance(d, dict) and set(d) == _CALENDAR_FIELDS and d["version"] == CALENDAR_VERSION
           and _is_sha(d["calendar_sha256"]), "calendar state")
    _check_items(d["items"], _EVENTS_KEY)
    _check_round(d["last_round"], ("complete", "incomplete"))
    t = d["tasks"]
    _check(t is None or (isinstance(t, dict) and set(t) == {"calendar_sha256", "items"}
                         and _is_sha(t["calendar_sha256"])), "calendar state tasks")
    if t is not None:
        _check_items(t["items"], _TASK_KEY, tasks=True)


def _from_version_1(d) -> dict:
    """A file of a build before calendar-confirmation: `items` and `last_round` stay (no new PUT), `deferred` goes,
    `deferred` as round status counts as `complete`."""
    _check(isinstance(d, dict) and set(d) == _CALENDAR_FIELDS_1 and d["version"] == 1
           and _is_sha(d["calendar_sha256"]), "calendar state")
    _check_items(d["items"], _EVENTS_KEY)
    _check(isinstance(d["deferred"], dict) and all(
        isinstance(n, str) and _RESOURCE_NAME.fullmatch(n) and isinstance(e, dict) and set(e) == {"since", "rule"}
        and _is_time(e["since"]) and e["rule"] in ("kh2", "kh3") for n, e in d["deferred"].items()),
        "calendar state deferred")
    _check_round(d["last_round"], ("complete", "incomplete", "deferred"))
    last = d["last_round"]
    if last is not None and last["status"] == "deferred":
        last = {**last, "status": "complete"}
    return {"version": CALENDAR_VERSION, "calendar_sha256": d["calendar_sha256"], "items": d["items"],
            "last_round": last, "tasks": None}


def load_calendar_state(storage: Storage) -> dict | None:
    """Missing or invalid → None (the service starts as with a lost state); version 1 is read as version 2."""
    try:
        with open(storage.root / STATE / CALENDAR_FILE, encoding="utf-8") as file:
            payload = json.load(file)
        if isinstance(payload, dict) and payload.get("version") == 1:
            payload = _from_version_1(payload)
        check_calendar_state(payload)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return payload


def save_calendar_state(storage: Storage, payload: dict) -> None:
    check_calendar_state(payload)
    storage.write_json(storage.root / STATE / CALENDAR_FILE, payload)


def calendar_state_for(payload: dict | None, calendar_sha256: str) -> dict:
    """Another calendar URL than remembered discards items and the last round (plan calendar-sync §4 item 6); the
    task list keeps its own part."""
    if payload is None:
        return new_calendar_state(calendar_sha256)
    if payload["calendar_sha256"] != calendar_sha256:
        return new_calendar_state(calendar_sha256, payload["tasks"])
    return payload


def tasks_state_for(payload: dict | None, calendar_sha256: str) -> dict:
    """The part of the task list (plan calendar-confirmation §7); another URL discards its items."""
    tasks = payload["tasks"] if payload is not None else None
    if tasks is None or tasks["calendar_sha256"] != calendar_sha256:
        return {"calendar_sha256": calendar_sha256, "items": {}}
    return tasks


# Scheduler state state/sync-scheduler.json (plan scheduler §4.6): written only by `upb-sync-scheduler`, every change
# as read, change, write under the state lock. Allowlist; unlike the other service states an invalid file is not
# treated as missing, because it can carry a halt or a login block (D193 (6)).

SCHEDULER_FILE = "sync-scheduler.json"
SCHEDULER_VERSION = 1
OUTCOMES = ("ok", "error", "login_refused", "run_not_startable", "run_crashed", "aborted")
CRITICAL = ("login_refused", "run_not_startable", "run_crashed")
_SCHEDULER_FIELDS = frozenset({"version", "next_seq", "applied_seq", "last_run", "login_not_before", "streak",
                               "halted"})
_SECOND = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
INVALID = object()  # `load_scheduler_state`: present, but not readable or not valid


def _is_second(w) -> bool:
    return isinstance(w, str) and _SECOND.fullmatch(w) is not None and _is_time(w)


def _is_count(w, minimum) -> bool:
    return type(w) is int and w >= minimum


def new_scheduler_state() -> dict:
    return {"version": SCHEDULER_VERSION, "next_seq": 1, "applied_seq": 0, "last_run": None,
            "login_not_before": None, "streak": None, "halted": None}


def check_scheduler_state(d) -> None:
    _check(isinstance(d, dict) and set(d) == _SCHEDULER_FIELDS and type(d["version"]) is int
           and d["version"] == SCHEDULER_VERSION and _is_count(d["next_seq"], 1)
           and _is_count(d["applied_seq"], 0) and d["applied_seq"] < d["next_seq"], "scheduler state")
    r = d["last_run"]
    _check(r is None or (
        isinstance(r, dict) and set(r) == {"seq", "start", "slot", "end", "exit_code", "outcome"}
        and _is_count(r["seq"], 1) and r["seq"] < d["next_seq"] and _is_second(r["start"]) and _is_second(r["slot"])
        and (r["end"] is None or _is_second(r["end"]))
        and (r["exit_code"] is None or (type(r["exit_code"]) is int and -64 <= r["exit_code"] <= 255))
        and (r["outcome"] is None or r["outcome"] in OUTCOMES)
        and (r["end"] is None) == (r["exit_code"] is None) == (r["outcome"] is None)), "scheduler state last run")
    _check(d["login_not_before"] is None or _is_second(d["login_not_before"]), "scheduler state login block")
    s = d["streak"]
    _check(s is None or (
        isinstance(s, dict) and set(s) == {"outcome", "first", "last", "runs"} and s["outcome"] in CRITICAL
        and _is_second(s["first"]) and _is_second(s["last"]) and s["first"] <= s["last"]
        and _is_count(s["runs"], 1)), "scheduler state streak")
    h = d["halted"]
    _check(h is None or (isinstance(h, dict) and set(h) == {"outcome", "since"} and h["outcome"] in CRITICAL
                         and _is_second(h["since"])), "scheduler state halt")


def load_scheduler_state(root) -> dict | None | object:
    """Missing → None; not readable or not valid → `INVALID`."""
    try:
        with open(Path(root) / STATE / SCHEDULER_FILE, encoding="utf-8") as file:
            payload = json.load(file)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return INVALID
    try:
        check_scheduler_state(payload)
    except (ValueError, TypeError, KeyError):
        return INVALID
    return payload


def save_scheduler_state(storage: Storage, payload: dict) -> None:
    check_scheduler_state(payload)
    storage.write_json(storage.root / STATE / SCHEDULER_FILE, payload)


def delete_scheduler_state(storage: Storage) -> None:
    storage.delete_state(storage.root / STATE / SCHEDULER_FILE)
