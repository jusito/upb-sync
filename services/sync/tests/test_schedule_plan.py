"""SCH5–SCH7 and the pure part of SCH8 (plan scheduler §4.3, §5.1; D192–D194): planning, classes, streak, halt.

The functions are pure; the tests run sequences over days with a fake clock. `simulate` models the loop of the
service exactly as `upb_sync.scheduler` uses the functions: plan, wait until due, reserve, run, apply the result.
"""

import copy
import random
from datetime import UTC, datetime, timedelta

import pytest

from upb_sync import schedule_plan as plan
from upb_sync.schedule_plan import (HOLD, LOGIN_BACKOFF, UNKNOWN_BACKOFF, apply_backoff, apply_result, classify,
                                    first_due, next_due, note_login, reference, reserve)
from upb_sync_core.schedule import parse
from upb_sync_core.storage import state as stored

H = timedelta(hours=1)
BASE = datetime(2026, 11, 9, 0, 0, tzinfo=UTC)  # Monday 01:00 Europe/Berlin
HOURLY = parse("0 * * * *")
CODES = {"ok": 0, "error": 1, "login_refused": 3, "run_not_startable": 4, "run_crashed": -9, "aborted": 143}


def at(hours: float) -> datetime:
    return BASE + timedelta(hours=hours)


def text(time: datetime) -> str:
    return plan.to_text(time)


def run_once(st, now, slot, outcome, duration=timedelta(minutes=5), *, manual=False, login=None):
    """Reserve and apply one confirmed result; returns the new state."""
    refusal, reserved, seq = reserve(st, now, slot, manual=manual)
    assert refusal is None and reserved is not None
    stored.check_scheduler_state(reserved)
    result, stale = apply_result(reserved, seq, outcome, CODES[outcome], now, slot, now + duration, manual=manual,
                                 login=login)
    assert not stale
    stored.check_scheduler_state(result)
    return result


def simulate(expression, start, outcome_of, *, days, duration=timedelta(minutes=5), st=None):
    """The service loop with a fake clock: returns (start times of the runs, final state)."""
    schedule = parse(expression) if isinstance(expression, str) else expression
    now, runs, end = start, [], start + timedelta(days=days)
    p = first_due(st, schedule, now)
    while p.due is not None and p.due <= end:
        now = max(now, p.due)
        refusal, reserved, seq = reserve(st, now, p.slot)
        if refusal == "halted":
            break
        if refusal == "login_blocked":
            p = apply_backoff(st, schedule, p)
            continue
        outcome = outcome_of(len(runs))
        finish = now + duration
        st, stale = apply_result(reserved, seq, outcome, CODES[outcome], now, p.slot, finish)
        assert not stale
        stored.check_scheduler_state(st)
        runs.append(now)
        now = finish
        if st["halted"]:
            break
        p = next_due(st, schedule, now)
    return runs, st


# classify (SCH7)

@pytest.mark.parametrize("code, forwarded, outcome", [
    (-9, False, "run_crashed"), (-15, False, "run_crashed"), (0, False, "ok"), (1, False, "error"), (2, False, "ok"),
    (3, False, "login_refused"), (4, False, "run_not_startable"), (5, False, "run_crashed"),
    (127, False, "run_crashed"), (130, False, "aborted"), (137, False, "run_crashed"), (143, False, "aborted"),
    (255, False, "run_crashed"), (0, True, "aborted"), (3, True, "aborted"), (-15, True, "aborted"),
    (143, True, "aborted"),
])
def test_classify(code, forwarded, outcome):
    assert classify(code, forwarded) == outcome


def test_hold_and_backoff():
    assert UNKNOWN_BACKOFF == 3 * H  # D470
    assert HOLD == {"login_refused": 72 * H, "run_not_startable": 24 * H, "run_crashed": 24 * H}
    assert LOGIN_BACKOFF == 12 * H
    assert set(HOLD) == set(stored.CRITICAL)


# SCH5 planning

def test_without_state_a_run_right_away():
    p = first_due(None, HOURLY, at(0.5))
    assert (p.due, p.slot, p.reason) == (at(0.5), at(0.5), "first_start")


