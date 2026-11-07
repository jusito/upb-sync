"""Authoritative state inventory and an identical, restorable payload file."""

import json
import re
from dataclasses import dataclass, replace

from upb_sync_core.output import links, views
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.events import tombstones
from upb_sync_core.events.model import Event, from_json, to_json
from upb_sync_core.events.times import sort_key


@dataclass(frozen=True)
class Inventory:
    status: str
    events: tuple[Event, ...] = ()


def state_path(storage, entry_key):
    if not isinstance(entry_key,str) or not re.fullmatch(
            r'(?:course-[1-9][0-9]{0,17}|(?:general|timetable)-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4}))',entry_key):
        raise ValueError('event key')
    return storage.root/'state'/'events'/f'{entry_key}.json'


def read(storage, entry_key, path):
    state = state_path(storage,entry_key)
    try:
        # The same path protection as when writing, also for authoritative read data.
        storage._parts(state,('state',))
        storage._parts(path,('data',))
        source = state if state.exists() else path
        if not source.exists():
            return Inventory('missing')
        with open(source,encoding='utf-8') as file:
            events = from_json(json.load(file))
        return Inventory('valid',events)
    except (ValueError,TypeError,OSError,UnicodeError):
        storage._log.event(level='error',error=ErrorCode.EVENTS_INVENTORY_INVALID,
                            location='upb_sync_core.events.store:read')
        return Inventory('locked')


def _predecessor(storage, entry_key):
    """The state copy before the write, or None (missing or invalid: no predecessor, plan calendar-confirmation
    §3.1); the copy in `data/` never counts."""
    state = state_path(storage,entry_key)
    try:
        storage._parts(state,('state',))
        if state.is_symlink() or not state.is_file():
            return None
        with open(state,encoding='utf-8') as file:
            return from_json(json.load(file))
    except (ValueError,TypeError,OSError,UnicodeError,RecursionError):
        return None


def write(storage, register, entry_key, path, events, *, now=None):
    """Tombstones (D326): step 1 before the store files, step 3 after them; `now` is the time of the tombstones."""
    clean = []
    for event in events:
        payload = {f:links.replace_links(getattr(event,f),register)
                 for f in ('title','location','scope') if getattr(event,f) is not None}
        if event.url is not None:
            payload['url'] = links.canonical(event.url,register)
        if event.time.raw_text is not None:
            payload['time'] = replace(event.time,raw_text=links.replace_links(event.time.raw_text,register))
        clean.append(replace(event,**payload))
    payload = to_json(clean)
    unparsed = json.dumps(payload,ensure_ascii=False,indent=1,sort_keys=True).encode('utf-8')
    if storage._register.contains_structure(payload) or storage._register.contains(unparsed):
        storage._secret_found()
    now = now or tombstones.now()
    previous = _predecessor(storage,entry_key)
    written = {t.id for t in clean}
    tombstones.before_write(storage,entry_key,previous,written,now)
    # State first: even after a subsequent error, the next restoration stays possible.
    for destination in (state_path(storage,entry_key),path):
        parts = storage._parts(destination,('state','data'))
        storage._check_names(*parts)
        if not destination.exists() or destination.read_bytes() != unparsed:
            storage.write_json(destination,payload)
    if previous is not None:
        tombstones.after_write(storage,entry_key,[t for t in previous if t.id not in written],now)
    if entry_key.startswith('general-'):
        # Readable copy beside events.json, with the same completeness (D91, plan readability §6.4).
        text = views.general_events_md(entry_key.removeprefix('general-'),sorted(clean,key=sort_key))
        storage.put(path.with_name('events.md'),None if text is None else text.encode())
