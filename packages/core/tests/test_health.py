"""Health rules H2, H3, M and the confirmation of deferred candidates (plan deletion §4.2; DEL11, DEL12)."""

import pytest

from upb_sync_core.health import decide

AREA = "panda:course:980011"


def files(*names):
    return frozenset(f"file:data/k/{n}" for n in names)


def run(*, baseline={"files": 8}, metrics={"files": 8}, local={"file": 8}, candidates=frozenset(),
        deferred=frozenset(), scope="full", mass_rule="mass"):
    return decide(AREA, baseline, metrics, local, candidates, deferred, scope, mass_rule=mass_rule)


def test_partial_scope_changes_nothing_del11():
    v = run(candidates=files("a"), deferred=files("b"), scope="partial")
    assert (v.execute, v.defer, v.drop, v.rule, v.set_baseline) == (frozenset(), frozenset(), frozenset(), None, False)


def test_without_baseline_first_run_deletes_nothing_and_sets_it_del11():
    v = run(baseline=None, candidates=files("a", "b"))
    assert v.execute == frozenset() and v.defer == frozenset() and v.rule == "first" and v.set_baseline


def test_small_deletion_executes_and_sets_baseline_del11():
    v = run(metrics={"files": 7}, candidates=files("a"))
    assert v.execute == files("a") and v.rule is None and v.set_baseline


@pytest.mark.parametrize("before, after, hit", [(6, 3, True), (5, 3, False), (4, 2, False), (10, 5, True),
                                                (10, 6, False), (3, 0, True), (1, 0, True), (0, 0, False)])
def test_h2_and_h3_bounds_del11(before, after, hit):
    v = run(baseline={"files": before}, metrics={"files": after}, local={"file": 100}, candidates=files("a"))
    if hit:
        assert v.rule == ("h3" if after == 0 else "h2") and v.defer == files("a") and v.execute == frozenset()
        assert (v.metric, v.value) == ("files", after) and not v.set_baseline
    else:
        assert v.rule is None and v.execute == files("a")


@pytest.mark.parametrize("count, local, hit", [(3, 6, True), (3, 7, False), (2, 4, False), (4, 8, True),
                                               (2, 2, False)])
def test_mass_bounds_del11(count, local, hit):
    v = run(local={"file": local}, candidates=files(*"abcdefgh"[:count]))
    assert (v.rule == "mass") is hit
    assert v.execute == (frozenset() if hit else files(*"abcdefgh"[:count]))


def test_mass_counts_each_kind_against_its_own_inventory_del11():
    candidates = files("a") | {"activity:1", "activity:2", "activity:3"}
    v = run(local={"file": 100, "activity": 5}, candidates=frozenset(candidates))
    assert v.rule == "mass" and v.defer == candidates


def test_window_rule_counts_courses_and_semesters_together_del11():
    v = decide("panda:course-list", {"courses": 6}, {"courses": 6}, {"unit": 6},
               frozenset({"course:1", "course:2", "semester:WS2024-25"}), frozenset(), "full", mass_rule="window")
    assert v.rule == "window" and len(v.defer) == 3
    v = decide("panda:course-list", {"courses": 6}, {"courses": 6}, {"unit": 7},
               frozenset({"course:1", "course:2", "semester:WS2024-25"}), frozenset(), "full", mass_rule="window")
    assert v.rule is None and len(v.execute) == 3


def test_order_of_rules_h3_before_h2_before_mass_del11():
    v = run(baseline={"files": 8, "sections": 4}, metrics={"files": 2, "sections": 0}, local={"file": 3},
            candidates=files("a", "b", "c"))
    assert (v.rule, v.metric) == ("h3", "sections")
    v = run(baseline={"files": 8}, metrics={"files": 2}, local={"file": 3}, candidates=files("a", "b", "c"))
    assert v.rule == "h2"


def test_confirmation_executes_deferred_even_when_rules_still_hit_del12():
    v = run(metrics={"files": 3}, local={"file": 8}, candidates=files(*"abcde"), deferred=files(*"abcde"))
    assert v.execute == files(*"abcde") and v.confirmed == files(*"abcde") and v.defer == frozenset()
    assert v.set_baseline


def test_changing_candidates_with_equal_count_are_checked_again_ds_r1_del12():
    v1 = run(candidates=files(*"abcde"))
    assert v1.rule == "mass" and v1.defer == files(*"abcde")
    v2 = run(candidates=files(*"fghij"), deferred=v1.defer)
    assert v2.execute == frozenset() and v2.defer == files(*"fghij") and v2.drop == files(*"abcde")
    v3 = run(candidates=files(*"fghij"), deferred=v2.defer)
    assert v3.execute == files(*"fghij") and v3.defer == frozenset()


def test_partial_overlap_confirms_the_overlap_and_checks_the_rest_del12():
    v = run(local={"file": 6}, candidates=files(*"cdefgh"), deferred=files(*"abcde"))
    assert v.confirmed == files(*"cde") and v.execute == files(*"cde")
    assert v.defer == files("f", "g", "h") and v.drop == files("a", "b") and v.rule == "mass"


def test_partial_overlap_fresh_released_when_small_del12():
    v = run(local={"file": 100}, candidates=files(*"cdefg"), deferred=files(*"abcde"))
    assert v.execute == files(*"cdefg") and v.defer == frozenset() and v.drop == files("a", "b")


def test_recovered_inventory_drops_the_deferral_without_deleting_del12():
    v = run(candidates=frozenset(), deferred=files(*"abcde"))
    assert v.execute == frozenset() and v.drop == files(*"abcde") and v.set_baseline