def test_catch_up_once_after_three_weeks():
    st = run_once(None, at(0), at(0), "ok")
    weekly = parse("0 3 * * 0")
    p = first_due(st, weekly, at(24 * 21))
    assert (p.due, p.slot, p.reason) == (at(24 * 21), at(24 * 21), "catch_up")
    st = run_once(st, p.due, p.slot, "ok")
    later = first_due(st, weekly, at(24 * 21) + 10 * H)
    assert later.reason == "slot" and later.due > at(24 * 21)


def test_without_slot_since_the_reference_the_next_slot():
    st = run_once(None, at(0), at(0), "ok")
    p = first_due(st, HOURLY, at(0.5))
    assert (p.due, p.slot, p.reason) == (at(1), at(1), "slot")
    assert first_due(st, HOURLY, at(0.5) - 2 * H).due == at(1)  # the clock jumped back: still the same slot


def test_a_run_over_two_slots_skips_both():
    st = run_once(None, at(1), at(1), "ok", duration=timedelta(hours=2, minutes=10))
    p = next_due(st, HOURLY, at(3) + timedelta(minutes=10))
    assert (p.due, p.reason, p.skipped_active) == (at(4), "slot", 2)


def test_clock_jumps_forward_five_hours_one_run():
    st = run_once(None, at(0), at(0), "ok")
    p = first_due(st, HOURLY, at(0.5))
    assert p.due == at(1)
    now = at(6)  # the wall clock jumped while waiting
    st = run_once(st, now, p.slot, "ok")
    p = next_due(st, HOURLY, now + timedelta(minutes=5))
    assert p.due == at(7) and p.skipped_active == 5


def test_clock_back_during_a_run_never_repeats_the_slot_sch_r3():
    st = run_once(None, at(0), at(0), "ok")
    slot = at(3)
    refusal, reserved, seq = reserve(st, slot, slot)
    st, _ = apply_result(reserved, seq, "ok", 0, slot, slot, slot - timedelta(minutes=20))  # end 02:40
    assert reference(st["last_run"]) == slot
    assert next_due(st, HOURLY, slot - timedelta(minutes=20)).due == at(4)
    assert first_due(st, HOURLY, slot - timedelta(minutes=20)).due == at(4)  # restart with this state


def test_changed_expression_on_restart_uses_the_new_one():
    st = run_once(None, at(0), at(0), "ok")
    assert first_due(st, parse("30 * * * *"), at(0.2)).due == at(0.5)
    assert first_due(st, parse("30 * * * *"), at(0.7)).reason == "catch_up"


def test_unfinished_last_run_refers_to_slot_and_start():
    refusal, reserved, seq = reserve(None, at(2) + timedelta(minutes=1), at(2))
    assert reference(reserved["last_run"]) == at(2) + timedelta(minutes=1)
    p = first_due(reserved, HOURLY, at(2.5))
    assert p.due == at(6)  # the block of the unknown run (3 h, D470), then a slot; never the slot again


def test_invariant_every_slot_later_than_the_previous_over_random_clocks():
    rng = random.Random(7)
    for _ in range(40):
        st, now, previous = None, at(rng.uniform(0, 100)), None
        schedule = parse(rng.choice(["0 * * * *", "17 */2 * * *", "0 3 * * *"]))
        for _ in range(30):
            p = first_due(st, schedule, now) if rng.random() < 0.3 else (
                next_due(st, schedule, now) if st and st["last_run"] else first_due(st, schedule, now))
            now = max(now, p.due) + timedelta(minutes=rng.choice([0, 0, 1, 30]))
            now += timedelta(hours=rng.choice([0, 0, 0, -3, -1, 2, 7]))  # wall clock jumps
            refusal, reserved, seq = reserve(st, now, p.slot)
            if refusal is not None:
                st, now = st, now + timedelta(minutes=rng.choice([10, 60, 600]))
                continue
            if previous is not None:
                assert p.slot > previous
            previous = p.slot
            end = now + timedelta(minutes=rng.choice([1, 50, 130]), hours=rng.choice([0, 0, -2]))
            outcome = rng.choice(["ok", "error", "ok"])
            st, _ = apply_result(reserved, seq, outcome, CODES[outcome], now, p.slot, end)
            stored.check_scheduler_state(st)
            now = end


