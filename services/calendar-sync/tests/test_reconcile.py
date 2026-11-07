"""CS6 plan part and CS7 (plan calendar-sync §6.2, §7; D98, D105, D106, D117): the pure reconciliation plan.

Table tests for every row of §6.2 and every guard, then a seeded random sweep over thousands of situations that
checks the invariants no plan may break (no unconditional write, no DELETE of a target, no DELETE without a
complete run, no DELETE with an invalid inventory, KH2 holds unless confirmed).
"""

import random

import pytest

from upb_sync_calendar_sync.reconcile import Delete, Desired, Listed, Put, Run, plan, OWN_NAME

NOW = "2026-11-05T10:00:00Z"
FULL = [Run("2026-11-04T10:00:00Z", 0, "full")]


def name(i):
    return f"{i:032x}.ics"


def want(key="course-1", sha="s1"):
    return Desired(key, b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", sha)


def run_plan(desired=None, listing=None, items=None, deferred=None, runs=FULL, invalid=False, present=None):
    desired = desired or {}
    present = {d.key for d in desired.values()} if present is None else present
    return plan(desired, listing or {}, items or {}, deferred or {}, runs, invalid_inventories=invalid,
                present_keys=present, now=NOW)


# §6.2, one test per row

def test_target_not_in_calendar_create_with_if_none_match():
    p = run_plan({name(1): want()})
    assert p.puts == [Put(name(1), "course-1", want().body, "s1", None)] and p.status == "complete"


def test_target_in_calendar_etag_and_sha_match_nothing():
    p = run_plan({name(1): want()}, {name(1): Listed('"e"')}, {name(1): {"key": "course-1", "sha256": "s1", "etag": '"e"'}})
    assert p.puts == [] and p.deletes == [] and p.unchanged == 1 and p.adopt == {}


def test_sha_matches_remembered_etag_missing_take_over_the_listing_etag():
    p = run_plan({name(1): want()}, {name(1): Listed('"e"')}, {name(1): {"key": "course-1", "sha256": "s1", "etag": None}})
    assert p.puts == [] and p.adopt == {name(1): '"e"'}


@pytest.mark.parametrize("remembered", [
    None, {"key": "course-1", "sha256": "old", "etag": '"e"'}, {"key": "course-1", "sha256": "s1", "etag": '"other"'},
    {"key": "course-1", "sha256": "old", "etag": None},
])
def test_otherwise_put_with_if_match_of_the_listing(remembered):
    items = {name(1): remembered} if remembered else {}
    p = run_plan({name(1): want()}, {name(1): Listed('"e"')}, items)
    assert p.puts == [Put(name(1), "course-1", want().body, "s1", '"e"')]


@pytest.mark.parametrize("remembered", [True, False])
def test_not_target_but_in_calendar_delete_with_if_match(remembered):
    items = {name(9): {"key": "course-1", "sha256": "x", "etag": '"e9"'}} if remembered else {}
    p = run_plan({name(1): want()}, {name(1): Listed('"e1"'), name(9): Listed('"e9"')}, items)
    assert p.deletes == [Delete(name(9), '"e9"', True)]


def test_foreign_resource_deleted():
    p = run_plan({name(1): want()}, {name(1): Listed('"e1"'), "foreign.ics": Listed('"f"')})
    assert p.deletes == [Delete("foreign.ics", '"f"', False)]


def test_remembered_but_neither_target_nor_in_calendar_dropped_from_the_state():
    p = run_plan({}, {}, {name(9): {"key": "course-1", "sha256": "x", "etag": '"e"'}})
    assert p.drop == [name(9)] and p.puts == p.deletes == []


def test_child_without_etag_never_written_or_deleted_and_collection_never_deleted():
    listing = {name(1): Listed(None), name(2): Listed(None), "sub/": Listed('"c"', collection=True)}
    p = run_plan({name(1): want()}, listing)
    assert p.puts == [] and p.deletes == []
    assert sorted(p.without_etag) == [name(1), name(2)] and p.collections == ["sub/"]


def test_creates_before_updates():
    desired = {name(i): want(sha=f"s{i}") for i in range(4)}
    listing = {name(0): Listed('"a"'), name(2): Listed('"b"')}
    p = run_plan(desired, listing)
    assert [put.if_match is None for put in p.puts] == [True, True, False, False]


def test_lost_service_state_overwrites_every_target_once_with_if_match():
    desired = {name(i): want(sha=f"s{i}") for i in range(5)}
    listing = {name(i): Listed(f'"e{i}"') for i in range(5)}
    p = run_plan(desired, listing, {})
    assert [put.if_match for put in p.puts] == [f'"e{i}"' for i in range(5)] and p.deletes == []


def test_rewritten_data_no_permanent_put():
    """PUT without strong ETag → remembered etag None; next listing is taken over; then nothing (§6.4)."""
    items = {name(1): {"key": "course-1", "sha256": "s1", "etag": None}}
    first = run_plan({name(1): want()}, {name(1): Listed('"server-made"')}, items)
    assert first.puts == [] and first.adopt == {name(1): '"server-made"'}
    items[name(1)]["etag"] = '"server-made"'
    second = run_plan({name(1): want()}, {name(1): Listed('"server-made"')}, items)
    assert second.puts == [] and second.unchanged == 1


# §7 guards

@pytest.mark.parametrize("runs", [[], [Run("t", 0, "partial")], [Run("t", 1, "full")], [Run("t", 0, "partial"),
                                                                                     Run("u", 2, "full")]])
def test_kh0_without_a_complete_full_run_no_delete_not_even_foreign(runs):
    listing = {name(1): Listed('"e"'), "foreign.ics": Listed('"f"')}
    p = run_plan({name(2): want()}, listing, runs=runs)
    assert p.deletes == [] and len(p.puts) == 1
    assert p.withheld == {name(1): "kh0", "foreign.ics": "kh0"} and p.status == "deferred" and p.deferred == {}


def test_state_loss_40_own_resources_pilot_paul_and_failed_full_run_then_full_run():
    listing = {name(i): Listed(f'"e{i}"') for i in range(40)}
    desired = {name(i): want(sha=f"s{i}") for i in range(30)}
    runs = []
    for run in (Run("2026-11-05T01:00:00Z", 0, "partial"), Run("2026-11-05T02:00:00Z", 0, "partial"),
                Run("2026-11-05T03:00:00Z", 1, "full")):
        runs.append(run)
        assert run_plan(desired, listing, {}, runs=list(runs)).deletes == []
    runs.append(Run("2026-11-05T04:00:00Z", 0, "full"))
    p = run_plan(desired, listing, {}, runs=runs)
    assert sorted(d.name for d in p.deletes) == [name(i) for i in range(30, 40)]  # 10 of 40: below KH2


def test_own_names_without_state_count_for_kh2():
    listing = {name(i): Listed(f'"e{i}"') for i in range(10)}
    desired = {name(i): want() for i in range(4)}
    p = run_plan(desired, listing, {})
    assert p.deletes == [] and set(p.withheld.values()) == {"kh2"} and len(p.deferred) == 6


def test_kh1a_invalid_inventory_puts_but_no_delete():
    p = run_plan({name(1): want()}, {name(9): Listed('"e"')}, invalid=True)
    assert len(p.puts) == 1 and p.deletes == [] and p.status == "incomplete" and p.withheld == {name(9): "kh1a"}


def test_kh2_sixty_percent_deferred_then_confirmed_only_by_a_later_full_run():
    listing = {name(i): Listed(f'"e{i}"') for i in range(10)}
    items = {name(i): {"key": "course-1", "sha256": "x", "etag": f'"e{i}"'} for i in range(10)}
    desired = {name(i): want(sha="x") for i in range(4)}
    first = run_plan(desired, listing, items)
    assert first.deletes == [] and first.comparison == "kh2"
    assert first.deferred == {name(i): {"since": NOW, "rule": "kh2"} for i in range(4, 10)}
    for later in (Run("2026-11-06T10:00:00Z", 1, "full"), Run("2026-11-06T10:00:00Z", 0, "partial"),
                  Run("2026-11-05T09:00:00Z", 0, "full")):
        again = plan(desired, listing, items, first.deferred, FULL + [later], invalid_inventories=False,
                     present_keys={"course-1"}, now="2026-11-06T11:00:00Z")
        assert again.deletes == [] and again.deferred == first.deferred  # `since` stays
    confirmed = plan(desired, listing, items, first.deferred, FULL + [Run("2026-11-06T10:00:00Z", 0, "full")],
                     invalid_inventories=False, present_keys={"course-1"}, now="2026-11-06T11:00:00Z")
    assert sorted(d.name for d in confirmed.deletes) == [name(i) for i in range(4, 10)] and confirmed.deferred == {}


def test_kh2_needs_at_least_three():
    listing = {name(i): Listed(f'"e{i}"') for i in range(3)}
    p = run_plan({name(0): want()}, listing)
    assert len(p.deletes) == 2


@pytest.mark.parametrize("present", [set(), {"course-1"}])
def test_kh3_vanished_or_empty_inventory_with_remembered_items_deferred(present):
    listing = {name(i): Listed(f'"e{i}"') for i in range(6)}
    items = {name(i): {"key": "course-2" if i < 1 else "course-1", "sha256": "x", "etag": f'"e{i}"'} for i in range(6)}
    desired = {name(i): want(sha="x") for i in range(1, 6)}
    p = run_plan(desired, listing, items, present=present)
    assert p.deletes == [] and p.withheld == {name(0): "kh3"} and p.deferred[name(0)]["rule"] == "kh3"


def test_kh3_empty_target_set_with_a_non_empty_calendar_defers_everything():
    p = run_plan({}, {name(1): Listed('"e"'), "foreign.ics": Listed('"f"')})
    assert p.deletes == [] and p.withheld == {name(1): "kh3", "foreign.ics": "kh3"}


def test_deferred_entry_disappears_when_the_name_is_a_target_again():
    listing = {name(i): Listed(f'"e{i}"') for i in range(10)}
    items = {name(i): {"key": "course-1", "sha256": "x", "etag": f'"e{i}"'} for i in range(10)}
    deferred = {name(i): {"since": "2026-11-01T00:00:00Z", "rule": "kh2"} for i in range(4, 10)}
    p = run_plan({name(i): want(sha="x") for i in range(10)}, listing, items, deferred)
    assert p.deferred == {} and p.deletes == [] and p.unchanged == 10


# Systematic sweep: invariants over random situations (fixed seed, reproducible)

@pytest.mark.parametrize("seed", range(40))
def test_invariants_over_random_situations(seed):
    rng = random.Random(seed)
    for _ in range(100):
        names = [name(i) for i in range(rng.randint(0, 12))] + ["foreign.ics", "sub/"][:rng.randint(0, 2)]
        listing = {}
        for n in names:
            if rng.random() < 0.7:
                listing[n] = Listed(rng.choice(['"a"', '"b"', None]), collection=n.endswith("/"))
        desired = {n: want(rng.choice(["course-1", "course-2"]), rng.choice(["s1", "s2"]))
                   for n in names if OWN_NAME.fullmatch(n) and rng.random() < 0.5}
        items = {n: {"key": rng.choice(["course-1", "course-2"]), "sha256": rng.choice(["s1", "s2"]),
                     "etag": rng.choice(['"a"', '"b"', None])} for n in names if OWN_NAME.fullmatch(n) and rng.random() < 0.5}
        deferred = {n: {"since": rng.choice(["2026-11-01T00:00:00Z", "2026-11-06T00:00:00Z"]), "rule": "kh2"}
                    for n in names if rng.random() < 0.2}
        runs = rng.choice([[], [Run("2026-11-02T00:00:00Z", 0, "partial")], [Run("2026-11-02T00:00:00Z", 0, "full")],
                           [Run("2026-11-02T00:00:00Z", 0, "full"), Run("2026-11-07T00:00:00Z", 0, "full")]])
        invalid = rng.random() < 0.2
        present = {d.key for d in desired.values()} - ({"course-2"} if rng.random() < 0.3 else set())
        p = plan(desired, listing, items, deferred, runs, invalid_inventories=invalid, present_keys=present, now=NOW)
        full = any(r.exit_code == 0 and r.scope == "full" for r in runs)
        for put in p.puts:
            assert put.name in desired and not (put.name in listing and listing[put.name].collection)
            assert (put.if_match is None) == (put.name not in listing)
            if put.if_match is not None:
                assert put.if_match == listing[put.name].etag
        for d in p.deletes:
            assert d.name in listing and d.name not in desired and not listing[d.name].collection
            assert listing[d.name].etag is not None and d.if_match == listing[d.name].etag
        if not full or invalid:
            assert p.deletes == []
        if not desired and listing:
            assert all(d.name in deferred and full for d in p.deletes)
        own = [d for d in p.deletes if d.own]
        own_listed = [n for n in listing if (OWN_NAME.fullmatch(n) or n in items) and not listing[n].collection]
        candidates = [n for n, e in listing.items() if n not in desired and not e.collection and e.etag
                      and (OWN_NAME.fullmatch(n) or n in items)]
        if len(candidates) >= 3 and 2 * len(candidates) >= len(own_listed):
            confirmed = {n for n, e in deferred.items()
                         if any(r.exit_code == 0 and r.scope == "full" and r.time > e["since"] for r in runs)}
            assert {d.name for d in own} <= confirmed
        assert not set(p.deferred) & set(desired)
        assert not {d.name for d in p.deletes} & set(p.deferred)
        handled = {put.name for put in p.puts} | set(p.adopt) | set(p.without_etag)
        assert set(desired) - {n for n in desired if n in listing and listing[n].etag and n not in handled} <= handled


# Plan deletion §6 (D289; DEL18): stores the sync removed on purpose

def _retired_case():
    listing = {name(i): Listed(f'"e{i}"') for i in range(6)}
    items = {name(i): {"key": "course-2" if i < 4 else "course-1", "sha256": "x", "etag": f'"e{i}"'} for i in range(6)}
    desired = {name(i): want(sha="x") for i in range(4, 6)}
    return desired, listing, items


def test_retired_store_deletes_without_kh3_and_outside_kh2_del18():
    desired, listing, items = _retired_case()
    p = plan(desired, listing, items, {}, FULL, invalid_inventories=False, present_keys={"course-1"}, now=NOW,
             retired={"course-2"})
    assert sorted(d.name for d in p.deletes) == [name(i) for i in range(4)] and p.withheld == {}
    assert all(d.if_match == f'"e{i}"' for i, d in enumerate(sorted(p.deletes, key=lambda d: d.name)))


def test_retired_store_needs_a_complete_run_kh0_del18():
    desired, listing, items = _retired_case()
    p = plan(desired, listing, items, {}, [], invalid_inventories=False, present_keys={"course-1"}, now=NOW,
             retired={"course-2"})
    assert p.deletes == [] and set(p.withheld.values()) == {"kh0"}


def test_lost_store_without_entry_stays_kh3_del18():
    desired, listing, items = _retired_case()
    p = plan(desired, listing, items, {}, FULL, invalid_inventories=False, present_keys={"course-1"}, now=NOW)
    assert p.deletes == [] and set(p.withheld.values()) == {"kh3"}


def test_retired_store_that_is_present_again_is_no_retirement_del18():
    desired, listing, items = _retired_case()
    p = plan(desired, listing, items, {}, FULL, invalid_inventories=False, present_keys={"course-1", "course-2"},
             now=NOW, retired={"course-2"})
    assert p.withheld and set(p.withheld.values()) <= {"kh2"}  # 4 of 6 own deletions: the mass guard holds
