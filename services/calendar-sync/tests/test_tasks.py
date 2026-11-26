"""CC18, CC19, CC22, CC23 (plan calendar-confirmation §6; D313, D314, D316, D322, D323): tasks from the event store.

A task follows only from the event store and lives as long as its due event; the manifest adds only the activity
name and `submitted`, the reviews `finished`. The module is in the URL of the due event.
"""

import hashlib
from datetime import UTC, date, datetime, timedelta

import pytest

from upb_sync_core.events.model import (Attribution, Caveat, Date, Event, EventType, Source, Subsource, TimePoint,
                                        Unknown)
from upb_sync_core.events.times import BERLIN
from upb_sync_core.secret.register import SecretRegister
from upb_sync_calendar_sync import ical, tasks

NOW = datetime(2026, 11, 5, 9, 30, tzinfo=UTC)
KEY = "course-72243"
CMID = 3516727
FETCHED = datetime(2026, 11, 1, tzinfo=UTC)


def names(activities=None):
    return ical.Names(
        courses={"72243": {"path": "data/WS2026-27/Real World Crypto",
                           "url": "https://panda.uni-paderborn.de/course/view.php?id=72243"}},
        activities=activities if activities is not None else {str(CMID): {
            "url": f"https://panda.uni-paderborn.de/mod/assign/view.php?id={CMID}", "name": "Blatt 1",
            "submitted": None}})


def url(module="assign", cmid=CMID):
    return f"https://panda.uni-paderborn.de/mod/{module}/view.php?id={cmid}"


def event(n, type, when, *, module="assign", cmid=CMID, **kw):
    values = dict(id=f"panda:event:{n}", source=Source.PANDA, subsources=frozenset({Subsource.PANDA_MONTH_VIEW}),
                  type=type, title=f"Termin {n}", time=when, binding=True, attribution=Attribution.SAFE,
                  fetched=FETCHED, course=72243, activity=cmid, url=url(module, cmid))
    values.update(kw)
    return Event(**values)


def at(day, hour=23, minute=59):
    return TimePoint(datetime(2026, 11, day, hour, minute, tzinfo=BERLIN))


DUE = event(1, EventType.SUBMISSION, at(20))
OPENS = event(2, EventType.OPENS, at(10, 8, 0))


def derive(events, key=KEY, activities=None, finished=None, marked=frozenset()):
    return tasks.derive({key: tuple(events)}, names(activities), finished or {}, marked)


def only(events, **kw):
    found = derive(events, **kw)
    assert list(found) == [(KEY, CMID)]
    return found[(KEY, CMID)]


def vtodo(task, now=NOW, activities=None):
    payload = tasks.body(task, names(activities), SecretRegister(), now)
    text = payload.decode()
    assert text.endswith("\r\n") and "\n" not in text.replace("\r\n", "")
    found = text.replace("\r\n ", "").split("\r\n")[:-1]
    assert found.count("BEGIN:VTODO") == 1 and "BEGIN:VEVENT" not in found and found.count("BEGIN:VTIMEZONE") == 1
    start, end = found.index("BEGIN:VTODO"), found.index("END:VTODO")
    result, in_alarm = {}, False
    for line in found[start + 1:end]:
        in_alarm = (in_alarm or line == "BEGIN:VALARM") and line != "END:VALARM"  # CT10: own properties only
        if in_alarm or line == "END:VALARM":
            continue
        name, _, value = line.partition(":")
        assert name not in result, name
        result[name] = value
    return result


# §6.1 which tasks

@pytest.mark.parametrize("module, due_type, start_type", [
    ("assign", EventType.SUBMISSION, EventType.OPENS), ("quiz", EventType.CLOSES, EventType.OPENS),
    ("workshop", EventType.SUBMISSION, EventType.OPENS)])
def test_one_task_per_module_with_due_and_start_cc18(module, due_type, start_type):
    due = event(1, due_type, at(20), module=module)
    start = event(2, start_type, at(10, 8, 0), module=module)
    other = event(3, EventType.GRADING_OPENS, at(25), module=module)
    task = only([due, start, other])
    assert (task.module, task.due, task.start) == (module, due, start)


def test_assignment_without_submission_falls_back_to_closes_cc18():
    closes = event(5, EventType.CLOSES, at(22))
    assert only([closes, OPENS]).due == closes
    assert only([closes, DUE]).due == DUE


