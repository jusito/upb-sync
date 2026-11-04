"""Authoritative state inventory and an identical, restorable payload file."""

import json
import re
from dataclasses import dataclass, replace

from upb_sync_core.output import links
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.events.model import Event, from_json, to_json


@dataclass(frozen=True)
class Inventory:
    status: str
    cal_events: tuple[Event, ...] = ()


def state_path(storage, entry_key):
    if not isinstance(entry_key,str) or not re.fullmatch(
            r'(?:kurs-[1-9][0-9]{0,17}|(?:allgemein|stundenplan)-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4}))',entry_key):
        raise ValueError('Terminschlüssel')
    return storage.root/'state'/'termine'/f'{entry_key}.json'


def read(storage, entry_key, path):
    state = state_path(storage,entry_key)
    try:
        # The same path protection as when writing, also for authoritative read data.
        storage._parts(state,('state',))
        storage._parts(path,('data',))
        quelle = state if state.exists() else path
        if not quelle.exists():
            return Inventory('fehlt')
        with open(quelle,encoding='utf-8') as file:
            cal_events = from_json(json.load(file))
        return Inventory('gueltig',cal_events)
    except (ValueError,TypeError,OSError,UnicodeError):
        storage._log.event(level='error',error=ErrorCode.EVENTS_INVENTORY_INVALID,
                            location='upb_sync_core.events.store:read')
        return Inventory('gesperrt')


def write(storage, register, entry_key, path, cal_events):
    clean = []
    for cal_event in cal_events:
        payload = {f:links.replace_links(getattr(cal_event,f),register)
                 for f in ('titel','ort','geltungsbereich') if getattr(cal_event,f) is not None}
        if cal_event.url is not None:
            payload['url'] = links.canonical(cal_event.url,register)
        if cal_event.zeit.raw_text is not None:
            payload['zeit'] = replace(cal_event.zeit,raw_text=links.replace_links(cal_event.zeit.raw_text,register))
        clean.append(replace(cal_event,**payload))
    payload = to_json(clean)
    unparsed = json.dumps(payload,ensure_ascii=False,indent=1,sort_keys=True).encode('utf-8')
    if storage._register.contains_structure(payload) or storage._register.contains(unparsed):
        storage._secret_found()
    # State first: even after a subsequent error, the next restoration stays possible.
    for destination in (state_path(storage,entry_key),path):
        teile = storage._parts(destination,('state','data'))
        storage._check_names(*teile)
        if not destination.exists() or destination.read_bytes() != unparsed:
            storage.write_json(destination,payload)
