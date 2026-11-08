"""CS3, CS4 (plan calendar-sync §4, §6.5; D103): discovery, create or adopt the calendar, XML and href checks."""

import pytest

from calendar_fixtures import World
from helpers.dav_mock import DavMock
from upb_sync_core.net import rules
from upb_sync_core.net.client import PolicyRejected
from upb_sync_calendar_sync import dav, ical

K2 = ical.mkcalendar_body(dav.DISPLAYNAME)


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    yield w
    w.close()


def discover(world):
    r = world.dav_rules()
    return dav.discover(world.client(r), r, K2), r


def test_principal_on_the_start_path_then_home_then_create(world):
    found, r = discover(world)
    assert found == dav.Calendar("/upb-sync/upb-sync/", True)
    assert [(q.method, q.path, q.headers.get("depth")) for q in world.mock.requests] == [
        ("PROPFIND", "/", "0"), ("PROPFIND", "/upb-sync/", "0"), ("PROPFIND", "/upb-sync/upb-sync/", "0"),
        ("MKCALENDAR", "/upb-sync/upb-sync/", None)]
    (mk,) = world.mock.writes()
    assert mk.body == K2 and b"<D:displayname>UPB Sync</D:displayname>" in mk.body and b'name="VEVENT"' in mk.body
    assert b"BEGIN:VTIMEZONE" in mk.body
    assert world.mock.calendars == {"/upb-sync/upb-sync/": {"kind": "calendar"}}


def test_fallback_to_well_known_with_301_on_the_same_origin_as_propfind_with_body(tmp_path):
    w = World(tmp_path, DavMock(root_principal=False, wellknown_redirect="/upb-sync/"))
    found, _ = discover(w)
    assert found.path == "/upb-sync/upb-sync/"
    paths = [(q.method, q.path, q.headers.get("depth"), q.body == rules.K1_BODY) for q in w.mock.requests[:4]]
    assert paths == [("PROPFIND", "/", "0", True), ("PROPFIND", "/.well-known/caldav", "0", True),
                     ("PROPFIND", "/upb-sync/", "0", True), ("PROPFIND", "/upb-sync/", "0", True)]
    w.close()


def test_redirect_to_another_origin_not_sent(tmp_path):
    w = World(tmp_path, DavMock(root_principal=False, wellknown_redirect="/x/", foreign_redirect=True))
    with pytest.raises(PolicyRejected) as rejected:
        discover(w)
    assert rejected.value.error.value == "redirect_destination_rejected"
    assert all(q.path in ("/", "/.well-known/caldav") for q in w.mock.requests)
    w.close()


@pytest.mark.parametrize("mock", [DavMock(unauthenticated=True), DavMock(unauthorized=True)])
def test_unauthenticated_or_401_is_auth_failed(tmp_path, mock):
    w = World(tmp_path, mock)
    with pytest.raises(dav.DavError) as error:
        discover(w)
    assert error.value.error.value == "dav_auth_failed" and len(w.mock.requests) == 1
    w.close()


def test_existing_calendar_adopted_without_mkcalendar(world):
    world.mock.add_calendar()
    found, _ = discover(world)
    assert found == dav.Calendar("/upb-sync/upb-sync/", False) and world.mock.writes() == []


@pytest.mark.parametrize("kind", ["addressbook", "plain", "vtodo"])
def test_not_a_vevent_calendar_is_invalid_without_writing(world, kind):
    world.mock.add_calendar(kind)
    with pytest.raises(dav.DavError) as error:
        discover(world)
    assert error.value.error.value == "dav_calendar_invalid" and world.mock.writes() == []


def test_other_collections_in_the_home_get_no_request(world):
    world.mock.add_calendar(segment="private/")
    world.mock.add_item("x.ics", segment="private/")
    discover(world)
    assert not any("private" in q.path for q in world.mock.requests)


def test_mkcalendar_failure(world):
    world.mock.mkcalendar_status = 403
    with pytest.raises(dav.DavError) as error:
        discover(world)
    assert error.value.error.value == "dav_calendar_create_failed"


def test_mkcalendar_only_after_404_in_the_same_discovery(world):
    _, r = discover(world)
    r.begin_discovery()
    r.learn_calendar("/upb-sync/upb-sync/")
    with pytest.raises(PolicyRejected):
        world.client(r).send("MKCALENDAR", "/upb-sync/upb-sync/", body=K2)


def test_doctype_rejected_before_parsing(world):
    world.mock.doctype = True
    with pytest.raises(dav.DavError) as error:
        discover(world)
    assert error.value.error.value == "dav_response_invalid"


def test_listing_with_an_href_outside_the_calendar_is_invalid(world):
    world.mock.add_calendar()
    world.mock.add_item("0" * 32 + ".ics")
    world.mock.href_outside = True
    found, r = discover(world)
    with pytest.raises(dav.DavError) as error:
        dav.list_calendar(world.client(r), r, found.path)
    assert error.value.error.value == "dav_response_invalid"