@pytest.mark.parametrize("events", [
    [event(1, EventType.SUBMISSION, at(20), module="forum")],
    [event(1, EventType.SUBMISSION, at(20), url=None)],
    [event(1, EventType.SUBMISSION, at(20), url=url(cmid=CMID + 1))],
    [event(1, EventType.SUBMISSION, at(20), url=url() + "&x=1")],
    [event(1, EventType.SUBMISSION, Unknown("irgendwann"))],
    [event(1, EventType.CUTOFF, at(20)), event(2, EventType.GRADING_CLOSES, at(21)), OPENS],
    [event(1, EventType.CLOSES, at(20), module="workshop")],
    [event(1, EventType.SUBMISSION, at(20), module="quiz")],
], ids=["other_module", "no_url", "other_id", "query", "unknown", "only_other_types", "workshop_closes",
        "quiz_submission"])
def test_no_task_cc18(events):
    assert derive(events) == {}


def test_no_task_from_general_stores_or_without_activity_cc18():
    general = event(1, EventType.SUBMISSION, at(20))
    assert derive([general], key="general-WS2026-27") == {}
    assert derive([event(1, EventType.SUBMISSION, at(20), activity=None)]) == {}


def test_several_of_one_type_the_earliest_counts_cc18():
    later = event(7, EventType.SUBMISSION, at(27))
    earlier_start = event(8, EventType.OPENS, at(3, 8, 0))
    task = only([later, DUE, OPENS, earlier_start])
    assert task.due == DUE and task.start == earlier_start


def test_start_unknown_is_dropped_cc18():
    assert only([DUE, event(2, EventType.OPENS, Unknown("bald"))]).start is None


def test_name_from_the_manifest_else_title_of_the_due_event_cc18():
    assert only([DUE]).name == "Blatt 1"
    task = only([DUE], activities={})
    assert task.name == "Termin 1" and task.completed is None


def test_marked_when_the_due_event_is_marked_cc18():
    assert only([DUE, OPENS], marked=frozenset({(KEY, DUE.id)})).marked
    assert not only([DUE, OPENS], marked=frozenset({(KEY, OPENS.id)})).marked


# §6.2 mapping

def test_name_and_uid_from_their_own_domain_cc18():
    n = hashlib.sha256(f"upb-sync-tasks-v1\0{KEY}\0{CMID}".encode()).hexdigest()[:32]
    assert tasks.task_name(KEY, CMID) == n
    assert vtodo(only([DUE]))["UID"] == f"{n}@upb-sync"
    assert n != ical.item_name(KEY, str(CMID)) and tasks.task_name(KEY, CMID + 1) != n
    assert tasks.item(only([DUE]), names(), SecretRegister(), NOW).name == n + ".ics"


def test_properties_of_an_open_task_with_start_cc18_cc22():
    v = vtodo(only([DUE, OPENS]), now=datetime(2026, 11, 15, tzinfo=UTC))
    assert v["DUE;TZID=Europe/Berlin"] == "20261120T235900" and v["DTSTART;TZID=Europe/Berlin"] == "20261110T080000"
    assert v["SUMMARY"] == "Real World Crypto: Blatt 1" and v["CATEGORIES"] == "Real World Crypto"
    assert v["URL"] == url() and v["STATUS"] == "NEEDS-ACTION"
    assert v["DESCRIPTION"] == ("Ab: 10.11.2026 08:00\\nArt: Aufgabe\\nKurs: Real World Crypto\\nQuelle: PANDA\\n"
                                f"Link: {url()}")
    assert "COMPLETED" not in v and "PERCENT-COMPLETE" not in v and "TRANSP" not in v
    assert set(v) == {"UID", "DTSTAMP", "LAST-MODIFIED", "DUE;TZID=Europe/Berlin", "DTSTART;TZID=Europe/Berlin",
                      "SUMMARY", "CATEGORIES", "URL", "DESCRIPTION", "STATUS"}


def test_kinds_and_without_start_no_start_line_cc22():
    for module, kind, due in (("quiz", "Test", EventType.CLOSES), ("workshop", "Workshop-Abgabe", EventType.SUBMISSION)):
        v = vtodo(only([event(1, due, at(20), module=module)]), activities={})
        assert v["DESCRIPTION"].startswith(f"Art: {kind}\\n") and "Ab:" not in v["DESCRIPTION"]
        assert not any(k.startswith("DTSTART") for k in v)


def test_date_due_and_date_start_cc18_cc22():
    due = event(1, EventType.SUBMISSION, Date(date(2026, 11, 18), date(2026, 11, 20)))
    start = event(2, EventType.OPENS, Date(date(2026, 11, 2), date(2026, 11, 2)))
    v = vtodo(only([due, start]))
    assert v["DUE;VALUE=DATE"] == "20261120" and v["DTSTART;VALUE=DATE"] == "20261102"
    assert v["DESCRIPTION"].startswith("Ab: 02.11.2026\\nArt: Aufgabe")