# SCH6 refused login

def test_hourly_refusals_run_every_12_hours_and_halt_after_the_seventh():
    runs, st = simulate("0 * * * *", at(0) - timedelta(seconds=1), lambda n: "login_refused", days=10,
                        st=run_once(None, at(-1), at(-1), "ok"))
    assert [(r - at(0)) / H for r in runs] == [0, 12, 24, 36, 48, 60, 72]
    assert st["halted"] == {"outcome": "login_refused", "since": text(at(72) + timedelta(minutes=5))}
    assert st["streak"] == {"outcome": "login_refused", "first": text(at(0)), "last": text(at(72)), "runs": 7}


@pytest.mark.parametrize("expression", ["0 * * * *", "17 */2 * * *", "0 3 * * *", "0 3 * * 0", "0 9-17 * * 1-5"])
def test_at_most_three_refusals_in_any_24_hours(expression):
    rng = random.Random(expression)
    for _ in range(12):
        start = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=rng.randrange(365 * 24 * 60))
        runs, _ = simulate(expression, start, lambda n: "login_refused", days=12,
                           duration=timedelta(minutes=rng.choice([1, 5, 90])))
        for first in runs:
            assert sum(first <= r < first + 24 * H for r in runs) <= 3, (expression, start)


def test_daily_halts_at_the_fourth_and_one_later_across_summer_time():
    daily = "0 3 * * *"
    runs, st = simulate(daily, datetime(2026, 11, 9, 1, 59, tzinfo=UTC), lambda n: "login_refused", days=10,
                        st=run_once(None, datetime(2026, 11, 8, 2, tzinfo=UTC), datetime(2026, 11, 8, 2, tzinfo=UTC), "ok"))
    assert len(runs) == 4 and st["halted"]["outcome"] == "login_refused"
    start = datetime(2027, 3, 26, 1, 59, tzinfo=UTC)  # 28 March 2027: summer time, one hour less in between
    runs, st = simulate(daily, start, lambda n: "login_refused", days=10,
                        st=run_once(None, start - 24 * H, start - 24 * H, "ok"))
    assert len(runs) == 5 and st["halted"] is not None


def test_weekly_halts_at_the_second():
    runs, st = simulate("0 3 * * 0", at(0), lambda n: "login_refused", days=30)
    assert len(runs) == 2 and st["halted"]["outcome"] == "login_refused"


def test_refused_then_error_then_refused_starts_a_new_streak_and_lifts_the_block():
    st = run_once(None, at(0), at(0), "login_refused")
    assert st["login_not_before"] == text(at(12))
    st = run_once(st, at(12), at(12), "error")
    assert st["streak"] is None and st["login_not_before"] is None
    st = run_once(st, at(13), at(13), "login_refused")
    assert st["streak"] == {"outcome": "login_refused", "first": text(at(13)), "last": text(at(13)), "runs": 1}


def test_refused_then_aborted_then_refused_keeps_streak_and_a_3_hour_block():
    st = run_once(None, at(0), at(0), "login_refused")
    st = run_once(st, at(12), at(12), "aborted")
    assert st["streak"]["runs"] == 1 and st["login_not_before"] == text(at(15))  # D470: no login known
    st = run_once(st, at(24), at(24), "login_refused")
    assert st["streak"]["runs"] == 2 and st["streak"]["first"] == text(at(0))


def test_refused_then_crashed_keeps_a_3_hour_block():
    st = run_once(None, at(0), at(0), "login_refused")
    st = run_once(st, at(12), at(12), "run_crashed")
    assert st["login_not_before"] == text(at(15))
    assert st["streak"]["outcome"] == "run_crashed"


def test_catch_up_within_the_block_waits_for_its_end_and_counts_backoff():
    st = run_once(None, at(0), at(0), "login_refused")
    p = first_due(st, HOURLY, at(5.5))  # restart within the block
    assert (p.due, p.reason) == (at(12), "login_backoff")
    p = next_due(st, HOURLY, at(0) + timedelta(minutes=5))
    assert (p.due, p.reason, p.skipped_backoff) == (at(12), "login_backoff", 11)


