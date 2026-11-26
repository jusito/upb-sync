"""Calendar service `calendar-sync` (plan calendar-sync §6, §10, §11; D100, D105, D107).

`Calendar.round` runs one network round on a snapshot: ensure the calendar, list it, plan (pure), then PUTs
before DELETEs, strictly one after another, every write conditional. The service state is written at the end
of every round, also when it ends early; every write is idempotent, so a kill at any point is safe (R11).
"""

import hashlib
import os
import signal
import sys
import threading
import time
import warnings
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from upb_sync_core import build_info, env_checks
from upb_sync_core.net import policy, rules
from upb_sync_core.net.client import DavClient, NetError, PolicyRejected, ResponseTooLarge
from upb_sync_core.net.transport import Transport
from upb_sync_core.output.errors import ErrorCode, location_of
from upb_sync_core.output import console
from upb_sync_core.output.log import Log, install_error_channels, install_guards, tame_libraries, untame_libraries
from upb_sync_core.run import EXIT_ERROR, EXIT_USAGE
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import lock, state as status
from upb_sync_core.storage.storage import Storage
from upb_sync_calendar_sync import config, dav, ical, reconcile, tasks
from upb_sync_calendar_sync.snapshot import Snapshot

REJECTED = (400, 403, 409, 415, 507)
MAX_PRECONDITION_ROUNDS = 3
METRICS = ("calendar_events", "items_created", "items_updated", "items_deleted", "items_unchanged", "items_skipped",
           "items_failed", "items_marked", "items_orphaned",
           "tasks_events", "tasks_created", "tasks_updated", "tasks_deleted", "tasks_unchanged", "tasks_skipped",
           "tasks_failed", "tasks_kept_by_user", "tasks_marked", "tasks_completed", "tasks_orphaned")
# The positive list of the count lines after a change (plan calendar-confirmation §7; spec §7.3)
LOGGED = tuple(name for name in METRICS if name not in ("calendar_events", "items_unchanged"))


def utc_now() -> datetime:
    return datetime.now(UTC)


def stamp(now: datetime) -> str:
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class RoundEnded(Exception):
    """The round ended early; `error` for the log and the backoff, `retry_after` from the server."""

    def __init__(self, error: ErrorCode, retry_after: int | None = None):
        super().__init__(error.value)
        self.error = error
        self.retry_after = retry_after


@dataclass
class Result:
    status: str
    again: bool = False  # a 412 happened: one more round right away (§6.3)
    precondition_failed: bool = False  # three rounds in a row with 412 on the same resource
    metrics: dict = field(default_factory=dict)


