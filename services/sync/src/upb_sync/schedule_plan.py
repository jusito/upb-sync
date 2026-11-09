"""Planning, classes, streak and halt of the scheduler (plan scheduler §4.3, §5.1; D192–D194).

Pure functions without clock, process, input or output. The state is the stored form of `state/sync-scheduler.json`
(times as `YYYY-MM-DDThh:mm:ssZ`, `storage.state.check_scheduler_state`); every function returns a new state and
never changes its argument. A run without a stored result (`last_run.end` null) is "unknown": it keeps the login
block last noted for it (reservation or login note, D470), never counts towards a streak, never ends one and never
halts.
"""

import copy
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from upb_sync_core.schedule import Schedule
from upb_sync_core.storage.state import new_scheduler_state

HOLD = {"login_refused": timedelta(hours=72), "run_not_startable": timedelta(hours=24),
        "run_crashed": timedelta(hours=24)}
LOGIN_BACKOFF = timedelta(hours=12)  # after a refused login (D194)
UNKNOWN_BACKOFF = timedelta(hours=3)  # before and during the login, as long as no answer is known (D470)
_SECOND = timedelta(seconds=1)


class Plan(NamedTuple):
    due: datetime | None  # None: the expression has no slot within nine years
    slot: datetime | None
    reason: str  # first_start, catch_up, slot, login_backoff
    skipped_active: int = 0  # slots that fell due during the last run
    skipped_backoff: int = 0  # slots dropped because of the login block


