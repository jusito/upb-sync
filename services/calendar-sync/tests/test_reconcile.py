"""CS6 plan part (plan calendar-sync §6.2; D98, D105) and CC4, CC5, CC8, CC11 (plan calendar-confirmation §4.2;
D326, D327): the pure reconciliation plan.

Table tests for every row of calendar-sync §6.2 and of D1–D8, then a seeded random sweep over thousands of
situations that checks the invariants no plan may break: no unconditional write, no DELETE of a target, and an own
resource is deleted only when a tombstone or an unrepresentable event releases it (D1, D1t, D3) or its store went
on purpose (D2). Exit codes and `runs` play no part any more.
"""

import random

import pytest

from upb_sync_calendar_sync.reconcile import Delete, Desired, Listed, Put, plan, tombstone_names, OWN_NAME


def name(i):
    return f"{i:032x}.ics"


def want(key="course-1", sha="s1"):
    return Desired(key, b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", sha)


def run_plan(desired=None, listing=None, items=None, **kw):
    desired = desired or {}
    kw.setdefault("existing", {d.key for d in desired.values()})
    return plan(desired, listing or {}, items or {}, **kw)


# calendar-sync §6.2, one test per row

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


def test_remembered_but_neither_target_nor_in_calendar_dropped_from_the_state():
    p = run_plan({}, {}, {name(9): {"key": "course-1", "sha256": "x", "etag": '"e"'}})
    assert p.drop == [name(9)] and p.puts == p.deletes == []


def test_child_without_etag_and_collections_never_written_or_deleted():
    listing = {name(1): Listed(None), name(2): Listed(None), "sub/": Listed('"c"', collection=True)}
    p = run_plan({name(1): want()}, listing, released={name(2)})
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


# D1–D8 (plan calendar-confirmation §4.2), positive and negative

def test_tombstone_names_d1_only_for_a_valid_store_without_the_id_d5():
    def n(key, i):
        return f"{key}/{i}"
    tombstones = {"course-1": {"panda:event:1": {}, "panda:event:2": {}}, "course-2": {"panda:event:3": {}},
                  "course-3": {"panda:event:4": {}}}
    stores = {"course-1": {"panda:event:2"}, "course-3": set()}  # course-2 missing or invalid
    assert tombstone_names(tombstones, stores, lambda key, i: {n(key, i)}) == {"course-1/panda:event:1",
                                                                              "course-3/panda:event:4"}


def test_tombstone_releases_every_name_of_the_event_ct5():
    """CT5 (plan calendar-tweaks §3.3, D1): a tombstone releases all possible names of its event."""
    tombstones = {"general-WS2026-27": {"uni-web:WS2026-27:lecture-period": {}}}
    names = tombstone_names(tombstones, {"general-WS2026-27": set()}, lambda key, i: {f"{i}/n", f"{i}/b", f"{i}/e"})
    assert names == {"uni-web:WS2026-27:lecture-period/" + x for x in "nbe"}


@pytest.mark.parametrize("remembered", [True, False])
def test_d1_released_own_resource_deleted_with_if_match_with_or_without_service_state(remembered):
    items = {name(9): {"key": "course-1", "sha256": "x", "etag": '"e9"'}} if remembered else {}
    p = run_plan({name(1): want()}, {name(1): Listed('"e1"'), name(9): Listed('"e9"')}, items, released={name(9)})
    assert p.deletes == [Delete(name(9), '"e9"', True)] and p.orphaned == [] and len(p.puts) == 1


def test_d1_released_but_not_listed_nothing():
    p = run_plan({name(1): want()}, {name(1): Listed('"e1"')}, released={name(9)})
    assert p.deletes == [] and p.orphaned == []


def test_released_target_is_never_deleted():
    p = run_plan({name(1): want()}, {name(1): Listed('"e1"')}, released={name(1)})
    assert p.deletes == [] and len(p.puts) == 1


def test_d2_missing_store_in_retired_stores_deletes_what_the_service_state_assigns_it():
    items = {name(i): {"key": "course-2" if i < 4 else "course-1", "sha256": "x", "etag": f'"e{i}"'} for i in range(6)}
    listing = {name(i): Listed(f'"e{i}"') for i in range(6)}
    desired = {name(i): want(sha="x") for i in range(4, 6)}
    p = run_plan(desired, listing, items, retired={"course-2"}, existing={"course-1"})
    assert [(d.name, d.if_match) for d in p.deletes] == [(name(i), f'"e{i}"') for i in range(4)]
    p = run_plan(desired, listing, items, retired={"course-2"}, existing={"course-1", "course-2"})
    assert p.deletes == [] and p.orphaned == [name(i) for i in range(4)]  # present again: no retirement


def test_d2_without_service_state_nothing_d8():
    listing = {name(i): Listed(f'"e{i}"') for i in range(3)}
    p = run_plan({}, listing, {}, retired={"course-2"}, existing=set())
    assert p.deletes == [] and p.orphaned == [name(i) for i in range(3)]


@pytest.mark.parametrize("incomplete", [False, True])
def test_d4_foreign_resource_deleted_in_every_round(incomplete):
    p = run_plan({name(1): want()}, {name(1): Listed('"e1"'), "foreign.ics": Listed('"f"')}, incomplete=incomplete)
    assert p.deletes == [Delete("foreign.ics", '"f"', False)]


def test_d6_invalid_store_puts_of_the_others_no_delete_for_its_resources_round_incomplete():
    items = {name(9): {"key": "course-2", "sha256": "x", "etag": '"e9"'}}
    p = run_plan({name(1): want()}, {name(9): Listed('"e9"')}, items, existing={"course-1", "course-2"},
                 invalid={"course-2"}, incomplete=True)
    assert len(p.puts) == 1 and p.deletes == [] and p.status == "incomplete" and p.orphaned == []


@pytest.mark.parametrize("case", ["missing_store", "rebuilt", "lost_service_state", "before_update"])
def test_d8_every_other_own_resource_stays_and_counts_as_orphaned(case):
    """Store missing without retired_stores, partly rebuilt, service state lost, removed before the update: no
    tombstone, no DELETE; the name is counted."""
    items = {name(9): {"key": "course-1", "sha256": "x", "etag": '"e9"'}} if case != "lost_service_state" else {}
    existing = set() if case == "missing_store" else {"course-1"}
    p = run_plan({name(1): want()} if case != "missing_store" else {}, {name(9): Listed('"e9"')}, items,
                 existing=existing)
    assert p.deletes == [] and p.orphaned == [name(9)] and p.status == "complete"


# CC5: scenario 3 — B loses 6 of 10 with 6 tombstones; A keeps its resources; no mass guard any more

def test_scenario_3_six_tombstones_six_deletes_and_no_mass_guard():
    a = {name(i): want("course-1", f"a{i}") for i in range(10)}
    b = {name(100 + i): want("course-2", f"b{i}") for i in range(4)}
    listing = {n: Listed(f'"{n}"') for n in [*a, *b, *(name(100 + i) for i in range(4, 10))]}
    items = {n: {"key": d.key, "sha256": d.sha256, "etag": f'"{n}"'} for n, d in {**a, **b}.items()}
    released = {name(100 + i) for i in range(4, 10)}
    p = run_plan({**a, **b}, listing, items, released=released)
    assert sorted(d.name for d in p.deletes) == sorted(released) and p.status == "complete" and p.unchanged == 14
    assert all(d.own and d.if_match == f'"{d.name}"' for d in p.deletes)


# Systematic sweep: invariants over random situations (fixed seed, reproducible)

@pytest.mark.parametrize("seed", range(40))
def test_invariants_over_random_situations(seed):
    rng = random.Random(seed)
    keys = ["course-1", "course-2", "course-3"]
    for _ in range(100):
        names = [name(i) for i in range(rng.randint(0, 12))] + ["foreign.ics", "sub/"][:rng.randint(0, 2)]
        listing = {}
        for n in names:
            if rng.random() < 0.7:
                listing[n] = Listed(rng.choice(['"a"', '"b"', None]), collection=n.endswith("/"))
        desired = {n: want(rng.choice(keys), rng.choice(["s1", "s2"]))
                   for n in names if OWN_NAME.fullmatch(n) and rng.random() < 0.5}
        items = {n: {"key": rng.choice(keys), "sha256": rng.choice(["s1", "s2"]),
                     "etag": rng.choice(['"a"', '"b"', None])} for n in names if OWN_NAME.fullmatch(n) and rng.random() < 0.5}
        released = {n for n in names if OWN_NAME.fullmatch(n) and n not in desired and rng.random() < 0.3}
        retired = {k for k in keys if rng.random() < 0.3}
        existing = {d.key for d in desired.values()} | {k for k in keys if rng.random() < 0.3}
        invalid = {k for k in existing if rng.random() < 0.2}
        p = plan(desired, listing, items, released=released, retired=retired, existing=existing, invalid=invalid,
                 incomplete=bool(invalid))
        for put in p.puts:
            assert put.name in desired and not (put.name in listing and listing[put.name].collection)
            assert (put.if_match is None) == (put.name not in listing)
            if put.if_match is not None:
                assert put.if_match == listing[put.name].etag
        for d in p.deletes:
            assert d.name in listing and d.name not in desired and not listing[d.name].collection
            assert listing[d.name].etag is not None and d.if_match == listing[d.name].etag
            if d.own:  # D1/D1t/D3 or D2, never anything else
                assert d.name in released or (d.name in items and items[d.name]["key"] in retired - existing)
            else:
                assert not OWN_NAME.fullmatch(d.name)
        deleted = {d.name for d in p.deletes}
        for n, e in listing.items():
            if OWN_NAME.fullmatch(n) and not e.collection and e.etag and n not in desired and n not in deleted:
                assert (n in p.orphaned) != (items.get(n, {}).get("key") in invalid)
        assert p.status == ("incomplete" if invalid else "complete")
        handled = {put.name for put in p.puts} | set(p.adopt) | set(p.without_etag)
        assert set(desired) - {n for n in desired if n in listing and listing[n].etag and n not in handled} <= handled


def test_user_changed_reminder_kept_until_our_content_changes_ct12():
    """CT12 (plan calendar-tweaks §6.3; D345): a reminder the user changed is a foreign ETag with our hash unchanged."""
    items = {name(1): {"key": "general-WS2026-27", "sha256": "s1", "etag": '"ours"'}}
    p = run_plan({name(1): want("general-WS2026-27", "s1")}, {name(1): Listed('"snoozed"')}, items,
                 keep_user_changes=True)
    assert p.puts == [] and p.kept_by_user == [name(1)]
    p = run_plan({name(1): want("general-WS2026-27", "s2")}, {name(1): Listed('"snoozed"')}, items,
                 keep_user_changes=True)
    assert [(x.name, x.if_match) for x in p.puts] == [(name(1), '"snoozed"')]


# KC1 (plan keep-checkmarks, D592): the task list reads the server's version before it overwrites a changed one

OPEN = b"BEGIN:VCALENDAR\r\nSTATUS:NEEDS-ACTION\r\nEND:VCALENDAR\r\n"


@pytest.mark.parametrize("remembered, keep, body, expected", [
    ({"key": "k", "sha256": "old", "etag": '"ours"'}, True, OPEN, True),  # foreign ETag, our content changed
    ({"key": "k", "sha256": "old", "etag": '"e"'}, True, OPEN, False),  # ETag as we wrote it: no read
    ({"key": "k", "sha256": "old", "etag": None}, True, OPEN, True),  # no ETag remembered: cannot tell
    (None, True, OPEN, True),  # nothing remembered: cannot tell
    ({"key": "k", "sha256": "old", "etag": '"ours"'}, False, OPEN, False),  # the calendar never reads
    ({"key": "k", "sha256": "old", "etag": '"ours"'}, True, OPEN.replace(b"NEEDS-ACTION", b"COMPLETED"), False),
    ({"key": "k", "sha256": "old", "etag": '"ours"'}, True, OPEN.replace(b"NEEDS-ACTION", b"CANCELLED"), False),
])
def test_read_first_only_for_a_changed_foreign_version_of_an_open_task_kc1(remembered, keep, body, expected):
    items = {name(1): remembered} if remembered else {}
    p = run_plan({name(1): Desired("k", body, "s1")}, {name(1): Listed('"e"')}, items, keep_user_changes=keep)
    (put,) = p.puts
    assert put.read_first is expected


def test_create_and_unchanged_never_read_kc1():
    p = run_plan({name(1): Desired("k", OPEN, "s1")})
    assert [x.read_first for x in p.puts] == [False]


def test_stored_checkmark_is_applied_without_a_read_while_the_etag_is_ours_kc1():
    items = {name(1): {"key": "k", "sha256": "old", "etag": '"e"', "completed": "20261110T120000Z"}}
    p = run_plan({name(1): Desired("k", OPEN, "s1")}, {name(1): Listed('"e"')}, items, keep_user_changes=True)
    assert [(x.read_first, x.completed) for x in p.puts] == [(False, "20261110T120000Z")]
    p = run_plan({name(1): Desired("k", OPEN, "s1")}, {name(1): Listed('"user"')}, items, keep_user_changes=True)
    assert [(x.read_first, x.completed) for x in p.puts] == [(True, None)]  # the user changed it: read again


def test_unknown_server_version_is_not_taken_over_with_a_stored_checkmark_kc_r2():
    """KC-R2: our PUT gave no strong ETag; the listing ETag may already be the user's (ticked off again)."""
    items = {name(1): {"key": "k", "sha256": "s1", "etag": None, "completed": "20261110T120000Z"}}
    p = run_plan({name(1): Desired("k", OPEN, "s1")}, {name(1): Listed('"user"')}, items, keep_user_changes=True)
    assert p.puts == [] and p.adopt == {} and p.unchanged == 1  # nothing is taken over, nothing is sent
    p = run_plan({name(1): Desired("k", OPEN, "s2")}, {name(1): Listed('"user"')}, items, keep_user_changes=True)
    assert [(x.read_first, x.completed) for x in p.puts] == [(True, None)]  # the next change reads again


def test_unknown_etag_of_a_task_is_never_taken_over_checkmark_or_not_kc_r2_round_2():
    """KC-R2, round 2: also without a stored checkmark (an open PUT without an ETag, then the user ticks it off)."""
    items = {name(1): {"key": "k", "sha256": "s1", "etag": None}}
    p = run_plan({name(1): Desired("k", OPEN, "s1")}, {name(1): Listed('"user"')}, items, keep_user_changes=True)
    assert p.puts == [] and p.adopt == {} and p.unchanged == 1
    p = run_plan({name(1): Desired("k", OPEN, "s2")}, {name(1): Listed('"user"')}, items, keep_user_changes=True)
    assert [(x.read_first, x.completed) for x in p.puts] == [(True, None)]
    p = run_plan({name(1): Desired("k", OPEN, "s1")}, {name(1): Listed('"e"')}, items)  # the calendar takes it over
    assert p.adopt == {name(1): '"e"'}