@pytest.mark.parametrize("start", [
    event(2, EventType.OPENS, Date(date(2026, 11, 2), date(2026, 11, 2))),  # other value type
    event(2, EventType.OPENS, at(20)),  # not earlier
    event(2, EventType.OPENS, at(21, 8, 0)),  # later
])
def test_start_of_another_value_type_or_not_earlier_without_start_property_cc18(start):
    v = vtodo(only([DUE, start]))
    assert not any(k.startswith("DTSTART") for k in v) and v["DESCRIPTION"].startswith("Ab: ")


def test_ambiguous_due_gets_the_hint():
    due = event(1, EventType.SUBMISSION, TimePoint(datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN), ambiguous=True))
    assert "Hinweis: Uhrzeit in der Zeitumstellung mehrdeutig" in vtodo(only([due]))["DESCRIPTION"]


def test_url_only_canonical_and_without_course_name_only_the_activity_name():
    task = only([DUE])
    payload = tasks.body(task, ical.Names({}, {}), SecretRegister(), NOW)
    assert b"SUMMARY:Blatt 1\r\n" in payload and b"CATEGORIES:Kurs 72243\r\n" in payload


def test_deterministic_up_to_the_stamps():
    task = only([DUE, OPENS])
    one = tasks.body(task, names(), SecretRegister(), NOW)
    two = tasks.body(task, names(), SecretRegister(), datetime(2026, 11, 6, tzinfo=UTC))
    assert one != two and ical.content_sha256(one) == ical.content_sha256(two)


# CC19 completed

def test_assignment_completed_by_submitted_cc19():
    activities = {str(CMID): {"url": url(), "name": "Blatt 1", "submitted": "2026-11-04T08:12:00Z"}}
    task = only([DUE], activities=activities)
    assert task.completed == "2026-11-04T08:12:00Z"
    v = vtodo(task, activities=activities)
    assert v["STATUS"] == "COMPLETED" and v["COMPLETED"] == "20261104T081200Z" and v["PERCENT-COMPLETE"] == "100"


def test_quiz_completed_by_the_earliest_finished_and_workshop_never_cc19():
    quiz = event(1, EventType.CLOSES, at(20), module="quiz")
    finished = {CMID: ["2026-11-02T08:00:00Z", "2026-11-03T08:00:00Z"]}
    assert only([quiz], finished=finished).completed == "2026-11-02T08:00:00Z"
    assert only([quiz]).completed is None
    workshop = event(1, EventType.SUBMISSION, at(20), module="workshop")
    activities = {str(CMID): {"url": url("workshop"), "name": "W", "submitted": "2026-11-04T08:12:00Z"}}
    assert only([workshop], activities=activities, finished=finished).completed is None
    assignment = only([DUE], finished=finished)
    assert assignment.completed is None  # an assignment never by reviews


# Marked (§5.2)

def test_marked_task_cancelled_once_and_completed_fields_stay_cc9():
    activities = {str(CMID): {"url": url(), "name": "Blatt 1", "submitted": "2026-11-04T08:12:00Z"}}
    task = only([DUE, OPENS], activities=activities, marked=frozenset({(KEY, DUE.id)}))
    v = vtodo(task, activities=activities, now=datetime(2026, 11, 15, tzinfo=UTC))
    assert v["STATUS"] == "CANCELLED" and v["COMPLETED"] == "20261104T081200Z" and v["PERCENT-COMPLETE"] == "100"
    assert v["DESCRIPTION"].startswith("CANCELED\\nAb: 10.11.2026 08:00\\nArt: Aufgabe")


# CC23 option B

def test_prefix_before_the_start_and_none_from_it_on_cc23():
    task = only([DUE, OPENS])
    before = datetime(2026, 11, 10, 6, 59, tzinfo=UTC)  # 07:59 in Berlin
    assert vtodo(task, now=before)["SUMMARY"] == "[ab 10.11.] Real World Crypto: Blatt 1"
    assert vtodo(task, now=datetime(2026, 11, 10, 7, 0, tzinfo=UTC))["SUMMARY"] == "Real World Crypto: Blatt 1"
    assert tasks.started({(KEY, CMID): task}, before) == []
    assert tasks.started({(KEY, CMID): task}, datetime(2026, 11, 10, 7, 0, tzinfo=UTC)) == [tasks.task_name(KEY, CMID)]


