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


@dataclass(frozen=True)
class Resolution:
    """Target state of one store (plan deletion §3.5, DS-R9): `phase_one` (new and replaced events, old copies of
    moving events still there), `final` (after phase 2) and `replaced` (IDs superseded in either phase)."""
    phase_one: tuple[Event, ...]
    final: tuple[Event, ...]
    replaced: frozenset[str]


def merge(inventory, new, coverage, superseded=frozenset(), executable=None):
    """A missing event goes when its coverage releases it and, with `executable` (plan deletion §3.5, DS-R6), its ID
    is listed there; `None` is the behavior before the deletion control. Supersessions are never checked against
    `executable`."""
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
        if id in superseded or (all(h in coverage and covers(coverage[h],event) for h in event.subsources)
                                and (executable is None or id in executable)):
            deleted.add(id)
        else:
            result[id] = event
            kept.add(id)
    return Result(tuple(sorted(result.values(),key=sort_key)),
                    frozenset(delivered.keys()-old.keys()),
                    frozenset(id for id in delivered.keys() & old.keys() if delivered[id] != old[id]),
                    frozenset(deleted),frozenset(kept))


def candidates(plan, resolution):
    """Removal candidates per store (DS-R8): IDs in the store's inventory of `plan` that no `final` of `resolution`
    holds and that no supersession replaced. Moves between stores and supersessions are never candidates."""
    kept = {t.id for r in resolution.values() for t in r.final}
    return {key: frozenset(t.id for t in plan.files[key].inventory.events) - kept - r.replaced
            for key, r in resolution.items()}


def check_executable(plan, executable):
    """An explicit `executable` names every store of the plan that is not locked; a missing one is a program error."""
    if executable is not None and any(d.inventory.status != 'locked' and key not in executable
                                      for key, d in plan.files.items()):
        raise ValueError('executable without a store')
