"""Calendar service `calendar-sync` (plan calendar-sync §6, §10, §11; D100, D105, D107).

`Calendar.round` runs one network round on a snapshot: ensure the calendar, list it, plan (pure), then PUTs
before DELETEs, strictly one after another, every write conditional. The service state is written at the end
of every round, also when it ends early; every write is idempotent, so a kill at any point is safe (R11).
"""

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime

from upb_sync_core.net import rules
from upb_sync_core.net.client import DavClient, NetError, PolicyRejected, ResponseTooLarge
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import Storage
from upb_sync_calendar_sync import dav, ical, reconcile
from upb_sync_calendar_sync.snapshot import Snapshot

REJECTED = (400, 403, 409, 415, 507)
MAX_PRECONDITION_ROUNDS = 3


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

    def _stopping(self) -> bool:
        return bool(self.stopping and self.stopping())

    def ensure(self) -> str:
        if self.path is not None and not dav.check_calendar(self.client, self.path):
            self.path = None
        if self.path is None:
            found = dav.discover(self.client, self.dav_rules, ical.mkcalendar_body(dav.DISPLAYNAME))
            self.path = found.path
            if found.created:
                self.log.event(step="calendar_created")
            elif not self.adopted_logged:
                self.log.event(step="calendar_adopted")
            self.adopted_logged = True
        return self.path

    def forget(self) -> None:
        """A new discovery follows after 404 or a redirect on the calendar URL and after dav_auth_failed (§4)."""
        self.path = None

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

    def _desired(self, snap: Snapshot, now: datetime, metrics: dict) -> dict:
        desired = {}
        for key in sorted(snap.inventories):
            for event in snap.inventories[key]:
                try:
                    item = ical.item(key, event, snap.names, self.register, now)
                except ical.SecretInBody:
                    self.log.event(level="error", error=ErrorCode.SECRET_IN_OUTPUT, step="calendar_item")
                    item = None
                if item is None:
                    metrics["items_skipped"] += 1
                    continue
                desired[item.name] = reconcile.Desired(item.key, item.body, item.sha256)
        return desired

    def _round(self, snap: Snapshot, now: datetime) -> Result:
        metrics = dict.fromkeys(("calendar_events", "items_created", "items_updated", "items_deleted",
                                 "items_unchanged", "items_skipped", "items_failed", "deletions_deferred"), 0)
        desired = self._desired(snap, now, metrics)
        metrics["calendar_events"] = len(desired)
        calendar = self.ensure()
        calendar_sha = hashlib.sha256((self.client.origin + calendar).encode("utf-8")).hexdigest()
        st = status.calendar_state_for(status.load_calendar_state(self.storage), calendar_sha)
        try:
            children = dav.list_calendar(self.client, self.dav_rules, calendar)
        except dav.DavError as error:
            if error.error in (ErrorCode.DAV_DISCOVERY_FAILED, ErrorCode.DAV_RESPONSE_INVALID):
                self.forget()
            raise
        listing = {name: reconcile.Listed(c.etag, c.collection) for name, c in children.items()}
        p = reconcile.plan(desired, listing, st["items"], st["deferred"], snap.runs,
                           invalid_inventories=bool(snap.invalid), present_keys=snap.present_keys, now=stamp(now))
        for name in p.without_etag:
            self.log.event(level="warning", error=ErrorCode.DAV_RESPONSE_INVALID, step="calendar_item_without_etag")
        for name in p.collections:
            self.log.event(level="warning", error=ErrorCode.DAV_CALENDAR_INVALID, step="calendar_collection")
        if p.withheld:
            self.log.event(level="warning", step="calendar_deletion_deferred", error=ErrorCode.CALENDAR_DELETION_DEFERRED,
                           comparison=p.comparison, count=len(p.withheld))
        for name, etag in p.adopt.items():
            st["items"][name]["etag"] = etag
        metrics["items_unchanged"] = p.unchanged + len(p.adopt)
        metrics["deletions_deferred"] = len(p.withheld)
        result = Result(p.status, metrics=metrics)
        planned = len(p.puts) + len(p.deletes)
        touched_412 = set()
        ended: RoundEnded | None = None
        try:
            for put in p.puts:
                if self._stopping() or self._kh4(metrics, planned):
                    result.status = reconcile.INCOMPLETE
                    break
                written = self._write(lambda: dav.put(self.client, calendar + put.name, put.body, put.if_match),
                                      metrics)
                if written is None:
                    continue
                if written.status == 412:
                    touched_412.add(put.name)
                elif 200 <= written.status < 300:
                    st["items"][put.name] = {"key": put.key, "sha256": put.sha256, "etag": written.etag}
                    metrics["items_updated" if put.if_match else "items_created"] += 1
                else:
                    self._rejected(metrics)
            else:
                for delete in p.deletes:
                    if self._stopping() or self._kh4(metrics, planned):
                        result.status = reconcile.INCOMPLETE
                        break
                    written = self._write(lambda: dav.delete(self.client, children[delete.name].path,
                                                             delete.if_match), metrics)
                    if written is None:
                        continue
                    if written.status == 412:
                        touched_412.add(delete.name)
                    elif 200 <= written.status < 300 or written.status == 404:
                        st["items"].pop(delete.name, None)
                        metrics["items_deleted"] += 1
                    else:
                        self._rejected(metrics)
        except dav.DavError as error:
            ended = RoundEnded(error.error, error.retry_after)
        except NetError as error:
            ended = RoundEnded(ErrorCode.NET_TIMEOUT if error.kind == "timeout" else ErrorCode.NET_ERROR)
        except ResponseTooLarge:
            ended = RoundEnded(ErrorCode.RESPONSE_TOO_LARGE)
        if self._kh4(metrics, planned):
            result.status = reconcile.INCOMPLETE
        for name in p.drop:
            st["items"].pop(name, None)
        st["deferred"] = p.deferred
        if ended is not None:
            result.status = reconcile.INCOMPLETE
            if ended.error is ErrorCode.DAV_AUTH_FAILED:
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

    def _kh4(self, metrics: dict, planned: int) -> bool:
        """KH4: more than 10 % of the planned writes failed, at least 3 (412 does not count)."""
        failed = metrics["items_failed"]
        return failed >= 3 and failed * 10 > planned

    def _write(self, send, metrics):
        try:
            return send()
        except PolicyRejected as rejected:
            metrics["items_failed"] += 1  # never sent or not followed; counts for KH4 like a rejected item
            if rejected.error is ErrorCode.REDIRECT_DESTINATION_REJECTED:
                self.forget()  # a redirect on K3–K5: discover again in the next round (§9)
            return None

    def _rejected(self, metrics):
        metrics["items_failed"] += 1
        self.log.event(level="warning", error=ErrorCode.DAV_ITEM_REJECTED, step="reconcile")

    def _log_end(self, result: Result) -> None:
        m = result.metrics
        self.log.event(step="reconcile_end", comparison=result.status, metric="calendar_events",
                       value=m["calendar_events"], count=m["items_unchanged"])
        for name in ("items_created", "items_updated", "items_deleted", "items_skipped", "items_failed",
                     "deletions_deferred"):
            if m[name]:
                self.log.event(step="reconcile_end", metric=name, value=m[name])
