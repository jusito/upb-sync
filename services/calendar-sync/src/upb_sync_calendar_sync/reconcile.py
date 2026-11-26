"""Pure reconciliation plan from target set, listing and service state (plan calendar-sync §6; plan
calendar-confirmation §4.2; D98, D105, D326, D327).

No I/O. The plan decides every request of a round in advance; the service only executes it (PUTs before
DELETEs) and stops on KH4. The calendar deletes only what the sync removed on purpose, per collection:

- D1, D1t, D3 (`released`): own names a tombstone of a valid store releases, or an event of a valid store that no
  longer gives a resource; the caller computes them from the snapshot, without the service state.
- D2: an own resource the service state assigns to a missing store in `retired_stores` (D289).
- D4: a foreign resource (name not `<32 hex>.ics`), in every round.
- D6, D7 (`incomplete`): an invalid store or tombstone file; the round is incomplete, nothing else changes.
- D8: every other own resource that is no target stays and is only counted (`orphaned`).

Exit codes, `runs` and the share of deletions play no part (KH0, KH2, KH3 are gone).
"""

import re
from dataclasses import dataclass, field

from upb_sync_calendar_sync.tasks import OPEN

OWN_NAME = re.compile(r"[0-9a-f]{32}\.ics")
COMPLETE, INCOMPLETE = "complete", "incomplete"


@dataclass(frozen=True)
class Listed:
    etag: str | None
    collection: bool = False


@dataclass(frozen=True)
class Desired:
    key: str
    body: bytes
    sha256: str


@dataclass(frozen=True)
class Put:
    name: str
    key: str
    body: bytes
    sha256: str
    if_match: str | None  # None: create with `If-None-Match: *`
    read_first: bool = False  # task list: the server's version may carry the user's checkmark, read it first (D592)
    completed: str | None = None  # task list: write it completed at this time, the user's checkmark we wrote (D592)


@dataclass(frozen=True)
class Delete:
    name: str
    if_match: str
    own: bool


@dataclass
class Plan:
    puts: list[Put] = field(default_factory=list)
    deletes: list[Delete] = field(default_factory=list)
    adopt: dict[str, str] = field(default_factory=dict)  # name → listing ETag taken over without a request
    unchanged: int = 0
    kept_by_user: list[str] = field(default_factory=list)  # task list: changed by the user only (§6.4)
    orphaned: list[str] = field(default_factory=list)  # D8: own, no target, nothing released it
    drop: list[str] = field(default_factory=list)  # remembered names neither desired nor in the calendar
    without_etag: list[str] = field(default_factory=list)  # never overwritten, never deleted (warning)
    collections: list[str] = field(default_factory=list)  # never deleted (warning)
    status: str = COMPLETE


def tombstone_names(tombstones: dict, stores: dict[str, set[str]], names) -> set[str]:
    """D1, D5: the names `names(key, id)` (a set: every possible name of the event, plan calendar-tweaks §3.3) of
    every tombstone whose store is present and valid (`stores`: key → IDs) and no longer holds the ID."""
    return {name for key, removed in tombstones.items() if key in stores
            for event_id in removed if event_id not in stores[key] for name in names(key, event_id)}


def plan(desired: dict[str, Desired], listing: dict[str, Listed], items: dict[str, dict], *,
         released: set[str] = frozenset(), retired: set[str] = frozenset(), existing: set[str] = frozenset(),
         invalid: set[str] = frozenset(), incomplete: bool = False, keep_user_changes: bool = False) -> Plan:
    """`items`: the remembered service state of the collection; `released`: own names D1, D1t and D3 allow to
    delete; `retired`: `retired_stores`; `existing`: keys of every store in the snapshot (valid or not); `invalid`:
    keys of invalid stores (their resources are not counted as orphaned); `incomplete`: D6 or D7 in this round;
    `keep_user_changes`: the task list keeps a change of the user while our content is unchanged (§6.4)."""
    p = Plan()
    for name, entry in listing.items():
        if entry.collection:
            p.collections.append(name)
        elif entry.etag is None:
            p.without_etag.append(name)

    for name, want in desired.items():
        listed = listing.get(name)
        remembered = items.get(name)
        if listed is None:
            p.puts.append(Put(name, want.key, want.body, want.sha256, None))
        elif listed.collection or listed.etag is None:
            continue  # never overwritten (calendar-sync §6.2)
        elif remembered is not None and remembered["sha256"] == want.sha256 and remembered["etag"] == listed.etag:
            p.unchanged += 1
        elif remembered is not None and remembered["sha256"] == want.sha256 and remembered["etag"] is None:
            if remembered.get("completed"):
                p.unchanged += 1  # not taken over: the server's version may be the user's (KC-R2), read at the next change
            else:
                p.adopt[name] = listed.etag
        elif keep_user_changes and remembered is not None and remembered["sha256"] == want.sha256:
            p.kept_by_user.append(name)  # only the user changed it (e.g. ticked it off): send nothing
        elif keep_user_changes and OPEN in want.body:  # an open task keeps the user's checkmark (D592)
            ours = remembered is not None and remembered["etag"] is not None and remembered["etag"] == listed.etag
            p.puts.append(Put(name, want.key, want.body, want.sha256, listed.etag, not ours,
                              remembered.get("completed") if ours else None))
        else:
            p.puts.append(Put(name, want.key, want.body, want.sha256, listed.etag))
    p.puts.sort(key=lambda put: (put.if_match is not None, put.name))  # create before update (§6.1)

    for name in sorted(listing):
        entry = listing[name]
        if name in desired or entry.collection or entry.etag is None:
            continue
        if not OWN_NAME.fullmatch(name):
            p.deletes.append(Delete(name, entry.etag, False))  # D4
            continue
        key = items.get(name, {}).get("key")
        if name in released or (key in retired and key not in existing):  # D1, D1t, D3; D2
            p.deletes.append(Delete(name, entry.etag, True))
        elif key not in invalid:
            p.orphaned.append(name)  # D8

    for name in sorted(items):
        if name not in desired and name not in listing:
            p.drop.append(name)
    if incomplete:
        p.status = INCOMPLETE
    return p
