"""File-wise, purely functional reconciliation using only released coverage."""

from dataclasses import dataclass

from upb_sync_core.events.coverage import covers
from upb_sync_core.events.model import Event
from upb_sync_core.events.times import sort_key


@dataclass(frozen=True)
class Result:
    events: tuple[Event, ...]
    new_ids: frozenset[str]
    changed_ids: frozenset[str]
    deleted_ids: frozenset[str]
    kept_ids: frozenset[str]


def merge(inventory, new, coverage, superseded=frozenset()):
    old = {t.id:t for t in inventory}
    delivered = {}
    for event in new:
        if event.id in delivered:
            raise ValueError('duplicate ID')
        delivered[event.id] = event
    deleted, kept = set(), set()
    result = dict(delivered)
    for id, event in old.items():
        if id in delivered:
            continue
        if id in superseded or all(h in coverage and covers(coverage[h],event) for h in event.subsources):
            deleted.add(id)
        else:
            result[id] = event
            kept.add(id)
    return Result(tuple(sorted(result.values(),key=sort_key)),
                    frozenset(delivered.keys()-old.keys()),
                    frozenset(id for id in delivered.keys() & old.keys() if delivered[id] != old[id]),
                    frozenset(deleted),frozenset(kept))