@dataclass
class Calendar:
    """State of one service process: the cached calendar URL and the 412 counters live as long as it does."""

    storage: Storage
    log: Log
    register: SecretRegister
    client: DavClient
    dav_rules: rules.DavRules
    stopping: object = None  # callable() → True once SIGTERM or SIGINT arrived
    path: str | None = None
    adopted_logged: bool = False
    preconditions: dict = field(default_factory=dict)
    tasks_path: str | None = None  # the task list beside the calendar (plan calendar-confirmation §6.6)
    tasks_adopted_logged: bool = False
    options: env_checks.CalendarOptions = field(default_factory=env_checks.CalendarOptions)  # plan env-options §G

    def _stopping(self) -> bool:
        return bool(self.stopping and self.stopping())

    def ensure(self) -> str:
        if self.path is not None and not dav.check_calendar(self.client, self.path):
            self.path = None
        if self.path is None:
            self.tasks_path = None  # a new discovery forgets the learned task list, too
            found = dav.discover(self.client, self.dav_rules, ical.mkcalendar_body(dav.DISPLAYNAME))
            self.path = found.path
            if found.created:
                self.log.event(step="calendar_created")
            elif not self.adopted_logged:
                self.log.event(step="calendar_adopted")
            self.adopted_logged = True
        return self.path

    def ensure_tasks(self, calendar: str) -> str:
        """DavError(dav_calendar_invalid) or (dav_calendar_create_failed) end only the part of the task list."""
        if self.tasks_path is not None and not dav.check_calendar(self.client, self.tasks_path, "VTODO"):
            self.tasks_path = None
        if self.tasks_path is None:
            found = dav.ensure_tasks(self.client, self.dav_rules, calendar,
                                     ical.mkcalendar_body(dav.TASKS_DISPLAYNAME, "VTODO"))
            self.tasks_path = found.path
            if found.created:
                self.log.event(step="tasks_created")
            elif not self.tasks_adopted_logged:
                self.log.event(step="tasks_adopted")
            self.tasks_adopted_logged = True
        return self.tasks_path

    def forget(self) -> None:
        """A new discovery follows after 404 or a redirect on the calendar URL and after dav_auth_failed (§4)."""
        self.path = None
        self.tasks_path = None

    def round(self, snap: Snapshot, now: datetime | None = None) -> Result:
        now = now or utc_now()
        try:
            return self._round(snap, now)
        except dav.DavError as error:
            if error.error in (ErrorCode.DAV_AUTH_FAILED, ErrorCode.DAV_DISCOVERY_FAILED):
                self.forget()
            raise RoundEnded(error.error, error.retry_after) from None
        except PolicyRejected as rejected:
            self.forget()
            raise RoundEnded(rejected.error) from None
        except NetError as error:
            raise RoundEnded(ErrorCode.NET_TIMEOUT if error.kind == "timeout" else ErrorCode.NET_ERROR) from None
        except ResponseTooLarge:
            raise RoundEnded(ErrorCode.RESPONSE_TOO_LARGE) from None

    def digest(self, snap: Snapshot, now: datetime) -> str:
        """The digest of a tick: the snapshot and, for option B (D316), the tasks whose start is reached."""
        found = tasks.derive(snap.inventories, snap.names, snap.finished, snap.marked)
        started = tasks.started(found, now)
        return hashlib.sha256((snap.digest + "\0" + ",".join(started)).encode()).hexdigest() if started \
            else snap.digest

    def _desired(self, snap: Snapshot, now: datetime, metrics: dict) -> tuple[dict, set]:
        """The target set, and the names an event of a valid store does not give in this round (D3 per name, plan
        calendar-tweaks §3.3: a semester all three, a lecture period its single name, an unknown event all three)."""
        desired, unrepresentable = {}, set()
        for key in sorted(snap.inventories):
            for event in snap.inventories[key]:
                if self._hidden(key, event):  # a switch of plan env-options: no resource, and it goes (not D8)
                    unrepresentable |= ical.event_names(key, event.id)
                    continue
                marked = (key, event.id) in snap.marked
                try:
                    found = ical.items(key, event, snap.names, self.register, now, marked=marked)
                except ical.SecretInBody:
                    self.log.event(level="error", error=ErrorCode.SECRET_IN_OUTPUT, step="calendar_item")
                    found = None
                if found is None:
                    metrics["items_skipped"] += 1
                    found = []
                for item in found:
                    desired[item.name] = reconcile.Desired(item.key, item.body, item.sha256)
                    metrics["items_marked"] += marked
                unrepresentable |= ical.event_names(key, event.id) - {item.name for item in found}
        return desired, unrepresentable

    def _hidden(self, key: str, event) -> bool:
        """The events of a class that a CALENDAR_* switch turns off (plan env-options §B)."""
        return (not self.options.sessions and ical.is_session(key, event)) \
            or ical.deadline_hidden(self.options.deadlines, key, event)

    def _items_released(self, remembered: dict, desired: dict) -> set[str]:
        """Plan env-options §B: with the sessions off, every remembered session resource that is no target goes, also
        one whose event left the store without a tombstone."""
        if self.options.sessions:
            return set()
        return {n for n, entry in remembered.items() if ical.is_timetable_key(entry["key"]) and n not in desired}

    def _tasks_desired(self, found: dict, snap: Snapshot, now: datetime, metrics: dict) -> dict:
        desired = {}
        for task in found.values():
            try:
                item = tasks.item(task, snap.names, self.register, now, reminder_days=self.options.reminder_days)
            except ical.SecretInBody:
                self.log.event(level="error", error=ErrorCode.SECRET_IN_OUTPUT, step="calendar_item")
                item = None
            if item is None:
                metrics["tasks_skipped"] += 1
                continue
            desired[item.name] = reconcile.Desired(item.key, item.body, item.sha256)
            metrics["tasks_marked"] += task.marked
            metrics["tasks_completed"] += task.completed is not None
        return desired

    def _task_on(self, task) -> bool:
        """CALENDAR_REVIEW_TASKS for a review task, CALENDAR_TASKS for every other (plan env-options §A, §D)."""
        return self.options.review_tasks if task.module == tasks.REVIEW else self.options.tasks

    def _switched_released(self, found: dict, remembered: dict, snap: Snapshot, desired: dict) -> set[str]:
        """Plan env-options §A, §D: the names a task switch or the timetable store releases. A review task follows
        only from the timetable store, which holds no tombstone for it: every remembered one that is no target goes
        while its store is present and valid (not for a missing or invalid store). A switch that is off releases
        every task of its kind that is remembered or derivable."""
        names = set()
        for name, entry in remembered.items():
            if name in desired:
                continue
            if tasks.is_review_key(entry["key"]):
                if not self.options.review_tasks or entry["key"] in snap.inventories:
                    names.add(name)
            elif not self.options.tasks:
                names.add(name)
        return names | {tasks.task_name(t.key, t.cmid) + ".ics" for t in found.values() if not self._task_on(t)}

    def _round(self, snap: Snapshot, now: datetime) -> Result:
        metrics = dict.fromkeys(METRICS, 0)
        desired, unrepresentable = self._desired(snap, now, metrics)
        found = tasks.derive(snap.inventories, snap.names, snap.finished, snap.marked)
        active = {k: t for k, t in found.items() if self._task_on(t)}
        tasks_desired = self._tasks_desired(active, snap, now, metrics)
        metrics["calendar_events"], metrics["tasks_events"] = len(desired), len(tasks_desired)
        calendar = self.ensure()
        calendar_sha = hashlib.sha256((self.client.origin + calendar).encode("utf-8")).hexdigest()
        st = status.calendar_state_for(status.load_calendar_state(self.storage), calendar_sha)
        children = self._list(calendar, tasks=False)
        if snap.invalid or snap.tombstones_invalid:  # D6, D7: only the invalid part waits
            self.log.event(level="warning", step="calendar_deletion_deferred", error=ErrorCode.CALENDAR_DELETION_DEFERRED,
                           comparison="invalid", count=len(snap.invalid) + snap.tombstones_invalid)
        stores = {key: {e.id for e in events} for key, events in snap.inventories.items()}
        released = set() if snap.tombstones_invalid else reconcile.tombstone_names(
            snap.tombstones, stores, ical.event_names)
        result = Result(reconcile.COMPLETE, metrics=metrics)
        touched_412: set = set()
        ended = self._part("items", calendar, children, desired, st["items"],
                           released | unrepresentable | self._items_released(st["items"], desired), snap, result,
                           touched_412, now)
        if ended is None and self._stopping():
            result.status = reconcile.INCOMPLETE
        elif ended is None:  # then the task list, strictly after the calendar (§6.6)
            try:
                path = self.ensure_tasks(calendar)
                st["tasks"] = status.tasks_state_for(
                    st, hashlib.sha256((self.client.origin + path).encode("utf-8")).hexdigest())
                children = self._list(path, tasks=True)
                released = set() if snap.tombstones_invalid else tasks.released(snap.tombstones, snap.inventories, set(found))
                released |= tasks.without_task(snap.inventories, set(found))  # D3 of registration tasks (D7 too)
                released |= self._switched_released(found, st["tasks"]["items"], snap, tasks_desired)
                ended = self._part("tasks", path, children, tasks_desired, st["tasks"]["items"], released, snap,
                                   result, touched_412, now)
            except dav.DavError as error:
                if error.error in (ErrorCode.DAV_CALENDAR_INVALID, ErrorCode.DAV_CALENDAR_CREATE_FAILED):
                    self.log.event(level="error", step="tasks", error=error.error)  # only this part ends
                    self.tasks_path = None
                    result.status = reconcile.INCOMPLETE
                else:
                    ended = RoundEnded(error.error, error.retry_after)
            except PolicyRejected as rejected:
                self.forget()
                ended = RoundEnded(rejected.error)
            except NetError as error:
                ended = RoundEnded(ErrorCode.NET_TIMEOUT if error.kind == "timeout" else ErrorCode.NET_ERROR)
            except ResponseTooLarge:
                ended = RoundEnded(ErrorCode.RESPONSE_TOO_LARGE)
        if ended is not None:
            result.status = reconcile.INCOMPLETE
            if ended.error in (ErrorCode.DAV_AUTH_FAILED, ErrorCode.DAV_DISCOVERY_FAILED):
                self.forget()
        result.again = bool(touched_412)
        self.preconditions = {n: self.preconditions.get(n, 0) + 1 for n in touched_412}
        if any(count >= MAX_PRECONDITION_ROUNDS for count in self.preconditions.values()):
            result.precondition_failed = True
            result.status = reconcile.INCOMPLETE
            self.log.event(level="warning", error=ErrorCode.DAV_PRECONDITION_FAILED, step="reconcile")
        if touched_412:
            result.status = reconcile.INCOMPLETE
        st["last_round"] = {"time": stamp(now), "status": result.status, "digest": snap.digest}
        status.save_calendar_state(self.storage, st)
        self._log_end(result)
        if ended is not None:
            raise ended
        return result

    def _list(self, path: str, *, tasks: bool) -> dict:
        try:
            return dav.list_calendar(self.client, self.dav_rules, path, tasks=tasks)
        except dav.DavError as error:
            if error.error in (ErrorCode.DAV_DISCOVERY_FAILED, ErrorCode.DAV_RESPONSE_INVALID):
                self.forget()
            raise

    def _part(self, prefix: str, path: str, children: dict, desired: dict, items: dict, released: set,
              snap: Snapshot, result: Result, touched_412: set, now: datetime) -> "RoundEnded | None":
        """Plan and execute one collection (`items`: calendar, `tasks`: task list), PUTs before DELETEs; KH4 ends
        only this part. Returns the error that ends the round, or None."""
        metrics = result.metrics
        # Foreign names the path rule rejects can never be deleted: not planned, not a failure (KH4), one warning
        unremovable = [n for n, c in children.items() if not c.collection and n not in desired
                       and not policy.dav_path_valid(c.path)]
        if unremovable:
            self.log.event(level="warning", step="foreign_unremovable", count=len(unremovable))
        listing = {name: reconcile.Listed(c.etag, c.collection) for name, c in children.items()
                   if name not in unremovable}
        p = reconcile.plan(desired, listing, items, released=released, retired=snap.retired,
                           existing=set(snap.inventories) | set(snap.invalid), invalid=set(snap.invalid),
                           incomplete=bool(snap.invalid) or snap.tombstones_invalid,
                           keep_user_changes=prefix == "tasks")
        for name in p.without_etag:
            self.log.event(level="warning", error=ErrorCode.DAV_RESPONSE_INVALID, step="calendar_item_without_etag")
        for name in p.collections:
            self.log.event(level="warning", error=ErrorCode.DAV_CALENDAR_INVALID, step="calendar_collection")
        for name, etag in p.adopt.items():
            items[name]["etag"] = etag
        metrics[f"{prefix}_unchanged"] = p.unchanged + len(p.adopt)
        metrics[f"{prefix}_orphaned"] = len(p.orphaned)
        if prefix == "tasks":
            metrics["tasks_kept_by_user"] = len(p.kept_by_user)
        if p.status == reconcile.INCOMPLETE:
            result.status = reconcile.INCOMPLETE
        planned = len(p.puts) + len(p.deletes)
        ended: RoundEnded | None = None
        try:
            for put in p.puts:
                if self._stopping() or self._kh4(metrics, planned, prefix):
                    result.status = reconcile.INCOMPLETE
                    break
                completed = put.completed
                if put.read_first:  # D592: the user's checkmark on the server's version stays
                    fetched = self._write(lambda: dav.get(self.client, path + put.name), metrics, prefix)
                    if fetched is None or fetched.status not in (200, 404):
                        if fetched is not None:
                            self._rejected(metrics, prefix)
                        continue  # what we could not read, we do not overwrite
                    try:
                        completed = tasks.checkmark(fetched.body, now) if fetched.status == 200 else None
                    except ValueError:  # no task in the reply: it says nothing about the checkmark (KC-R1)
                        self._rejected(metrics, prefix)
                        continue
                body = tasks.with_checkmark(put.body, completed) if completed else put.body
                written = self._write(lambda: dav.put(self.client, path + put.name, body, put.if_match),
                                      metrics, prefix)
                if written is None:
                    continue
                if written.status == 412:
                    touched_412.add(put.name)
                elif 200 <= written.status < 300:
                    items[put.name] = {"key": put.key, "sha256": put.sha256, "etag": written.etag}
                    if completed and body != put.body:
                        items[put.name]["completed"] = completed
                    metrics[f"{prefix}_updated" if put.if_match else f"{prefix}_created"] += 1
                else:
                    self._rejected(metrics, prefix)
            else:
                for delete in p.deletes:
                    if self._stopping() or self._kh4(metrics, planned, prefix):
                        result.status = reconcile.INCOMPLETE
                        break
                    written = self._write(lambda: dav.delete(self.client, children[delete.name].path,
                                                             delete.if_match), metrics, prefix)
                    if written is None:
                        continue
                    if written.status == 412:
                        touched_412.add(delete.name)
                    elif 200 <= written.status < 300 or written.status == 404:
                        items.pop(delete.name, None)
                        metrics[f"{prefix}_deleted"] += 1
                    else:
                        self._rejected(metrics, prefix)
        except dav.DavError as error:
            ended = RoundEnded(error.error, error.retry_after)
        except NetError as error:
            ended = RoundEnded(ErrorCode.NET_TIMEOUT if error.kind == "timeout" else ErrorCode.NET_ERROR)
        except ResponseTooLarge:
            ended = RoundEnded(ErrorCode.RESPONSE_TOO_LARGE)
        if self._kh4(metrics, planned, prefix):
            result.status = reconcile.INCOMPLETE
        for name in p.drop:
            items.pop(name, None)
        return ended

    def _kh4(self, metrics: dict, planned: int, prefix: str) -> bool:
        """KH4 per collection: more than 10 % of its planned writes failed, at least 3 (412 does not count)."""
        failed = metrics[f"{prefix}_failed"]
        return failed >= 3 and failed * 10 > planned

    def _write(self, send, metrics, prefix):
        try:
            return send()
        except PolicyRejected as rejected:
            metrics[f"{prefix}_failed"] += 1  # never sent or not followed; counts for KH4 like a rejected item
            if rejected.error is ErrorCode.REDIRECT_DESTINATION_REJECTED:
                self.forget()  # a redirect on K3–K5: discover again in the next round (§9)
            return None

    def _rejected(self, metrics, prefix):
        metrics[f"{prefix}_failed"] += 1
        self.log.event(level="warning", error=ErrorCode.DAV_ITEM_REJECTED, step="reconcile")

    def _log_end(self, result: Result) -> None:
        m = result.metrics
        self.log.event(step="reconcile_end", comparison=result.status, metric="calendar_events",
                       value=m["calendar_events"], count=m["items_unchanged"])
        # A round without a change writes exactly this one line (§11, D149); the counts follow only after a change.
        if not any(m[f"{prefix}_{name}"] for prefix in ("items", "tasks")
                   for name in ("created", "updated", "deleted", "failed")):
            return
        for name in LOGGED:
            if m[name]:
                self.log.event(step="reconcile_end", metric=name, value=m[name])


