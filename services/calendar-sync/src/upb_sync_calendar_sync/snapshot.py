"""Snapshot of the store under the storage lock (plan calendar-sync §7 KH1, §8; D101, D106).

Reads only `state/state.json` (`manifest.courses`, `manifest.activities`, `runs`, `retired_stores`) and the
authoritative inventories `state/events/<key>.json`, never `data/`. The storage lock is held only while reading into memory
and released before any DAV request; a sync waits at most this long.
"""

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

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

    @property
    def present_keys(self) -> set[str]:
        return {k for k, events in self.inventories.items() if events}


def _read_all(root: Path) -> tuple[bytes | None, dict[str, bytes], bool]:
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
    if total > MAX_BYTES:
        raise TooLarge
    return state_bytes, files, migration


def read(root: Path, *, wait=None) -> Snapshot:
    """Unavailable, TooLarge, or lock.Blocked (via `wait`, which may raise to stop waiting)."""
    held = lock.take(root, lock.STORAGE, wait_time=None, tick=5.0, on_wait=wait)
    try:
        state_bytes, files, migration = _read_all(root)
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
    activities = {k: {"url": v["url"]} for k, v in loaded.manifest["activities"].items()}
    inventories, invalid = {}, []
    for key, payload in files.items():
        try:
            inventories[key] = from_json(json.loads(payload.decode("utf-8")))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            invalid.append(key)
    retired = frozenset(loaded.retired_stores)
    digest_input = ["calendar-input-v1",
                    [{"time": r.time, "exit_code": r.exit_code, "scope": r.scope} for r in runs],
                    courses, activities,
                    sorted([key, hashlib.sha256(payload).hexdigest()] for key, payload in files.items())]
    if retired:  # the digest of a state without the field stays as it was
        digest_input.append(sorted(retired))
    digest = hashlib.sha256(json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return Snapshot(runs, Names(courses, activities), inventories, sorted(invalid), digest, retired)