def test_date_start_prefix_until_the_day_begins_cc23():
    start = event(2, EventType.OPENS, Date(date(2026, 11, 12), date(2026, 11, 12)))
    task = only([DUE, start])
    assert vtodo(task, now=datetime(2026, 11, 11, 22, 59, tzinfo=UTC))["SUMMARY"].startswith("[ab 12.11.] ")
    assert not vtodo(task, now=datetime(2026, 11, 11, 23, 0, tzinfo=UTC))["SUMMARY"].startswith("[ab")


# D1t (§4.2): the tombstone of a due event deletes the task only when none is derivable any more

def test_released_only_by_a_due_tombstone_of_a_valid_store_without_a_derivable_task_cc18():
    def removal(event_id, type, activity=CMID):
        return {event_id: {"at": "2026-11-05T09:00:00Z", "activity": activity, "type": type}}
    stores = {KEY: (OPENS,)}  # stores: key → events of the valid stores
    name = tasks.task_name(KEY, CMID) + ".ics"
    assert tasks.released({KEY: removal("panda:event:1", "submission")}, stores, set()) == {name}
    assert tasks.released({KEY: removal("panda:event:1", "closes")}, stores, set()) == {name}
    for type in ("opens", "cutoff", "grading-opens", "grading-closes"):
        assert tasks.released({KEY: removal("panda:event:1", type)}, stores, set()) == set()
    assert tasks.released({KEY: removal("panda:event:1", "submission")}, stores, {(KEY, CMID)}) == set()
    assert tasks.released({KEY: removal("panda:event:1", "submission")}, {}, set()) == set()  # store missing/invalid
    assert tasks.released({KEY: removal("panda:event:1", "submission")}, {KEY: (DUE,)}, set()) == set()
    assert tasks.released({KEY: removal("panda:event:1", "submission", None)}, stores, set()) == set()


@pytest.mark.parametrize("left", [
    event(999, EventType.SUBMISSION, Unknown("später")),  # the successor of a replacement, time unknown (CCI-R1)
    event(999, EventType.CLOSES, Unknown("später")),
    event(999, EventType.SUBMISSION, at(21), url=None),  # a due event the module rule does not count
], ids=["submission_unknown", "closes_unknown", "without_url"])
def test_no_d1t_while_any_due_event_of_the_activity_stays_in_the_store_cci_r1(left):
    """Code review round 1, CCI-R1: a tombstone of a replaced due event never deletes the task while another due
    event of the same activity is still in the store, also when it gives no task (D3 never reaches tasks)."""
    tombstone = {KEY: {f"panda:cm:{CMID}:submission": {"at": "2026-11-05T09:00:00Z", "activity": CMID,
                                                        "type": "submission"}}}
    assert derive([left, OPENS]) == {}
    assert tasks.released(tombstone, {KEY: (left, OPENS)}, set()) == set()
    assert tasks.released(tombstone, {KEY: (OPENS,)}, set()) == {tasks.task_name(KEY, CMID) + ".ics"}


# CT7, CT8 (plan calendar-tweaks §4; D343, D348): registration phases of a general store as tasks

GENERAL = "general-WS2026-27"
PHASE_ID = "rules:WS2026-27:lv-phase-2"


def phase(type=EventType.REGISTRATION, when=None, *, id=PHASE_ID, **kw):
    values = dict(id=id, source=Source.RULES, subsources=frozenset({Subsource.RULES}), type=type,
                  title="LV-An- und -Abmeldung, Phase 2", binding=False, attribution=Attribution.OPEN, fetched=FETCHED,
                  time=when or TimePoint(datetime(2026, 10, 1, 8, 0, tzinfo=BERLIN),
                                         datetime(2026, 10, 31, 23, 59, tzinfo=BERLIN)), scope="general")
    values.update(kw)
    return Event(**values)


def phase_task(event=None, marked=frozenset()):
    event = event or phase()
    found = tasks.derive({GENERAL: (event,)}, names(), {}, marked)
    assert list(found) == [(GENERAL, event.id)]
    return found[(GENERAL, event.id)]