@pytest.mark.parametrize("outcome, hold", [("run_not_startable", 24), ("run_crashed", 24), ("login_refused", 72)])
def test_hold_per_class(outcome, hold):
    runs, st = simulate("0 * * * *", at(0), lambda n: outcome, days=5)
    assert st["halted"]["outcome"] == outcome
    assert (runs[-1] - runs[0]) / H == hold
    assert st["streak"]["runs"] == len(runs) >= 2


def test_pre_run_changes_only_last_run_numbers_and_block():
    before = run_once(None, at(0), at(0), "run_crashed")
    refusal, reserved, seq = reserve(before, at(13), at(13))
    assert seq == before["next_seq"] and reserved["next_seq"] == seq + 1
    assert reserved["last_run"] == {"seq": seq, "start": text(at(13)), "slot": text(at(13)), "end": None,
                                    "exit_code": None, "outcome": None}
    assert reserved["login_not_before"] == text(at(16))  # D470: 3 h while the login is unknown
    assert {k: v for k, v in reserved.items() if k not in ("last_run", "next_seq", "login_not_before")} == {
        k: v for k, v in before.items() if k not in ("last_run", "next_seq", "login_not_before")}


def test_reserve_refuses_on_halt_and_block():
    st = run_once(None, at(0), at(0), "login_refused")
    assert reserve(st, at(11), at(11)) == ("login_blocked", None, None)
    halted = {**st, "halted": {"outcome": "run_crashed", "since": text(at(1))}}
    assert reserve(halted, at(30), at(30)) == ("halted", None, None)
    refusal, reserved, seq = reserve(st, at(11), None, manual=True, force=True)
    assert refusal == "login_blocked" and reserved["last_run"] == st["last_run"] and seq == st["next_seq"]


# SCH7 further classes

def test_change_of_class_starts_a_new_streak_and_ok_ends_every_streak():
    st = run_once(None, at(0), at(0), "run_not_startable")
    st = run_once(st, at(1), at(1), "login_refused")
    assert st["streak"]["outcome"] == "login_refused" and st["streak"]["runs"] == 1
    for outcome in ("ok",):
        assert run_once(st, at(13), at(13), outcome)["streak"] is None
    two = run_once(st, at(13), at(13), "ok")
    assert two["streak"] is None and two["login_not_before"] is None


@pytest.mark.parametrize("expression", ["0 * * * *", "0 3 * * 0"])
def test_element_skipped_exit_1_never_halts_d234(expression):
    runs, st = simulate(expression, at(0), lambda n: "error", days=30)
    assert len(runs) >= 4 and st["halted"] is None and st["streak"] is None and st["login_not_before"] is None


# SCH8 pure part: unknown results, numbers, stale results, every written state valid

def test_two_kills_72_hours_apart_never_halt_d():
    refusal, st, seq = reserve(None, at(0), at(0))  # killed before the child: result unknown
    p = first_due(st, HOURLY, at(1))
    assert p.due >= at(3)
    refusal, st, seq = reserve(st, at(72), at(72))
    assert st["streak"] is None and st["halted"] is None


def test_unknown_then_a_refusal_72_hours_later_is_one_run_e():
    refusal, st, seq = reserve(None, at(0), at(0))
    st = run_once(st, at(72), at(72), "login_refused")
    assert st["streak"]["runs"] == 1 and st["halted"] is None


def test_refusal_unknown_refusal_72_hours_later_halts_f():
    st = run_once(None, at(0), at(0), "login_refused")
    refusal, st, seq = reserve(st, at(12), at(12))
    st = run_once(st, at(72), at(72), "login_refused")
    assert st["halted"]["outcome"] == "login_refused" and st["streak"]["runs"] == 2


def test_kill_after_exit_0_keeps_the_block_and_the_next_ok_lifts_it():
    refusal, st, seq = reserve(None, at(0), at(0))
    assert st["login_not_before"] == text(at(3))
    st = run_once(st, at(3), at(3), "ok")
    assert st["login_not_before"] is None


