"""Tombstones of removed event IDs (plan calendar-confirmation §3, D326): `state/event-tombstones.json`.

Every removal of an event ID from a store leaves a tombstone, whatever the reason (released deletion, replacement,
move to another store, a replaced PAUL month); the calendar service deletes exactly these resources. The store
writer calls `before_write` (step 1) before and `after_write` (step 3) after the store files, so a fault leaves at
most a missing tombstone, never a stale one. One file for every store; every step is atomic and writes only on a
change. Tombstones older than 90 days go, at most 20 000 stay (the oldest go first).
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from upb_sync_core.events import ids
from upb_sync_core.events.model import EventType
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.storage.state import EVENTS_KEY

FILE = 'event-tombstones.json'
VERSION = 1
MAX_AGE = timedelta(days=90)
MAX_ENTRIES = 20_000
MAX_BYTES = 8 * 1024 * 1024  # 20 000 entries need about 3 MiB; larger counts as invalid (D7 of the calendar)
_FIELDS = frozenset({'at', 'activity', 'type'})
_TYPES = frozenset(t.value for t in EventType)


def now() -> str:
    return datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')


def _time(text) -> datetime:
    if not isinstance(text, str) or len(text) != 20 or not text.endswith('Z'):
        raise ValueError('tombstone time')
    return datetime.strptime(text, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=UTC)


def _check_id(event_id) -> None:
    if not isinstance(event_id, str):
        raise ValueError('tombstone ID')
    ids.check(event_id, event_id.split(':', 1)[0])


def parse(unparsed) -> dict[str, dict[str, dict]]:
    """The strict reader (also for the calendar snapshot): store → ID → {at, activity, type}; ValueError."""
    if not isinstance(unparsed, dict) or set(unparsed) != {'version', 'removed'} or unparsed['version'] != VERSION \
            or type(unparsed['version']) is not int or not isinstance(unparsed['removed'], dict):
        raise ValueError('tombstone schema')
    for key, entries in unparsed['removed'].items():
        if not isinstance(key, str) or EVENTS_KEY.fullmatch(key) is None or not isinstance(entries, dict):
            raise ValueError('tombstone store')
        for event_id, entry in entries.items():
            _check_id(event_id)
            if not isinstance(entry, dict) or set(entry) != _FIELDS or entry['type'] not in _TYPES:
                raise ValueError('tombstone entry')
            _time(entry['at'])
            activity = entry['activity']
            if activity is not None and (type(activity) is not int or not 0 < activity < 10**18):
                raise ValueError('tombstone activity')
    return {k: {i: dict(e) for i, e in v.items()} for k, v in unparsed['removed'].items()}


@dataclass
class Book:
    removed: dict[str, dict[str, dict]]
    invalid: bool = False


def path(storage):
    return storage.root / 'state' / FILE


def load(storage) -> Book:
    """Missing → empty; invalid → empty, `events_inventory_invalid` (`comparison=tombstones`)."""
    target = path(storage)
    try:
        storage._parts(target, ('state',))
        if not target.exists():
            return Book({})
        if target.is_symlink() or not target.is_file() or target.stat().st_size > MAX_BYTES:
            raise ValueError('tombstone file')
        with open(target, encoding='utf-8') as file:
            return Book(parse(json.load(file)))
    except (ValueError, TypeError, OSError, UnicodeError, RecursionError):
        storage._log.event(level='error', error=ErrorCode.EVENTS_INVENTORY_INVALID, comparison='tombstones',
                           location='upb_sync_core.events.tombstones:load')
        return Book({}, invalid=True)


def _prune(removed: dict, at: str) -> dict:
    limit = _time(at) - MAX_AGE
    entries = sorted(((e['at'], k, i) for k, v in removed.items() for i, e in v.items() if _time(e['at']) >= limit),
                     reverse=True)[:MAX_ENTRIES]
    kept: dict[str, dict] = {}
    for _, key, event_id in sorted(entries, key=lambda x: (x[1], x[2])):
        kept.setdefault(key, {})[event_id] = removed[key][event_id]
    return kept


def _save(storage, book: Book, removed: dict, at: str) -> None:
    removed = _prune(removed, at)
    if removed == book.removed and not book.invalid:
        return
    storage.write_json(path(storage), {'version': VERSION, 'removed': removed})


def before_write(storage, key: str, previous, written_ids, at: str) -> None:
    """Step 1: without a predecessor (`previous` None) drop every tombstone of the store; otherwise those of the
    IDs this write writes (again)."""
    book = load(storage)
    removed = {k: dict(v) for k, v in book.removed.items()}
    if previous is None:
        removed.pop(key, None)
    elif key in removed:
        removed[key] = {i: e for i, e in removed[key].items() if i not in written_ids}
        if not removed[key]:
            del removed[key]
    _save(storage, book, removed, at)


def after_write(storage, key: str, events, at: str) -> None:
    """Step 3: one tombstone per event of the predecessor this write no longer holds."""
    book = load(storage)
    removed = {k: dict(v) for k, v in book.removed.items()}
    for event in events:
        removed.setdefault(key, {})[event.id] = {'at': at, 'activity': event.activity, 'type': str(event.type)}
    _save(storage, book, removed, at)


def forget(storage, key: str) -> None:
    """The store went on purpose (`_drop_store`): its tombstones go with it; the calendar uses `retired_stores`."""
    book = load(storage)
    removed = {k: v for k, v in book.removed.items() if k != key}
    _save(storage, book, removed, now())
