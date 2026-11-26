"""Shared builders for the calendar service tests: an in-process DavMock behind the real DavClient."""

import base64
import io
import json
from datetime import UTC, datetime

import httpx

from helpers.dav_mock import HOST, PORT, DavMock
from upb_sync_core import env_checks
from upb_sync_core.net import rules
from upb_sync_core.net.client import DavClient
from upb_sync_core.net.transport import Transport
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage.storage import Storage
from upb_sync_calendar_sync import dav, ical, service

NOW = datetime(2026, 11, 5, 10, 0, tzinfo=UTC)
FETCHED = "2026-11-01T00:00:00Z"


def event_json(event_id, title="Termin", day=20, hour=10, kind="time-point", **extra):
    if kind == "date":
        time = {"kind": "date", "start": f"2026-11-{day:02d}", "end": f"2026-11-{day:02d}"}
    elif kind == "unknown":
        time = {"kind": "unknown", "raw_text": "irgendwann"}
    else:
        time = {"kind": "time-point", "start": f"2026-11-{day:02d}T{hour:02d}:00:00+01:00"}
    return {"id": event_id, "source": "panda", "subsources": ["panda-ics"], "type": "submission", "title": title,
            "time": time, "binding": True, "attribution": "safe", "fetched": FETCHED, **extra}


class World:
    """Root with state/, logs/; a DavMock; and builders for snapshots and calendar service instances."""

    def __init__(self, root, mock: DavMock | None = None, start="/"):
        self.root = root
        for name in ("state", "logs"):
            (root / name).mkdir(parents=True, exist_ok=True)
        self.mock = mock or DavMock()
        self.start = start
        self.register = SecretRegister()
        self.authorization = "Basic " + base64.b64encode(f"{self.mock.user}:{self.mock.secret}".encode()).decode()
        self.register.remember(self.mock.secret)
        self.register.remember(self.authorization.split()[1])
        self.stderr = io.StringIO()
        self.log = Log.open_in(root / "logs", self.register, strict=True, stderr=self.stderr, prefix="calendar-")
        self.runs = [{"time": "2026-11-04T10:00:00Z", "exit_code": 0, "scope": "full"}]
        self.manifest = {"courses": {"72243": {"path": "data/WS2026-27/Krypto", "semester": "WS2026-27",
                                               "shortname": "K", "fullname": "Krypto",
                                               "url": "https://panda.uni-paderborn.de/course/view.php?id=72243"}},
                         "sections": {}, "activities": {}, "announcements": {}, "grade_items": {}}
        self.inventories = {}
        self.deferred = {}  # area → {since, rule, candidates} of state.json (plan calendar-confirmation §5.1)
        self.retired = {}  # retired_stores of state.json
        self.write_state()

    def write_state(self):
        state = {"version": 2, "runs": self.runs, "manifest": self.manifest}
        if self.deferred:
            state["deferred"] = self.deferred
        if self.retired:
            state["retired_stores"] = self.retired
        (self.root / "state" / "state.json").write_text(json.dumps(state), encoding="utf-8")

    def defer(self, *candidates, area=None):
        """Defer candidates in one area (`event:<key>:<id>`, `course:<n>`, `semester:<sem>`, …); none: clear."""
        if not candidates:
            self.deferred = {}
        else:
            name = area or "events:" + candidates[0].split(":", 2)[1] if candidates[0].startswith("event:") \
                else area or "panda:course-list"
            self.deferred[name] = {"since": "2026-11-05T09:00:00Z", "rule": "h2", "candidates": sorted(candidates)}
        self.write_state()

    def set_tombstones(self, removed: dict | None = None, *, raw: str | None = None):
        """`removed`: key → {id: type} (activity from `activities`) or key → {id: entry}; `raw`: the file as is."""
        path = self.root / "state" / "event-tombstones.json"
        if raw is not None:
            path.write_text(raw, encoding="utf-8")
            return
        book = {key: {i: (e if isinstance(e, dict) else {"at": "2026-11-05T09:00:00Z", "activity": None, "type": e})
                      for i, e in ids.items()} for key, ids in (removed or {}).items()}
        path.write_text(json.dumps({"version": 1, "removed": book}), encoding="utf-8")

    def set_inventory(self, key, events):
        self.inventories[key] = events
        path = self.root / "state" / "events" / f"{key}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"version": 2, "events": events}), encoding="utf-8")

    def remove_inventory(self, key):
        self.inventories.pop(key, None)
        (self.root / "state" / "events" / f"{key}.json").unlink()

    def snapshot(self):
        from upb_sync_calendar_sync import snapshot
        return snapshot.read(self.root)

    def dav_rules(self):
        return rules.DavRules(HOST, PORT, self.start, ical.mkcalendar_body(dav.DISPLAYNAME),
                              ical.mkcalendar_body(dav.TASKS_DISPLAYNAME, "VTODO"))

    def client(self, dav_rules, transport=None):
        base = transport or httpx.MockTransport(self.mock.handle)
        return DavClient(dav_rules, self.log, Transport(base), self.authorization)

    def calendar(self, transport=None, stopping=None, options=None):
        """`options`: a dict of `CalendarOptions` fields (plan env-options); none: every default."""
        dav_rules = self.dav_rules()
        extra = {} if options is None else {"options": env_checks.CalendarOptions(**options)}
        return service.Calendar(Storage(self.root, self.register, self.log), self.log, self.register,
                                self.client(dav_rules, transport), dav_rules, stopping=stopping, **extra)

    def lines(self):
        (file,) = (self.root / "logs").iterdir()
        return [json.loads(z) for z in file.read_text(encoding="utf-8").splitlines()]

    def service_state(self):
        path = self.root / "state" / "calendar-sync.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def close(self):
        self.log.close()