# The service loop (plan §10): a tick every 60 s; a network round on a changed digest, after the backoff of an
# unfinished round, or at the latest 60 min after the last finished round. Fixed constants, no configuration.

TICK = 60.0
FULL_ROUND = 3600.0
LOCK_POLL = 5.0
MAX_BACKOFF = 3600.0
DIRECTORIES = ("logs", "state")


class Stopped(Exception):
    """SIGTERM or SIGINT while waiting for a lock."""


@dataclass
class Loop:
    """Scheduling state of one process; `clock` is monotonic seconds (patched in tests)."""

    calendar: Calendar
    root: object
    stop: object  # threading.Event
    clock: object = None
    last_digest: str | None = None
    last_success: float | None = None
    backoff_until: float | None = None
    failures: int = 0
    errors: int = 0
    error_until: float | None = None
    unavailable_logged: bool = False

    def now(self) -> float:
        return self.clock()

    def _wait(self):
        if self.stop.is_set():
            raise Stopped

    def _due(self, digest: str, now: float) -> bool:
        if self.backoff_until is not None:
            return now >= self.backoff_until
        return (self.last_success is None or digest != self.last_digest
                or now - self.last_success >= FULL_ROUND)

    def _backoff(self, now: float, *, at_least: float = 0.0, fixed: float | None = None) -> None:
        self.failures += 1
        delay = fixed if fixed is not None else min(MAX_BACKOFF, TICK * 2 ** (self.failures - 1))
        self.backoff_until = now + max(delay, min(at_least, MAX_BACKOFF))

    def tick(self) -> None:
        """One tick: snapshot under the storage lock, then at most one network round (two after a 412)."""
        from upb_sync_calendar_sync import snapshot
        log = self.calendar.log
        try:
            snap = snapshot.read(self.root, wait=self._wait)
        except (snapshot.Unavailable, snapshot.TooLarge) as reason:
            if isinstance(reason, snapshot.TooLarge):
                log.event(level="error", error=ErrorCode.CALENDAR_SNAPSHOT_INVALID)
            if not self.unavailable_logged:
                log.event(step="service_waiting", comparison="state_unavailable")
                self.unavailable_logged = True
            return
        self.unavailable_logged = False
        for key in snap.invalid:
            log.event(level="error", error=ErrorCode.EVENTS_INVENTORY_INVALID, step="calendar_snapshot")
        now = self.now()
        digest = self.calendar.digest(snap, utc_now())
        if not self._due(digest, now):
            return
        for attempt in range(2):
            try:
                result = self.calendar.round(snap)
            except RoundEnded as ended:
                level = "warning" if ended.error is ErrorCode.DAV_PRECONDITION_FAILED else "error"
                log.event(level=level, step="reconcile", error=ended.error)
                if ended.error is ErrorCode.DAV_AUTH_FAILED:
                    self._backoff(now, fixed=FULL_ROUND)  # no second login attempt within 60 min (fail2ban, R8)
                else:
                    self._backoff(now, at_least=float(ended.retry_after or 0))
                return
            if result.again and attempt == 0 and not result.precondition_failed and not self.stop.is_set():
                continue  # 412: one more round right away (§6.3)
            break
        if result.status == "incomplete":
            self._backoff(now)
            return
        self.failures, self.backoff_until = 0, None
        self.last_digest, self.last_success = digest, now
        self.errors, self.error_until = 0, None

    def run(self) -> None:
        log = self.calendar.log
        while not self.stop.is_set():
            try:
                if self.error_until is None or self.now() >= self.error_until:
                    self.tick()
            except Stopped:
                return
            except Exception as exception:
                self.errors += 1
                self.error_until = self.now() + min(MAX_BACKOFF, TICK * 2 ** (self.errors - 1))
                log.event(level="error", step="service_error", error=ErrorCode.INTERNAL_ERROR,
                          location=location_of(exception))
            self.stop.wait(TICK)