@pytest.mark.parametrize("seed", range(30))
def test_unknown_results_properties(seed):
    """§5.1 (1)–(3): a halt needs two confirmed runs of the class; streak and halt equal those without the unknown
    runs; the block is never shorter than without kills. With a wrong clock (jumps back)."""
    rng = random.Random(seed)
    with_kills = without = None
    now = at(0)
    confirmed = []
    for _ in range(40):
        now += timedelta(hours=rng.choice([1, 6, 12, 13, 30, -2]))
        if rng.random() < 0.3:
            refusal, reserved, seq = reserve(with_kills, now, now)
            if refusal is None:
                with_kills = reserved
            continue
        outcome = rng.choice(["login_refused", "login_refused", "run_crashed", "ok", "error", "aborted",
                              "run_not_startable"])
        for name in ("with_kills", "without"):
            st = with_kills if name == "with_kills" else without
            refusal, reserved, seq = reserve(st, now, now, manual=False)
            if refusal is not None:
                reserved, seq = reserve(st, now, now, manual=False, force=True)[1:]
            result, _ = apply_result(reserved, seq, outcome, CODES[outcome], now, now, now + H)
            stored.check_scheduler_state(result)
            if name == "with_kills":
                with_kills = result
            else:
                without = result
        confirmed.append(outcome)
        assert with_kills["streak"] == without["streak"]
        assert with_kills["halted"] == without["halted"]
        if without["login_not_before"] is not None:
            assert with_kills["login_not_before"] is not None
            assert with_kills["login_not_before"] >= without["login_not_before"]
        if with_kills["halted"]:
            assert with_kills["streak"]["runs"] >= 2
            break


@pytest.mark.parametrize("outcome", list(CODES))
@pytest.mark.parametrize("manual", [False, True])
def test_every_outcome_gives_a_valid_state_sch_r8(outcome, manual):
    before = run_once(None, at(0), at(0), "ok")
    refusal, reserved, seq = reserve(before, at(1), None if manual else at(1), manual=manual)
    stored.check_scheduler_state(reserved)
    result, stale = apply_result(reserved, seq, outcome, CODES[outcome], at(1), None if manual else at(1),
                                 at(1.1), manual=manual)
    assert not stale
    stored.check_scheduler_state(result)
    assert result["applied_seq"] == seq < result["next_seq"]
    if manual:
        assert result["last_run"] == before["last_run"]
    else:
        assert result["last_run"]["seq"] == seq and result["last_run"]["outcome"] == outcome


@pytest.mark.parametrize("older, newer", [("ok", "login_refused"), ("login_refused", "ok")])
def test_an_older_result_after_a_newer_one_is_stale(older, newer):
    st = run_once(None, at(0), at(0), "ok")
    _, a, seq_a = reserve(st, at(1), None, manual=True)
    _, b, seq_b = reserve(a, at(1), None, manual=True, force=True)
    newer_state, stale = apply_result(b, seq_b, newer, CODES[newer], at(1), None, at(2), manual=True)
    assert not stale
    result, stale = apply_result(newer_state, seq_a, older, CODES[older], at(1), None, at(3), manual=True)
    assert stale and result == newer_state
    stored.check_scheduler_state(result)


def test_a_number_from_another_state_is_stale_and_missing_creates_nothing():
    _, reserved, seq = reserve(None, at(0), at(0))
    _, fresh, fresh_seq = reserve(None, at(1), at(1))  # after --resume: a new state hands out 1 again
    result, stale = apply_result(fresh, fresh_seq + 1, "ok", 0, at(0), at(0), at(1))
    assert stale and result == fresh and result["applied_seq"] < result["next_seq"]
    assert apply_result(None, seq, "ok", 0, at(0), at(0), at(1)) == (None, True)


def test_states_are_not_shared_between_calls():
    st = run_once(None, at(0), at(0), "login_refused")
    copied = copy.deepcopy(st)
    reserve(st, at(12), at(12))
    apply_result(st, st["last_run"]["seq"] + 1, "ok", 0, at(12), at(12), at(13))
    assert st == copied