@pytest.mark.parametrize("base, href, expected", [
    ("https://dav.example.org:8443/a/", "/a/b.ics", "/a/b.ics"),
    ("https://dav.example.org:8443/a/", "b.ics", "/a/b.ics"),
    ("https://dav.example.org:8443/a/", "https://dav.example.org:8443/a/b.ics", "/a/b.ics"),
    ("https://dav.example.org:8443/a/", "https://dav.example.org/a/b.ics", None),
    ("https://dav.example.org:8443/a/", "https://evil.example.org:8443/a/b.ics", None),
    ("https://dav.example.org:8443/a/", "http://dav.example.org:8443/a/b.ics", None),
    ("https://dav.example.org:8443/a/", "/a/../b.ics", None),
    ("https://dav.example.org:8443/a/", "/a/%2e%2e/b.ics", None),
    ("https://dav.example.org:8443/a/", "/a/b.ics?x=1", None),
    ("https://dav.example.org:8443/a/", "//evil.example.org/x", None),
])
def test_href_must_stay_on_the_origin(base, href, expected):
    assert dav.same_origin_path(base, href, "https://dav.example.org:8443") == expected


def test_listing_names_etags_and_collections(world):
    world.mock.add_calendar()
    a = world.mock.add_item("a" * 32 + ".ics")
    world.mock.add_item("foreign.ics")
    world.mock.add_item("noetag.ics")
    world.mock.without_etag.add(world.mock.calendar_path() + "noetag.ics")
    world.mock.add_calendar(segment="upb-sync/sub/")
    found, r = discover(world)
    children = dav.list_calendar(world.client(r), r, found.path)
    assert set(children) == {"a" * 32 + ".ics", "foreign.ics", "noetag.ics", "sub/"}
    assert children["a" * 32 + ".ics"].etag == world.mock.items[a][0]
    assert children["noetag.ics"].etag is None and children["sub/"].collection
    assert r.listing[a] == (world.mock.items[a][0], False)


def test_no_mkcalendar_after_a_404_behind_a_redirect_of_the_calendar_url(world):
    """Code review round 1, F2: only a 404 on exactly `<home>upb-sync/` allows MKCALENDAR (request-policy §2.7 K2)."""
    world.mock.redirect_to["/upb-sync/upb-sync/"] = "/upb-sync/elsewhere/"
    with pytest.raises(dav.DavError) as error:
        discover(world)
    assert error.value.error.value == "dav_discovery_failed"
    assert world.mock.writes() == [] and world.mock.calendars == {}
    assert [r.path for r in world.mock.requests][-2:] == ["/upb-sync/upb-sync/", "/upb-sync/elsewhere/"]


class _Reply:
    def __init__(self, value):
        self.headers = {"retry-after": value}


@pytest.mark.parametrize("value, expected", [("120", 120), ("99999", 3600), ("", None), ("²", None), ("١٢", None),
                                             ("1.5", None), ("Wed, 21 Oct 2026 07:28:00 GMT", None)])
def test_retry_after_only_ascii_decimal(value, expected):
    """Code review round 1, F3: a Unicode digit from the server never raises."""
    assert dav.retry_after(_Reply(value)) == expected


@pytest.mark.parametrize("line, expected", [("HTTP/1.1 200 OK", 200), ("HTTP/1.1 404 Not Found", 404),
                                            ("HTTP/1.1 ²00 OK", None), ("HTTP/1.1 ٢٠٠ OK", None), ("HTTP/1.1", None),
                                            (None, None), ("HTTP/1.1 2000 OK", None)])
def test_status_line_only_ascii_decimal(line, expected):
    assert dav._status(line) == expected


# CC21 (plan calendar-confirmation §6.6, D324): the task list beside the calendar

TASKS_K2 = ical.mkcalendar_body(dav.TASKS_DISPLAYNAME, "VTODO")


def test_task_list_created_after_404_on_exactly_it_cc21(world):
    _, r = discover(world)
    found = dav.ensure_tasks(world.client(r), r, "/upb-sync/upb-sync/", TASKS_K2)
    assert found == dav.Calendar("/upb-sync/upb-sync-tasks/", True)
    assert [(q.method, q.path) for q in world.mock.requests[-2:]] == [
        ("PROPFIND", "/upb-sync/upb-sync-tasks/"), ("MKCALENDAR", "/upb-sync/upb-sync-tasks/")]
    assert world.mock.requests[-1].body == TASKS_K2 and b'<C:comp name="VTODO"/>' in TASKS_K2
    assert b"UPB Sync Aufgaben" in TASKS_K2 and b"VEVENT" not in TASKS_K2.split(b"calendar-timezone")[0]


@pytest.mark.parametrize("kind, error", [("calendar", "dav_calendar_invalid"), ("addressbook", "dav_calendar_invalid"),
                                         ("plain", "dav_calendar_invalid")])
def test_task_list_without_vtodo_is_invalid_without_writing_cc21(world, kind, error):
    world.mock.add_calendar(kind, segment="upb-sync-tasks/")
    _, r = discover(world)
    before = len(world.mock.writes())
    with pytest.raises(dav.DavError) as raised:
        dav.ensure_tasks(world.client(r), r, "/upb-sync/upb-sync/", TASKS_K2)
    assert raised.value.error.value == error and len(world.mock.writes()) == before


def test_task_list_with_vtodo_adopted_cc21(world):
    world.mock.add_calendar("vtodo", segment="upb-sync-tasks/")
    _, r = discover(world)
    before = len(world.mock.writes())
    assert dav.ensure_tasks(world.client(r), r, "/upb-sync/upb-sync/", TASKS_K2) == dav.Calendar(
        "/upb-sync/upb-sync-tasks/", False)
    assert len(world.mock.writes()) == before
    assert dav.check_calendar(world.client(r), "/upb-sync/upb-sync-tasks/", "VTODO") is True