def to_text(time: datetime) -> str:
    return time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_text(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _later(a: str | None, b: datetime) -> str:
    return to_text(b) if a is None or from_text(a) < b else a


def classify(returncode: int, forwarded: bool) -> str:
    if forwarded:
        return "aborted"
    return {0: "ok", 2: "ok", 1: "error", 3: "login_refused", 4: "run_not_startable", 130: "aborted",
            143: "aborted"}.get(returncode, "run_crashed")


def reference(last_run: dict) -> datetime:
    """The later of slot and end (without end: start); the next run belongs to a slot after it (SCH-R3)."""
    return max(from_text(last_run["slot"]), from_text(last_run["end"] or last_run["start"]))


def first_due(state: dict | None, schedule: Schedule, now: datetime) -> Plan:
    """At the start of the scheduler: without a last run right away, a missed slot once, else the next slot."""
    if state is None or state["last_run"] is None:
        plan = Plan(now, now, "first_start")
    else:
        slot = schedule.next_after(reference(state["last_run"]))
        plan = Plan(now, now, "catch_up") if slot is not None and slot <= now else Plan(slot, slot, "slot")
    return apply_backoff(state, schedule, plan)


def next_due(state: dict, schedule: Schedule, now: datetime) -> Plan:
    """After a run of the service: the next slot after the reference and now; slots during the run are dropped."""
    last = state["last_run"]
    after = max(reference(last), now)
    slot = schedule.next_after(after)
    skipped = schedule.count_between(from_text(last["slot"]), after)
    return apply_backoff(state, schedule, Plan(slot, slot, "slot", skipped))


def apply_backoff(state: dict | None, schedule: Schedule, plan: Plan) -> Plan:
    """A plan before the login block moves to the first slot at or after its end (D194 (4))."""
    if state is None or state["login_not_before"] is None or plan.due is None:
        return plan
    block = from_text(state["login_not_before"])
    if plan.due >= block:
        return plan
    after = block - _SECOND
    if state["last_run"] is not None:
        after = max(after, reference(state["last_run"]))
    slot = schedule.next_after(after)
    end = slot if slot is not None else block
    dropped = schedule.count_between(plan.due - _SECOND, end - _SECOND)
    return Plan(slot, slot, "login_backoff", plan.skipped_active, plan.skipped_backoff + dropped)


def reserve(state: dict | None, now: datetime, slot: datetime | None, *, manual: bool = False,
            force: bool = False) -> tuple[str | None, dict | None, int | None]:
    """Check and pre-run note in one step (§4.4): `(refusal, new state, run number)`.

    `refusal` is `halted`, `login_blocked` or None; with a refusal and without `force` there is no new state. The
    reservation takes a run number and sets the login block to at least start + 3 h (D470); a run of the service also
    notes start and slot as `last_run` without a result. A manual run (slot None) leaves `last_run`.
    """
    state = copy.deepcopy(state) if state is not None else new_scheduler_state()
    refusal = None
    if state["halted"] is not None:
        refusal = "halted"
    elif state["login_not_before"] is not None and from_text(state["login_not_before"]) > now:
        refusal = "login_blocked"
    if refusal is not None and not force:
        return refusal, None, None
    seq = state["next_seq"]
    state["next_seq"] = seq + 1
    if not manual:
        state["last_run"] = {"seq": seq, "start": to_text(now), "slot": to_text(slot), "end": None,
                             "exit_code": None, "outcome": None}
    state["login_not_before"] = _block(state["login_not_before"], now, None)
    return refusal, state, seq


def _block(current: str | None, start: datetime, login: str | None) -> str | None:
    """The login block from the login state of a run (D470): `logged_in` lifts it, `refused` gives at least start +
    12 h, None (before or during the login) at least start + 3 h."""
    if login == "logged_in":
        return None
    return _later(current, start + (LOGIN_BACKOFF if login == "refused" else UNKNOWN_BACKOFF))


def _current(state: dict | None, seq: int) -> bool:
    return state is not None and state["applied_seq"] < seq < state["next_seq"]


def note_login(state: dict | None, seq: int, start: datetime, login: str | None) -> dict | None:
    """The login state of the running run `seq` (D470); a number this state did not hand out or already applied
    leaves it unchanged."""
    if not _current(state, seq):
        return state
    state = copy.deepcopy(state)
    state["login_not_before"] = _block(state["login_not_before"], start, login)
    return state


def halt_due(state: dict, now: datetime) -> dict | None:
    streak = state["streak"]
    if streak is None or streak["runs"] < 2:
        return None
    if from_text(streak["last"]) - from_text(streak["first"]) < HOLD[streak["outcome"]]:
        return None
    return {"outcome": streak["outcome"], "since": to_text(now)}


def after_run(state: dict, seq: int, outcome: str, exit_code: int, start: datetime, slot: datetime | None,
              end: datetime, *, manual: bool = False, login: str | None = None) -> dict:
    """The confirmed result of run `seq` on the freshly loaded state (§5.1); `login` as reported by the child."""
    state = copy.deepcopy(state)
    if not manual:
        state["last_run"] = {"seq": seq, "start": to_text(start), "slot": to_text(slot), "end": to_text(end),
                             "exit_code": exit_code, "outcome": outcome}
    if outcome in ("ok", "error", "run_not_startable"):
        state["login_not_before"] = None  # no refusal, or no request at all
    elif outcome == "login_refused":
        state["login_not_before"] = _block(state["login_not_before"], start, "refused")
    else:  # aborted, run_crashed: by the reported login state (D470)
        state["login_not_before"] = _block(state["login_not_before"], start, login)
    streak = state["streak"]
    if outcome == "aborted" or (manual and outcome == "run_not_startable"):
        pass
    elif outcome in ("ok", "error"):
        state["streak"] = None
    elif streak is not None and streak["outcome"] == outcome:
        first, last = min(from_text(streak["first"]), start), max(from_text(streak["last"]), start)
        state["streak"] = {"outcome": outcome, "first": to_text(first), "last": to_text(last),
                           "runs": streak["runs"] + 1}
    else:
        state["streak"] = {"outcome": outcome, "first": to_text(start), "last": to_text(start), "runs": 1}
    state["halted"] = state["halted"] or halt_due(state, end)
    return state


def apply_result(state: dict | None, seq: int, outcome: str, exit_code: int, start: datetime,
                 slot: datetime | None, end: datetime, *, manual: bool = False,
                 login: str | None = None) -> tuple[dict | None, bool]:
    """`(new state, stale)`: a number this state did not hand out or already applied leaves the state unchanged
    (`result_stale`, SCH-R7, SCH-R9); a missing state stays missing."""
    if not _current(state, seq):
        return state, True
    result = after_run(state, seq, outcome, exit_code, start, slot, end, manual=manual, login=login)
    result["applied_seq"] = seq
    return result, False
