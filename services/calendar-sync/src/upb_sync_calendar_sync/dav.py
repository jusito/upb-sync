"""CalDAV protocol of the calendar service (plan calendar-sync §4, §6.3–§6.5; RFC 4791, 5397, 6764).

Discovery, create or adopt the calendar, list it, GET, PUT and DELETE, all through the `DavClient` (K1–K6). XML
with the standard library only, after rejecting DOCTYPE and ENTITY. Every `href` is resolved against the
request URL and must stay on the origin of DAV_SERVER; the service never sends to anything else.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import unquote, urljoin, urlsplit

from upb_sync_core.net import rules
from upb_sync_core.net.client import DavClient
from upb_sync_core.output.errors import ErrorCode

D, C = "{DAV:}", "{urn:ietf:params:xml:ns:caldav}"
CALENDAR_SEGMENT = "upb-sync/"  # plan §4 item 3, project name after D128 (D147)
DISPLAYNAME = "UPB Sync"
TASKS_SEGMENT = "upb-sync-tasks/"  # the task list beside the calendar (plan calendar-confirmation §6.6, D324)
TASKS_DISPLAYNAME = "UPB Sync Aufgaben"
_XML_TYPES = ("application/xml", "text/xml")
_AUTH = (401, 403)
_TRANSIENT = (429,)
_STATUS = re.compile(r"[1-5][0-9]{2}")
_SECONDS = re.compile(r"[0-9]{1,10}")


class DavError(Exception):
    """A round ends; carries only the error code (and Retry-After in seconds for 429/503)."""

    def __init__(self, error: ErrorCode, retry_after: int | None = None):
        super().__init__(error.value)
        self.error = error
        self.retry_after = retry_after


@dataclass(frozen=True)
class Entry:
    path: str  # raw path as the server delivered it
    status: int | None
    props: dict  # tag → element of a propstat with status 200


def _status(text: str | None) -> int | None:
    parts = (text or "").split()
    return int(parts[1]) if len(parts) >= 2 and _STATUS.fullmatch(parts[1]) else None


def retry_after(reply) -> int | None:
    """Seconds only, ASCII digits only (`str.isdigit` would accept `²`, which `int` rejects)."""
    value = reply.headers.get("retry-after", "")
    return min(int(value), 3600) if _SECONDS.fullmatch(value) else None


def _check_status(reply, *, k1=False) -> None:
    """401 always, 403 only on K1 means the login failed (plan §10); 5xx and 429 are transient."""
    if reply.status == 401 or (k1 and reply.status in _AUTH):
        raise DavError(ErrorCode.DAV_AUTH_FAILED)
    if reply.status >= 500 or reply.status in _TRANSIENT:
        raise DavError(ErrorCode.DAV_STATUS, retry_after(reply))


def parse_multistatus(reply, origin: str) -> list[Entry]:
    """207 body → entries; DavError(dav_response_invalid) for anything unexpected."""
    kind = reply.headers.get("content-type", "").split(";")[0].strip().lower()
    body = reply.body
    if kind not in _XML_TYPES or b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        raise DavError(ErrorCode.DAV_RESPONSE_INVALID)
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise DavError(ErrorCode.DAV_RESPONSE_INVALID) from None
    if root.tag != D + "multistatus":
        raise DavError(ErrorCode.DAV_RESPONSE_INVALID)
    entries = []
    base = origin + reply.path
    for response in root.findall(D + "response"):
        hrefs = response.findall(D + "href")
        if len(hrefs) != 1 or not (hrefs[0].text or "").strip():
            raise DavError(ErrorCode.DAV_RESPONSE_INVALID)
        path = same_origin_path(base, hrefs[0].text.strip(), origin)
        if path is None:
            raise DavError(ErrorCode.DAV_RESPONSE_INVALID)
        props = {}
        for propstat in response.findall(D + "propstat"):
            if _status(propstat.findtext(D + "status")) == 200:
                for prop in propstat.findall(D + "prop"):
                    props.update({child.tag: child for child in prop})
        entries.append(Entry(path, _status(response.findtext(D + "status")), props))
    return entries


def same_origin_path(base: str, href: str, origin: str) -> str | None:
    """The raw path of `href` resolved against `base`, or None when it leaves the origin or is not plain."""
    try:
        if any(s in (".", "..") for s in unquote(urlsplit(href).path).split("/")):
            return None  # urljoin would resolve them silently
        target = urlsplit(urljoin(base, href))
        expected = urlsplit(origin)
    except ValueError:
        return None
    if (target.scheme, target.netloc.lower()) != (expected.scheme, expected.netloc.lower()) or target.query \
            or target.fragment or not target.path.startswith("/"):
        return None
    segments = unquote(target.path).split("/")[1:]
    if any(s in (".", "..") for s in segments) or "//" in target.path:
        return None
    return target.path


def _href(entry: Entry, tag: str, base: str, origin: str) -> list[str]:
    element = entry.props.get(tag)
    if element is None:
        return []
    found = []
    for href in element.findall(D + "href"):
        path = same_origin_path(base, (href.text or "").strip(), origin)
        found.append(path)
    return found


def _propfind0(client: DavClient, path: str):
    return client.send("PROPFIND", path, depth="0", body=rules.K1_BODY,
                       headers={"Content-Type": "application/xml; charset=utf-8"})


@dataclass(frozen=True)
class Calendar:
    path: str
    created: bool


def discover(client: DavClient, dav_rules: rules.DavRules, mkcalendar_body: bytes) -> Calendar:
    """Plan §4 items 1–4: principal, home, then create or adopt `<home>upb-sync/`."""
    dav_rules.begin_discovery()
    origin = client.origin
    principal = None
    for start in (dav_rules.start, rules.WELL_KNOWN_CALDAV):
        reply = _propfind0(client, start)
        _check_status(reply, k1=True)
        if reply.status in (404, 405):
            continue
        if reply.status != 207:
            raise DavError(ErrorCode.DAV_DISCOVERY_FAILED)
        entries = parse_multistatus(reply, origin)
        for entry in entries:
            element = entry.props.get(D + "current-user-principal")
            if element is not None and element.find(D + "unauthenticated") is not None:
                raise DavError(ErrorCode.DAV_AUTH_FAILED)
            hrefs = _href(entry, D + "current-user-principal", origin + reply.path, origin)
            if len(hrefs) == 1 and hrefs[0] is not None:
                principal = hrefs[0]
                break
        if principal is not None:
            break
    if principal is None:
        raise DavError(ErrorCode.DAV_DISCOVERY_FAILED)
    dav_rules.learn_k1(principal)
    reply = _propfind0(client, principal)
    _check_status(reply, k1=True)
    if reply.status != 207:
        raise DavError(ErrorCode.DAV_DISCOVERY_FAILED)
    homes = [h for e in parse_multistatus(reply, origin) for h in _href(e, C + "calendar-home-set",
                                                                         origin + reply.path, origin)]
    if len(homes) != 1 or homes[0] is None or not homes[0].endswith("/"):
        raise DavError(ErrorCode.DAV_DISCOVERY_FAILED)
    dav_rules.learn_k1(homes[0])
    calendar = homes[0] + CALENDAR_SEGMENT
    dav_rules.learn_calendar(calendar)
    reply = _propfind0(client, calendar)
    _check_status(reply, k1=True)
    if reply.path != calendar:
        raise DavError(ErrorCode.DAV_DISCOVERY_FAILED)  # redirected: only a 404 on exactly <kal> allows K2
    if reply.status == 404:
        dav_rules.calendar_missing()
        created = client.send("MKCALENDAR", calendar, body=mkcalendar_body,
                              headers={"Content-Type": "application/xml; charset=utf-8"})
        _check_status(created)
        if created.status != 201:
            raise DavError(ErrorCode.DAV_CALENDAR_CREATE_FAILED)
        return Calendar(calendar, True)
    if reply.status != 207:
        raise DavError(ErrorCode.DAV_CALENDAR_INVALID)
    entries = [e for e in parse_multistatus(reply, origin) if _same(e.path, calendar)]
    if len(entries) != 1 or not is_calendar(entries[0]):
        raise DavError(ErrorCode.DAV_CALENDAR_INVALID)
    return Calendar(calendar, False)


def ensure_tasks(client: DavClient, dav_rules: rules.DavRules, calendar: str, mkcalendar_body: bytes) -> Calendar:
    """The task list `<home>upb-sync-tasks/` beside the calendar: create it after K1 404 on exactly it, adopt a
    collection with VTODO; otherwise DavError(dav_calendar_invalid) or (dav_calendar_create_failed), which end only
    the part of the task list (plan calendar-confirmation §6.6)."""
    tasks = calendar[:-len(CALENDAR_SEGMENT)] + TASKS_SEGMENT
    dav_rules.learn_tasks(tasks)
    reply = _propfind0(client, tasks)
    _check_status(reply, k1=True)
    if reply.path != tasks:
        raise DavError(ErrorCode.DAV_DISCOVERY_FAILED)  # redirected: only a 404 on exactly <auf> allows K2
    if reply.status == 404:
        dav_rules.tasks_missing()
        created = client.send("MKCALENDAR", tasks, body=mkcalendar_body,
                              headers={"Content-Type": "application/xml; charset=utf-8"})
        _check_status(created)
        if created.status != 201:
            raise DavError(ErrorCode.DAV_CALENDAR_CREATE_FAILED)
        return Calendar(tasks, True)
    if reply.status != 207:
        raise DavError(ErrorCode.DAV_CALENDAR_INVALID)
    entries = [e for e in parse_multistatus(reply, client.origin) if _same(e.path, tasks)]
    if len(entries) != 1 or not is_calendar(entries[0], "VTODO"):
        raise DavError(ErrorCode.DAV_CALENDAR_INVALID)
    return Calendar(tasks, False)


def check_calendar(client: DavClient, calendar: str, component: str = "VEVENT") -> bool:
    """K1 on the cached calendar URL at the start of every round (plan §4 item 4, §10: 2 requests per hourly
    round). False: gone or moved, discover again; DavError: no longer a calendar for `component`."""
    reply = _propfind0(client, calendar)
    _check_status(reply, k1=True)
    if reply.status == 404 or reply.path != calendar:
        return False
    if reply.status != 207:
        raise DavError(ErrorCode.DAV_CALENDAR_INVALID)
    entries = [e for e in parse_multistatus(reply, client.origin) if _same(e.path, calendar)]
    if len(entries) != 1 or not is_calendar(entries[0], component):
        raise DavError(ErrorCode.DAV_CALENDAR_INVALID)
    return True


def _same(a: str, b: str) -> bool:
    return unquote(a).rstrip("/") == unquote(b).rstrip("/")


def is_calendar(entry: Entry, component: str = "VEVENT") -> bool:
    kind = entry.props.get(D + "resourcetype")
    if kind is None or kind.find(D + "collection") is None or kind.find(C + "calendar") is None:
        return False
    components = entry.props.get(C + "supported-calendar-component-set")
    if components is None:
        return True  # a missing statement counts as allowed (plan §4 item 4)
    return any(c.get("name") == component for c in components.findall(C + "comp"))


@dataclass(frozen=True)
class Child:
    path: str
    name: str
    etag: str | None
    collection: bool


def list_calendar(client: DavClient, dav_rules: rules.DavRules, calendar: str, *, tasks: bool = False) -> dict[str, Child]:
    """K3: every direct child of the calendar (or the task list) by name; any other `href` makes the round invalid
    (§6.1 item 3)."""
    reply = client.send("PROPFIND", calendar, depth="1", body=rules.K3_BODY,
                        headers={"Content-Type": "application/xml; charset=utf-8"})
    _check_status(reply)
    if reply.status == 404:
        raise DavError(ErrorCode.DAV_DISCOVERY_FAILED)  # gone since the discovery: discover again
    if reply.status != 207:
        raise DavError(ErrorCode.DAV_RESPONSE_INVALID)
    children: dict[str, Child] = {}
    for entry in parse_multistatus(reply, client.origin):
        if _same(entry.path, calendar):
            continue
        rest = entry.path[len(calendar):] if entry.path.startswith(calendar) else None
        if rest is None or not rest.rstrip("/") or "/" in rest.rstrip("/"):
            raise DavError(ErrorCode.DAV_RESPONSE_INVALID)
        kind = entry.props.get(D + "resourcetype")
        collection = rest.endswith("/") or (kind is not None and kind.find(D + "collection") is not None)
        element = entry.props.get(D + "getetag")
        etag = (element.text or "").strip() if element is not None else None
        name = rest.rstrip("/") + ("/" if collection else "")
        if name in children:
            raise DavError(ErrorCode.DAV_RESPONSE_INVALID)
        children[name] = Child(entry.path, name, etag if rules.dav_etag_valid(etag) else None, collection)
    dav_rules.learn_listing({c.path: (c.etag, c.collection) for c in children.values()}, tasks=tasks)
    return children


@dataclass(frozen=True)
class Written:
    status: int
    etag: str | None  # only a strong ETag of the response (RFC 4791 §5.3.4)


def put(client: DavClient, path: str, body: bytes, if_match: str | None) -> Written:
    condition = {"If-None-Match": "*"} if if_match is None else {"If-Match": if_match}
    reply = client.send("PUT", path, body=body, headers={"Content-Type": "text/calendar; charset=utf-8", **condition})
    _check_status(reply)
    etag = reply.headers.get("etag")
    strong = etag if rules.dav_etag_valid(etag) and not etag.startswith("W/") else None
    return Written(reply.status, strong)


@dataclass(frozen=True)
class Fetched:
    status: int
    body: bytes


def get(client: DavClient, path: str) -> Fetched:
    """K6: the server's version of one of our own tasks (D592)."""
    reply = client.send("GET", path)
    _check_status(reply)
    return Fetched(reply.status, reply.body)


def delete(client: DavClient, path: str, if_match: str) -> Written:
    reply = client.send("DELETE", path, headers={"If-Match": if_match})
    _check_status(reply)
    return Written(reply.status, None)