def test_registration_task_properties_ct7():
    task = phase_task()
    v = vtodo(task, now=datetime(2026, 10, 5, tzinfo=UTC))
    assert v["DUE;TZID=Europe/Berlin"] == "20261031T235900" and v["DTSTART;TZID=Europe/Berlin"] == "20261001T080000"
    assert v["SUMMARY"] == "LV-An- und -Abmeldung\\, Phase 2" and v["CATEGORIES"] == "Allgemein"
    assert v["DESCRIPTION"] == "Ab: 01.10.2026 08:00\\nArt: Anmeldung\\nQuelle: Regel (unverbindlich)"
    assert v["STATUS"] == "NEEDS-ACTION" and "URL" not in v and "COMPLETED" not in v
    assert v["UID"] == tasks.task_name(GENERAL, PHASE_ID) + "@upb-sync"
    assert task.completed is None and not task.marked


def test_registration_task_as_a_date_ct7():
    v = vtodo(phase_task(phase(when=Date(date(2027, 3, 1), date(2027, 3, 12)))), now=datetime(2027, 3, 2, tzinfo=UTC))
    assert v["DUE;VALUE=DATE"] == "20270312" and v["DTSTART;VALUE=DATE"] == "20270301"
    assert v["DESCRIPTION"].startswith("Ab: 01.03.2027\\nArt: Anmeldung\\n")


def test_registration_without_an_end_is_due_at_its_start_ct7():
    v = vtodo(phase_task(phase(when=TimePoint(datetime(2026, 11, 20, 8, 0, tzinfo=BERLIN)))))
    assert v["DUE;TZID=Europe/Berlin"] == "20261120T080000" and not any(k.startswith("DTSTART") for k in v)


def test_registration_task_caveat_hint_link_and_other_source_ct7():
    caveat = phase(caveats=frozenset({Caveat.CUTOFF_DATE_UNCLEAR}),
                   when=TimePoint(datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN), ambiguous=True))
    description = vtodo(phase_task(caveat))["DESCRIPTION"]
    assert description.endswith("Art: Anmeldung\\nQuelle: Regel (unverbindlich)\\nVorbehalt: Stichtag unklar\\n"
                                "Hinweis: Uhrzeit in der Zeitumstellung mehrdeutig")
    link = "https://example.org/info"  # canonical under the link rule (test_ical)
    web = phase(id="uni-web:WS2026-27:registration", source=Source.UNI_WEB, subsources=frozenset({Subsource.UNI_WEB}),
                binding=True, url=link)
    v = vtodo(phase_task(web), now=datetime(2026, 10, 5, tzinfo=UTC))
    assert v["URL"] == link and v["DESCRIPTION"].endswith(f"Quelle: Uni-Web\\nLink: {link}")


@pytest.mark.parametrize("key, event", [
    (GENERAL, phase(EventType.DEREGISTRATION)),
    (GENERAL, phase(when=Unknown("irgendwann"))),
    (KEY, phase()),
    ("timetable-WS2026-27", phase()),
], ids=["deregistration", "unknown", "course_store", "timetable"])
def test_no_registration_task_ct7(key, event):
    assert tasks.derive({key: (event,)}, names(), {}, frozenset()) == {}


def test_registration_name_from_the_task_domain_apart_from_panda_tasks_ct7():
    n = hashlib.sha256(f"upb-sync-tasks-v1\0{GENERAL}\0{PHASE_ID}".encode()).hexdigest()[:32]
    assert tasks.task_name(GENERAL, PHASE_ID) == n
    assert n not in {tasks.task_name(k, c) for k in (KEY, GENERAL) for c in (CMID, CMID + 1, 3516728)}
    assert tasks.item(phase_task(), names(), SecretRegister(), NOW).name == n + ".ics"


def test_registration_prefix_before_the_start_and_digest_ct7():
    task = phase_task()
    before = datetime(2026, 10, 1, 5, 59, tzinfo=UTC)  # 07:59 in Berlin
    assert vtodo(task, now=before)["SUMMARY"] == "[ab 01.10.] LV-An- und -Abmeldung\\, Phase 2"
    assert tasks.started({(GENERAL, PHASE_ID): task}, before) == []
    assert tasks.started({(GENERAL, PHASE_ID): task}, datetime(2026, 10, 1, 6, 0, tzinfo=UTC)) == [
        tasks.task_name(GENERAL, PHASE_ID)]


def test_marked_registration_task_cancelled_never_completed_ct8():
    v = vtodo(phase_task(marked=frozenset({(GENERAL, PHASE_ID)})), now=datetime(2026, 10, 5, tzinfo=UTC))
    assert v["STATUS"] == "CANCELLED" and v["DESCRIPTION"].startswith("CANCELED\\nAb: 01.10.2026 08:00\\nArt: Anmeldung")