def _directories_ready(root, message: Log) -> bool:
    ready = True
    for name in DIRECTORIES:
        path = root / name
        if path.is_symlink() or not path.is_dir():
            error = ErrorCode.DIRECTORY_MISSING
        elif not os.access(path, os.W_OK | os.X_OK):
            error = ErrorCode.DIRECTORY_NOT_WRITABLE
        else:
            continue
        message.event(level="error", step=f"check_{name}", error=error)
        ready = False
    if ready:
        try:
            lock.check(root, lock.CALENDAR)
        except OSError:
            message.event(level="error", step="check_state", error=ErrorCode.PATH_INVALID)
            ready = False
    return ready


def main(argv: list[str] | None = None, *, transport=None) -> int:
    """`calendar-sync` without arguments. Exit 4 only before the log (stderr only), 0 after a signal and in the
    disabled mode; otherwise it does not end."""
    install_guards()  # plan operator-config §6.3 (D176)
    console.install("calendar-sync")  # plan operator-config §6.2: the checked lines also in logs/calendar-sync/
    argv = sys.argv[1:] if argv is None else list(argv)
    register = SecretRegister()
    message = Log.only_stderr(register, strict=False)
    stop = threading.Event()
    old_signals = {s: signal.signal(s, lambda number, frame: stop.set()) for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        if argv:
            message.event(level="error", error=ErrorCode.INVALID_CALL)
            return EXIT_USAGE
        try:
            settings = config.load(os.environ, register)
        except config.ConfigInvalid as invalid:  # names the variable, never the value
            message.event(level="error", step="check_env", error=invalid.error, comparison=invalid.variable.lower())
            return EXIT_USAGE
        if settings is None:  # D115, D116: disabled; wait idle until a signal, no log, no request
            message.event(step="calendar_disabled")
            while not stop.wait(1.0):
                pass
            return 0
        root = Path(os.environ.get("SYNC_ROOT", ".")).absolute()
        if not _directories_ready(root, message):
            return EXIT_USAGE
        try:
            log = Log.open_in(root / "logs", register, strict=False, prefix="calendar-")
        except OSError:
            message.event(level="error", error=ErrorCode.INTERNAL_ERROR, location="upb_sync_calendar_sync.service:main")
            return EXIT_ERROR
        return _serve(settings, root, register, log, stop, transport)
    finally:
        for s, handler in old_signals.items():
            signal.signal(s, handler)


def _serve(settings, root, register, log, stop, transport) -> int:
    old_channels = (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning)
    service_lock = None
    client = None
    try:
        install_error_channels(log)
        tame_libraries(log)
        log.event(step="service_start", version=build_info.version(), commit=build_info.commit())
        reported = []

        def wait():
            if stop.is_set():
                raise Stopped
            if not reported:
                reported.append(True)
                log.event(step="service_waiting")
        try:
            service_lock = lock.take(root, lock.CALENDAR, wait_time=None, tick=LOCK_POLL, on_wait=wait)
        except Stopped:
            return 0
        server = settings.server
        dav_rules = rules.DavRules(server.host, server.port, server.path, ical.mkcalendar_body(dav.DISPLAYNAME),
                                   ical.mkcalendar_body(dav.TASKS_DISPLAYNAME, "VTODO"))
        client = DavClient(dav_rules, log, Transport(transport), settings.authorization)
        calendar = Calendar(Storage(root, register, log), log, register, client, dav_rules, stopping=stop.is_set,
                            options=settings.options)
        Loop(calendar, root, stop, clock=time.monotonic).run()
        return 0
    except BaseException as exception:
        log.event(level="error", error=ErrorCode.INTERNAL_ERROR, location=location_of(exception))
        return EXIT_ERROR
    finally:
        if client is not None:
            client.close()
        if service_lock is not None:
            service_lock.release()
        log.event(step="service_end")
        untame_libraries()
        sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning = old_channels
        log.close()
