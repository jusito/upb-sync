"""Pure reconciliation plan from target set, listing and service state (plan calendar-sync §6, §7; D98, D105, D106).

No I/O. The plan decides every request of a round in advance; the service only executes it (PUTs before
DELETEs) and stops on KH4. Deletion guards:

- KH0: no run with exit code 0 and scope `full` in `runs` → no DELETE at all, foreign resources included.
- KH1a: an invalid inventory → no DELETE; PUTs of the valid inventories run; round `incomplete`.
- KH3: an inventory with remembered items is missing or empty → its DELETEs deferred; an empty target set
  with a non-empty calendar → every DELETE deferred.
- KH2: own deletions ≥ 50 % of the own resources in the calendar and ≥ 3 → all of them deferred.
- A deferred deletion is executed once a run with exit code 0 and scope `full` ended after the deferral and
  the deletion is still due (spec §7.2 "the next complete run confirms").
- Retired stores (plan deletion §6, D289): resources of a missing store whose key the sync removed on purpose
  (`retired_stores`) are deleted without KH3 and do not count for KH2; KH0 and KH1a hold as before.
"""

import re
from dataclasses import dataclass, field

OWN_NAME = re.compile(r"[0-9a-f]{32}\.ics")
COMPLETE, INCOMPLETE, DEFERRED = "complete", "incomplete", "deferred"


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
class Run:
    time: str
    exit_code: int
    scope: str  # `full` or `partial`; an entry without scope is `partial` (D117)


@dataclass(frozen=True)
class Put:
    name: str
    key: str
    body: bytes
    sha256: str
    if_match: str | None  # None: create with `If-None-Match: *`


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
    deferred: dict[str, dict] = field(default_factory=dict)  # name → {since, rule}, the new service state part
    withheld: dict[str, str] = field(default_factory=dict)  # name → reason (kh0, kh1a, kh2, kh3) for this round
    drop: list[str] = field(default_factory=list)  # remembered names neither desired nor in the calendar
    without_etag: list[str] = field(default_factory=list)  # never overwritten, never deleted (warning)
    collections: list[str] = field(default_factory=list)  # never deleted (warning)
    status: str = COMPLETE

    @property
    def comparison(self) -> str | None:
        """The guard that withheld deletions in this round, for the log (kh0 before kh3 before kh2)."""
        for rule in ("kh0", "kh1a", "kh3", "kh2"):
            if rule in self.withheld.values():
                return rule
        return None


def full_run_exists(runs: list[Run], after: str | None = None) -> bool:
    return any(r.exit_code == 0 and r.scope == "full" and (after is None or r.time > after) for r in runs)


def plan(desired: dict[str, Desired], listing: dict[str, Listed], items: dict[str, dict], deferred: dict[str, dict],
         runs: list[Run], *, invalid_inventories: bool, present_keys: set[str], now: str,
         retired: set[str] = frozenset()) -> Plan:
    """`items`/`deferred`: the remembered service state (§8); `present_keys`: keys of the valid, non-empty
    inventories in this snapshot; `now`: UTC time in the format of `runs[].time`; `retired`: keys of
    `retired_stores` in state.json."""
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
            continue  # never overwritten (plan §6.2)
        elif remembered is not None and remembered["sha256"] == want.sha256 and remembered["etag"] == listed.etag:
            p.unchanged += 1
        elif remembered is not None and remembered["sha256"] == want.sha256 and remembered["etag"] is None:
            p.adopt[name] = listed.etag
        else:
            p.puts.append(Put(name, want.key, want.body, want.sha256, listed.etag))
    p.puts.sort(key=lambda put: (put.if_match is not None, put.name))  # create before update (plan §6.1)

    candidates = sorted(n for n, e in listing.items() if n not in desired and not e.collection and e.etag is not None)
    own = {n for n in listing if OWN_NAME.fullmatch(n) and not listing[n].collection} | set(items)
    own_listed = {n for n in own if n in listing and not listing[n].collection}
    reasons: dict[str, str] = {}
    if not full_run_exists(runs):
        reasons = {n: "kh0" for n in candidates}
    elif invalid_inventories:
        reasons = {n: "kh1a" for n in candidates}
    else:
        vanished = {e["key"] for e in items.values()} - present_keys
        removed = {n for n in candidates if n in items and items[n]["key"] in vanished & set(retired)}
        if not desired and listing:
            reasons = {n: "kh3" for n in candidates if n not in removed}
        else:
            for n in candidates:
                if n in items and items[n]["key"] in vanished and n not in removed:
                    reasons[n] = "kh3"
        own_candidates = [n for n in candidates if n in own and n not in removed]
        if len(own_candidates) >= 3 and 2 * len(own_candidates) >= len(own_listed):
            for n in own_candidates:
                reasons.setdefault(n, "kh2")
    for name in candidates:
        rule = reasons.get(name)
        before = deferred.get(name)
        if rule in ("kh2", "kh3") and before is not None and full_run_exists(runs, after=before["since"]):
            rule = None  # confirmed by a complete run that ended after the deferral
        if rule is None:
            p.deletes.append(Delete(name, listing[name].etag, name in own))
            continue
        p.withheld[name] = rule
        if rule in ("kh2", "kh3"):
            p.deferred[name] = {"since": before["since"] if before else now, "rule": rule}

    for name in sorted(set(items) | set(deferred)):
        if name not in desired and name not in listing and name in items:
            p.drop.append(name)
    if invalid_inventories:
        p.status = INCOMPLETE
    elif p.withheld:
        p.status = DEFERRED
    return p