def test_registration_task_released_by_tombstone_or_without_task_ct8():
    name = tasks.task_name(GENERAL, PHASE_ID) + ".ics"
    removed = {GENERAL: {PHASE_ID: {"at": "2026-11-05T09:00:00Z", "activity": None, "type": "registration"}}}
    assert tasks.released(removed, {GENERAL: ()}, set()) == {name}  # (1) the valid store no longer holds it
    assert tasks.released(removed, {GENERAL: (phase(),)}, {(GENERAL, PHASE_ID)}) == set()  # back again
    assert tasks.released(removed, {}, set()) == set()  # store missing or invalid
    unknown = phase(when=Unknown("irgendwann"))
    assert tasks.without_task({GENERAL: (unknown,)}, set()) == {name}  # (3) in the store, but no task
    assert tasks.without_task({GENERAL: (phase(EventType.DEREGISTRATION),)}, set()) == {name}
    assert tasks.without_task({GENERAL: (phase(),)}, {(GENERAL, PHASE_ID)}) == set()
    assert tasks.without_task({KEY: (DUE,)}, set()) == set()  # PANDA tasks keep their own rules (CCI-R1)


# CT9–CT11 (plan calendar-tweaks §6; D345–D347): reminders of open tasks

def alarms(task, now=NOW, activities=None):
    """(TRIGGER value, DESCRIPTION value) per VALARM, in body order; checks the exact form of each block."""
    text = tasks.body(task, names(activities), SecretRegister(), now).decode()
    found = text.replace("\r\n ", "").split("\r\n")
    result, i = [], 0
    while "BEGIN:VALARM" in found[i:]:
        i = found.index("BEGIN:VALARM", i)
        block = found[i:i + 5]
        assert block[0] == "BEGIN:VALARM" and block[1] == "ACTION:DISPLAY" and block[4] == "END:VALARM", block
        assert block[2].startswith("TRIGGER;VALUE=DATE-TIME:") and block[2].endswith("Z") and block[3].startswith(
            "DESCRIPTION:"), block
        result.append((block[2].split(":", 1)[1], block[3].split(":", 1)[1]))
        i += 5
    return result


def triggers(task, now=NOW, activities=None):
    return [t for t, _ in alarms(task, now, activities)]


def reminders(task, days):
    """The TRIGGER values of the body for `days` (plan env-options §E), every reminder of the rule."""
    return [f"{t:%Y%m%dT%H%M%SZ}" for t in tasks.alarms(task, days)]


EARLY = datetime(2026, 11, 1, tzinfo=UTC)


def test_one_reminder_n_days_before_due_whatever_the_start_eo_e1():
    """Plan env-options §E (D589): exactly one reminder, F − N × 24 h for a point in time (F 20.11. 22:59Z); the
    start of the task, the span and the halfway point play no part any more."""
    for days in (1, 2, 7, 30):
        expected = [f"{datetime(2026, 11, 20, 22, 59, tzinfo=UTC) - timedelta(days=days):%Y%m%dT%H%M%SZ}"]
        for events in ([DUE], [DUE, OPENS], [DUE, event(2, EventType.OPENS, at(19, 23, 59))]):
            assert reminders(only(events), days) == expected, (days, events)


def test_a_date_counts_as_eight_in_berlin_on_the_day_n_days_before_eo_e2():
    due = event(1, EventType.SUBMISSION, Date(date(2026, 11, 18), date(2026, 11, 20)))
    assert reminders(only([due]), 1) == ["20261119T070000Z"] and reminders(only([due]), 5) == ["20261115T070000Z"]
    summer = event(1, EventType.SUBMISSION, Date(date(2027, 7, 15), date(2027, 7, 15)))
    assert reminders(only([summer]), 1) == ["20270714T060000Z"]
    changeover = event(1, EventType.SUBMISSION, Date(date(2026, 10, 28), date(2026, 10, 28)))  # CET, CEST before
    assert reminders(only([changeover]), 7) == ["20261021T060000Z"]  # 08:00 CEST on the 21st


def test_a_point_in_time_counts_24_hours_per_day_across_the_changeover_eo_e3():
    due = event(1, EventType.SUBMISSION, TimePoint(datetime(2026, 10, 28, 10, 0, tzinfo=BERLIN)))  # 09:00Z
    assert reminders(only([due]), 7) == ["20261021T090000Z"]  # 11:00 CEST: F − 7 × 24 h, not the wall clock


def test_zero_days_gives_no_reminder_eo_e4():
    for events in ([DUE], [DUE, OPENS]):
        assert reminders(only(events), 0) == [] and tasks.alarms(only(events), 0) == []
    assert b"VALARM" not in tasks.body(only([DUE]), names(), SecretRegister(), EARLY, reminder_days=0)