# D470: the block after an abort or crash follows the login state the child reported

@pytest.mark.parametrize("outcome", ["aborted", "run_crashed"])
@pytest.mark.parametrize("login, block", [("logged_in", None), (None, 3), ("refused", 12)])
def test_abort_or_crash_by_login_state(outcome, login, block):
    st = run_once(run_once(None, at(-24), at(-24), "ok"), at(0), at(0), outcome, login=login)
    assert st["login_not_before"] == (None if block is None else text(at(block)))
    stored.check_scheduler_state(st)


@pytest.mark.parametrize("login", [None, "logged_in", "refused"])
def test_exit_3_always_blocks_12_hours_and_ok_always_lifts(login):
    assert run_once(None, at(0), at(0), "login_refused", login=login)["login_not_before"] == text(at(12))
    assert run_once(None, at(0), at(0), "ok", login=login)["login_not_before"] is None


def test_live_case_ctrl_c_after_the_login_lifts_the_block():
    """A manual run logged in, read pages, Ctrl+C (exit 130): the next manual run is not blocked."""
    st = run_once(run_once(None, at(-24), at(-24), "ok"), at(0), None, "aborted", manual=True, login="logged_in")
    assert reserve(st, at(0.5), None, manual=True)[0] is None


def test_abort_after_login_keeps_the_streak_and_a_crash_counts():
    st = run_once(None, at(0), at(0), "run_crashed")
    st = run_once(st, at(3), at(3), "aborted", login="logged_in")
    assert st["streak"] == {"outcome": "run_crashed", "first": text(at(0)), "last": text(at(0)), "runs": 1}
    st = run_once(st, at(25), at(25), "run_crashed", login="logged_in")
    assert st["halted"]["outcome"] == "run_crashed" and st["login_not_before"] is None


def test_note_login_during_the_run():
    _, st, seq = reserve(None, at(0), at(0))
    assert st["login_not_before"] == text(at(3))
    st = note_login(st, seq, at(0), "logged_in")  # PANDA accepted
    assert st["login_not_before"] is None and st["applied_seq"] == 0 and st["last_run"]["end"] is None
    st = note_login(st, seq, at(0), None)  # PAUL attempt sent, answer open
    assert st["login_not_before"] == text(at(3))
    st = note_login(st, seq, at(0), "refused")
    assert st["login_not_before"] == text(at(12))
    stored.check_scheduler_state(st)
    result, stale = apply_result(st, seq, "login_refused", 3, at(0), at(0), at(0.1), login="refused")
    assert not stale and result["login_not_before"] == text(at(12))


def test_note_login_keeps_a_later_block_unless_logged_in():
    st = run_once(None, at(0), at(0), "login_refused")
    _, forced, seq = reserve(st, at(1), None, manual=True, force=True)
    assert note_login(forced, seq, at(1), None)["login_not_before"] == text(at(12))
    assert note_login(forced, seq, at(1), "logged_in")["login_not_before"] is None


def test_note_login_with_a_stale_or_foreign_number_changes_nothing():
    _, st, seq = reserve(None, at(0), at(0))
    done, _ = apply_result(st, seq, "ok", 0, at(0), at(0), at(0.1))
    assert note_login(done, seq, at(0), None) == done  # already applied
    assert note_login(st, seq + 1, at(0), "logged_in") == st  # not handed out
    assert note_login(None, seq, at(0), "logged_in") is None
    copied = copy.deepcopy(st)
    note_login(st, seq, at(0), "logged_in")
    assert st == copied


def test_hourly_aborts_before_the_login_run_every_3_hours_and_never_halt():
    """Aborts without a login (D470, decision 3): 3 h apart; a refusal in between still blocks 12 h."""
    outcomes = lambda n: "login_refused" if n == 3 else "aborted"  # noqa: E731
    runs, st = simulate("0 * * * *", at(0), outcomes, days=2)
    hours = [(r - at(0)) / H for r in runs]
    assert hours[:5] == [0, 3, 6, 9, 21]
    assert st["halted"] is None and st["streak"]["runs"] == 1
