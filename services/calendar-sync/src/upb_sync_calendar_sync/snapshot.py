"""Snapshot of the store under the storage lock (plan calendar-sync §7 KH1, §8; D101, D106).

Reads only `state/state.json` (`manifest.courses`, `manifest.activities`, `manifest.reviews`, `runs`, `deferred`,
`retired_stores`), the authoritative inventories `state/events/<key>.json` and the tombstones
`state/event-tombstones.json` (plan calendar-confirmation §7), never `data/`. The storage lock is held only while
reading into memory and released before any DAV request; a sync waits at most this long.
"""

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from upb_sync_core.events import tombstones as tombstone_file
from upb_sync_core.events.model import Event, from_json
from upb_sync_core.storage import lock, state as status
from upb_sync_calendar_sync.ical import Names
from upb_sync_calendar_sync.reconcile import Run

MAX_BYTES = 32 * 1024 * 1024
KEY = re.compile(r"course-[1-9][0-9]{0,17}|(?:general|timetable)-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})")


class Unavailable(Exception):
    """KH1: state.json missing, invalid, another version, or a migration is pending. Carries no content."""


class TooLarge(Exception):
    """More than 32 MiB (`calendar_snapshot_invalid`)."""


@dataclass(frozen=True)
class Snapshot:
    runs: list[Run]
    names: Names
    inventories: dict[str, tuple[Event, ...]]
    invalid: list[str]  # keys of invalid inventories (KH1a)
    digest: str
    retired: frozenset[str] = frozenset()  # `retired_stores` of state.json (plan deletion §6, D289)
    tombstones: dict = field(default_factory=dict)  # key → ID → {at, activity, type} (D326)
    tombstones_invalid: bool = False  # D7: no deletion after a tombstone in this round
    marked: frozenset = frozenset()  # (key, ID) whose deletion the sync defers (plan calendar-confirmation §5.1)
    finished: dict = field(default_factory=dict)  # cmid → sorted `finished` of its reviews (§6.3)

    @property
    def present_keys(self) -> set[str]:
        return {k for k, events in self.inventories.items() if events}


def _read_all(root: Path) -> tuple[bytes | None, dict[str, bytes], bool, bytes | None]:
    base = root / "state"
    migration = (base / "migration.json").exists()
    total = 0
    try:
        with open(base / status.FILE, "rb") as file:
            state_bytes = file.read(MAX_BYTES + 1)
    except FileNotFoundError:
        state_bytes = None
    total += len(state_bytes or b"")
    files: dict[str, bytes] = {}
    events = base / "events"
    names = sorted(os.listdir(events)) if events.is_dir() else []
    for name in names:
        if not name.endswith(".json") or KEY.fullmatch(name[:-5]) is None:
            continue  # `.tmp-*` and anything else outside the key pattern is ignored (§8)
        path = events / name
        if path.is_symlink() or not path.is_file():
            files[name[:-5]] = b""
            continue
        with open(path, "rb") as file:
            files[name[:-5]] = file.read(MAX_BYTES + 1)
        total += len(files[name[:-5]])
        if total > MAX_BYTES:
            raise TooLarge
    book = base / tombstone_file.FILE
    tombstones = None
    if book.is_symlink() or (book.exists() and not book.is_file()):
        tombstones = b""  # invalid (D7)
    elif book.exists():
        with open(book, "rb") as file:
            tombstones = file.read(tombstone_file.MAX_BYTES + 1)
        total += len(tombstones)
    if total > MAX_BYTES:
        raise TooLarge
    return state_bytes, files, migration, tombstones


def read(root: Path, *, wait=None) -> Snapshot:
    """Unavailable, TooLarge, or lock.Blocked (via `wait`, which may raise to stop waiting)."""
    held = lock.take(root, lock.STORAGE, wait_time=None, tick=5.0, on_wait=wait)
    try:
        state_bytes, files, migration, book = _read_all(root)
    finally:
        held.release()  # before any DAV request (§8)
    if state_bytes is None or migration:
        raise Unavailable
    try:
        loaded = status.parse(json.loads(state_bytes.decode("utf-8")))
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise Unavailable from None
    runs = [Run(r.time, r.exit_code, status.run_scope(r)) for r in loaded.runs]
    courses = {k: {"path": v["path"], "url": v["url"]} for k, v in loaded.manifest["courses"].items()}
    activities = {k: {"url": v["url"], "name": v["name"], "submitted": v.get("submitted")}
                  for k, v in loaded.manifest["activities"].items()}
    finished: dict[int, list[str]] = {}
    for review in loaded.manifest["reviews"].values():
        if review.get("finished"):
            finished.setdefault(review["cmid"], []).append(review["finished"])
    finished = {cmid: sorted(times) for cmid, times in sorted(finished.items())}
    inventories, invalid = {}, []
    for key, payload in files.items():
        try:
            inventories[key] = from_json(json.loads(payload.decode("utf-8")))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            invalid.append(key)
    retired = frozenset(loaded.retired_stores)
    removed, removed_invalid = _tombstones(book)
    marked = _marked(loaded.deferred, inventories)
    digest_input = ["calendar-input-v2",
                    [{"time": r.time, "exit_code": r.exit_code, "scope": r.scope} for r in runs],
                    courses, activities,
                    sorted([key, hashlib.sha256(payload).hexdigest()] for key, payload in files.items()),
                    sorted(retired), hashlib.sha256(book or b"").hexdigest() if book is not None else None,
                    sorted(marked), [[cmid, times] for cmid, times in finished.items()]]
    digest = hashlib.sha256(json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return Snapshot(runs, Names(courses, activities), inventories, sorted(invalid), digest, retired, removed,
                    removed_invalid, marked, finished)


def _tombstones(book: bytes | None) -> tuple[dict, bool]:
    """Missing → empty; invalid, too large or a key outside `EVENTS_KEY` → empty and invalid (D7)."""
    if book is None:
        return {}, False
    try:
        if len(book) > tombstone_file.MAX_BYTES:
            raise ValueError("tombstones too large")
        return tombstone_file.parse(json.loads(book.decode("utf-8"))), False
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return {}, True


def _marked(deferred: dict, inventories: dict) -> frozenset:
    """Plan calendar-confirmation §5.1 (D319): `event:<key>:<id>` marks one event, `course:<n>` every event of
    `course-<n>`, `semester:<sem>` every event of `general-<sem>` and `timetable-<sem>`; other kinds and stores
    outside the snapshot mark nothing."""
    marked = set()
    for entry in deferred.values():
        for candidate in entry["candidates"]:
            kind, _, rest = candidate.partition(":")
            if kind == "event":
                key, _, event_id = rest.partition(":")  # keys never contain a colon, IDs do
                if key in inventories and event_id:
                    marked.add((key, event_id))
                continue
            keys = {"course": [f"course-{rest}"], "semester": [f"general-{rest}", f"timetable-{rest}"]}.get(kind, [])
            for key in keys:
                marked |= {(key, e.id) for e in inventories.get(key, ())}
    return frozenset(marked)