def test_registration_task_reminder_eo_e5():
    # F 31.10. 23:59 CET = 22:59Z; the start 01.10. plays no part
    assert reminders(phase_task(), 1) == ["20261030T225900Z"]
    assert reminders(phase_task(), 3) == ["20261028T225900Z"]


def test_the_default_is_one_day_eo_e6():
    assert tasks.DEFAULT_REMINDER_DAYS == 1
    assert tasks.alarms(only([DUE])) == tasks.alarms(only([DUE]), 1)
    assert triggers(only([DUE, OPENS]), EARLY) == ["20261119T225900Z"]


def test_completed_and_marked_tasks_have_no_reminders_ct9():
    activities = {str(CMID): {"url": url(), "name": "Blatt 1", "submitted": "2026-11-04T08:12:00Z"}}  # whatever N
    assert alarms(only([DUE, OPENS], activities=activities), EARLY, activities) == []
    assert alarms(only([DUE, OPENS], marked=frozenset({(KEY, DUE.id)})), EARLY) == []
    assert alarms(phase_task(marked=frozenset({(GENERAL, PHASE_ID)})), datetime(2026, 9, 1, tzinfo=UTC)) == []


def test_form_order_and_text_without_prefix_ct10():
    task = only([DUE, OPENS], activities={str(CMID): {"url": url(), "name": "Blatt 1, Teil; A" + " lang" * 20}})
    payload = tasks.body(task, names({str(CMID): {"url": url(), "name": "Blatt 1, Teil; A" + " lang" * 20}}),
                         SecretRegister(), EARLY)
    text = payload.decode()
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n")) and "\n" not in text.replace("\r\n", "")
    found = alarms(task, EARLY, {str(CMID): {"url": url(), "name": "Blatt 1, Teil; A" + " lang" * 20}})
    assert [d for _, d in found] == ["Real World Crypto: Blatt 1\\, Teil\\; A" + " lang" * 20]
    assert "[ab" in vtodo(task, EARLY, {str(CMID): {"url": url(), "name": "x"}})["SUMMARY"]
    lines = text.replace("\r\n ", "").split("\r\n")
    assert lines.index("STATUS:NEEDS-ACTION") < lines.index("BEGIN:VALARM")
    assert lines[lines.index("END:VTODO") - 1] == "END:VALARM"
    assert [t for t, _ in found] == sorted(t for t, _ in found)
    for word in ("AUDIO", "EMAIL", "REPEAT", "DURATION", "ATTACH", "ATTENDEE", "ACKNOWLEDGED", "RELATED-TO",
                 "PROXIMITY", "RELATED="):
        assert word not in text
    assert text.count("UID:") == 1


def test_reminder_instants_sorted_and_unique_ct10():
    for events in ([DUE], [DUE, OPENS], [DUE, event(2, EventType.OPENS, at(19, 23, 59))]):
        found = tasks.alarms(only(events))
        assert found == sorted(set(found)) and all(t.tzinfo is UTC for t in found)


def test_reminders_in_the_past_are_left_out_ct11():
    single = only([DUE])  # N = 1: 19.11. 22:59Z
    assert triggers(single, datetime(2026, 11, 19, 22, 58, tzinfo=UTC)) == ["20261119T225900Z"]
    assert triggers(single, datetime(2026, 11, 19, 23, 0, tzinfo=UTC)) == []
    assert triggers(single, EARLY) == ["20261119T225900Z"]


def test_comparison_hash_keeps_every_reminder_ct11():
    start = event(2, EventType.OPENS, Date(date(2026, 11, 10), date(2026, 11, 10)))  # prefix ends at 00:00
    task = only([DUE, start])
    times = [datetime(2026, 11, 10, 1, 0, tzinfo=UTC), datetime(2026, 11, 10, 8, 0, tzinfo=UTC),
            datetime(2026, 11, 20, tzinfo=UTC)]  # before the start, after it, after the reminder
    found = [tasks.item(task, names(), SecretRegister(), now) for now in times]
    assert len({i.sha256 for i in found}) == 1
    assert [i.body.count(b"BEGIN:VALARM") for i in found] == [1, 1, 0]
    every = tasks.body(task, names(), SecretRegister(), times[2], every_alarm=True)
    assert found[0].sha256 == ical.content_sha256(every) and every.count(b"BEGIN:VALARM") == 1


def test_another_number_of_days_changes_the_content_hash_eo_e7():
    task = only([DUE])
    hashes = {days: tasks.item(task, names(), SecretRegister(), EARLY, reminder_days=days).sha256 for days in (0, 1, 2)}
    assert len(set(hashes.values())) == 3
    assert hashes[1] == tasks.item(task, names(), SecretRegister(), EARLY).sha256


# KC1 (plan keep-checkmarks, D592): the user's checkmark survives an update

OPEN = b"BEGIN:VCALENDAR\r\nBEGIN:VTODO\r\nUID:x\r\nSTATUS:NEEDS-ACTION\r\nBEGIN:VALARM\r\nACTION:DISPLAY\r\n" \
       b"TRIGGER;VALUE=DATE-TIME:20261119T090000Z\r\nEND:VALARM\r\nEND:VTODO\r\nEND:VCALENDAR\r\n"


def calendar_of(*lines):
    return b"BEGIN:VCALENDAR\r\nBEGIN:VTODO\r\n" + b"".join(l + b"\r\n" for l in lines) + b"END:VTODO\r\nEND:VCALENDAR\r\n"


@pytest.mark.parametrize("server, expected", [
    (calendar_of(b"STATUS:COMPLETED", b"COMPLETED:20261110T120000Z"), "20261110T120000Z"),
    (calendar_of(b"STATUS:COMPLETED", b"COMPLETED:2026-11-10"), "20261105T093000Z"),
    (calendar_of(b"STATUS:COMPLETED"), "20261105T093000Z"),  # no time: now
    (calendar_of(b"STATUS:COMPLETED", b"COMPLETED:2026111", b" 0T120000Z"), "20261110T120000Z"),
    (calendar_of(b"STATUS:NEEDS-ACTION"), None),
    (calendar_of(b"STATUS:CANCELLED"), None),
    (calendar_of(b"DESCRIPTION:STATUS:COMPLETED"), None),
    (calendar_of(b"STATUS:NEEDS-ACTION", b"BEGIN:VALARM", b"STATUS:COMPLETED", b"END:VALARM"), None),  # not of the task
])
def test_checkmark_stamp_of_the_server_version_kc1(server, expected):
    assert tasks.checkmark(server, NOW) == expected


@pytest.mark.parametrize("server", [
    b"", b"<html><body>Login</body></html>", b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n",
    b"BEGIN:VTODO\r\nSTATUS:COMPLETED\r\nEND:VTODO\r\n", b"\xff\xfe\x00",
    # round 2: lines of the right kind in the wrong structure
    b"BEGIN:VCALENDAR\r\nBEGIN:VTODO\r\nSTATUS:COMPLETED\r\nEND:VCALENDAR\r\nEND:VTODO\r\n",
    b"BEGIN:VTODO\r\nBEGIN:VCALENDAR\r\nSTATUS:COMPLETED\r\nEND:VCALENDAR\r\nEND:VTODO\r\n",
    b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nBEGIN:VTODO\r\nSTATUS:COMPLETED\r\nEND:VTODO\r\nEND:VEVENT\r\n"
    b"END:VCALENDAR\r\n",
    calendar_of(b"STATUS:COMPLETED") + b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n",
    b"BEGIN:VCALENDAR\r\nBEGIN:VTODO\r\nEND:VTODO\r\nBEGIN:VTODO\r\nEND:VTODO\r\nEND:VCALENDAR\r\n",  # two VTODO
    calendar_of(b"STATUS:COMPLETED", b"STATUS:NEEDS-ACTION"),  # a duplicate property
])
def test_checkmark_of_something_that_is_no_task_is_an_error_kc_r1(server):
    """KC-R1: a reply that is no calendar with a VTODO says nothing about the checkmark: never read as open."""
    with pytest.raises(ValueError):
        tasks.checkmark(server, NOW)


def test_with_checkmark_completes_an_open_body_and_drops_the_reminders_kc1():
    done = tasks.with_checkmark(OPEN, "20261110T120000Z")
    assert b"\r\nSTATUS:COMPLETED\r\nCOMPLETED:20261110T120000Z\r\nPERCENT-COMPLETE:100\r\n" in done
    assert b"NEEDS-ACTION" not in done and b"VALARM" not in done and b"TRIGGER" not in done
    assert done.startswith(b"BEGIN:VCALENDAR\r\n") and done.endswith(b"END:VCALENDAR\r\n")


def test_with_checkmark_leaves_a_completed_or_cancelled_body_kc1():
    for status in (b"COMPLETED", b"CANCELLED"):
        body = OPEN.replace(b"NEEDS-ACTION", status)
        assert tasks.with_checkmark(body, "20261110T120000Z") == body
