"""CS5 (plan calendar-sync §5; D99, D104): event → VEVENT resource."""

import hashlib
from datetime import UTC, date, datetime, timedelta

import pytest

from upb_sync_core.events.model import (Attribution, Caveat, Date, Event, EventType, Source, Subsource, TimePoint,
                                        Unknown)
from upb_sync_core.events.times import BERLIN
from upb_sync_core.secret.register import SecretRegister
from upb_sync_calendar_sync import ical

NOW = datetime(2026, 11, 5, 9, 30, tzinfo=UTC)
FETCHED = datetime(2026, 11, 1, tzinfo=UTC)
NAMES = ical.Names(
    courses={"72243": {"path": "data/WS2026-27/Real World Crypto", "url": "https://panda.uni-paderborn.de/course/view.php?id=72243"}},
    activities={"3516727": {"url": "https://panda.uni-paderborn.de/mod/assign/view.php?id=3516727"}})


def event(**kw):
    values = dict(id="panda:event:1", source=Source.PANDA, subsources=frozenset({Subsource.PANDA_ICS}),
                  type=EventType.SUBMISSION, title="Exercise 01",
                  time=TimePoint(datetime(2026, 11, 20, 23, 59, tzinfo=BERLIN)), binding=True,
                  attribution=Attribution.SAFE, fetched=FETCHED)
    values.update(kw)
    return Event(**values)


def lines(payload: bytes) -> list[str]:
    text = payload.decode("utf-8")
    assert text.endswith("\r\n") and "\n" not in text.replace("\r\n", "")
    return text.replace("\r\n ", "").split("\r\n")[:-1]


def vevent(payload: bytes) -> dict:
    found = lines(payload)
    start, end = found.index("BEGIN:VEVENT"), found.index("END:VEVENT")
    result = {}
    for line in found[start + 1:end]:
        name, _, value = line.partition(":")
        result[name] = value
    return result


def body(key="course-72243", **kw):
    return ical.body(key, event(**kw), NAMES, SecretRegister(), NOW)


def test_calendar_frame_one_vevent_with_vtimezone_without_method():
    found = lines(body())
    assert found[:4] == ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//upb-sync//calendar-sync//EN", "CALSCALE:GREGORIAN"]
    assert found[-1] == "END:VCALENDAR" and found.count("BEGIN:VEVENT") == 1 and found.count("BEGIN:VTIMEZONE") == 1
    assert not any(l.startswith("METHOD") for l in found)


def test_uid_and_name_stable_and_distinct_per_inventory():
    name = hashlib.sha256("upb-sync-calendar-v1\0course-72243\0panda:event:1".encode()).hexdigest()[:32]
    assert ical.item_name("course-72243", "panda:event:1") == name
    assert vevent(body())["UID"] == f"{name}@upb-sync"
    assert ical.item_name("general-WS2026-27", "panda:event:1") != name
    assert ical.item_name("course-72243", "panda:event:2") != name
    assert ical.item("course-72243", event(), NAMES, SecretRegister(), NOW).name == name + ".ics"


def test_time_point_with_tzid_and_end_only_after_start():
    v = vevent(body(type=EventType.COURSE_EVENT, time=TimePoint(datetime(2026, 11, 20, 10, 0, tzinfo=BERLIN),
                                                               datetime(2026, 11, 20, 12, 0, tzinfo=BERLIN))))
    assert v["DTSTART;TZID=Europe/Berlin"] == "20261120T100000" and v["DTEND;TZID=Europe/Berlin"] == "20261120T120000"
    v = vevent(body())
    assert v["DTSTART;TZID=Europe/Berlin"] == "20261120T235900" and not any(k.startswith("DTEND") for k in v)
    same = datetime(2026, 11, 20, 10, 0, tzinfo=BERLIN)
    assert not any(k.startswith("DTEND") for k in vevent(body(type=EventType.COURSE_EVENT, time=TimePoint(same, same))))
    assert v["TRANSP"] == "TRANSPARENT"  # CT1: a point in time is free


def test_date_all_day_with_exclusive_end_and_transparent():
    v = vevent(body(time=Date(date(2026, 10, 12), date(2027, 2, 5))))
    assert v["DTSTART;VALUE=DATE"] == "20261012" and v["DTEND;VALUE=DATE"] == "20270206" and v["TRANSP"] == "TRANSPARENT"
    v = vevent(body(time=Date(date(2026, 12, 31), date(2026, 12, 31))))
    assert v["DTEND;VALUE=DATE"] == "20270101"


def test_ambiguous_local_time_is_the_earlier_offset_with_a_hint():
    first = datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN, fold=0)  # +02:00, the first occurrence
    v = vevent(body(time=TimePoint(first, ambiguous=True)))
    assert v["DTSTART;TZID=Europe/Berlin"] == "20261025T023000"
    assert "Hinweis: Uhrzeit in der Zeitumstellung mehrdeutig" in v["DESCRIPTION"]
    second = datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN, fold=1)  # +01:00: the local form would mean the first
    assert vevent(body(time=TimePoint(second)))["DTSTART"] == "20261025T013000Z"


def test_vtimezone_rule_equals_zoneinfo_for_every_hour_2000_to_2040():
    hour = datetime(2000, 1, 1, tzinfo=UTC)
    end = datetime(2041, 1, 1, tzinfo=UTC)
    while hour < end:
        local = hour.astimezone(BERLIN)
        naive = local.replace(tzinfo=None)
        expected = local.utcoffset()
        if local.fold == 0:  # the doubled hour's second occurrence is written in UTC (test above)
            assert ical.rule_offset(naive) == expected, hour
        assert ical._date_time(hour).endswith("Z") == (local.fold == 1 and ical.rule_offset(naive) != expected), hour
        hour += timedelta(hours=1)


def test_before_1996_in_utc():
    old = datetime(1990, 10, 10, 12, 0, tzinfo=BERLIN)  # zoneinfo: DST ended on the last Sunday in September
    assert old.utcoffset() == timedelta(hours=1) and ical.rule_offset(old.replace(tzinfo=None)) == timedelta(hours=2)
    assert vevent(body(time=TimePoint(old)))["DTSTART"] == "19901010T110000Z"


def test_unknown_skipped():
    assert body(time=Unknown("irgendwann")) is None
    assert ical.item("course-72243", event(time=Unknown("irgendwann")), NAMES, SecretRegister(), NOW) is None


def test_summary_categories_location_url_description_status():
    v = vevent(body(caveats=frozenset({Caveat.CUTOFF_DATE_UNCLEAR, Caveat.ID_PROVISIONAL}), location="Raum E2.122",
                    activity=3516727, course=72243))
    assert v["SUMMARY"] == "Real World Crypto: Exercise 01"
    assert v["CATEGORIES"] == "Real World Crypto" and v["LOCATION"] == "Raum E2.122"
    assert v["URL"] == "https://panda.uni-paderborn.de/mod/assign/view.php?id=3516727"
    assert v["DESCRIPTION"] == ("Art: Abgabe\\nKurs: Real World Crypto\\nQuelle: PANDA\\nVorbehalt: Stichtag unklar\\n"
                                "Vorbehalt: ID vorläufig\\nLink: https://panda.uni-paderborn.de/mod/assign/view.php?id=3516727")
    assert "STATUS" not in v
    v = vevent(body("general-WS2026-27", id="rules:WS2026-27:r1:x", source=Source.RULES,
                    subsources=frozenset({Subsource.RULES}), type=EventType.REGISTRATION, binding=False))
    assert v["SUMMARY"] == "Exercise 01" and v["CATEGORIES"] == "Allgemein" and v["STATUS"] == "TENTATIVE"
    assert "Quelle: Regel (unverbindlich)" in v["DESCRIPTION"] and "URL" not in v
    v = vevent(body("timetable-WS2026-27", id="paul:session:abc", source=Source.PAUL,
                    subsources=frozenset({Subsource.PAUL_ICS}), type=EventType.COURSE_EVENT))
    assert v["CATEGORIES"] == "Stundenplan" and "Quelle: PAUL" in v["DESCRIPTION"]
    v = vevent(body("course-999"))
    assert v["SUMMARY"] == "Exercise 01" and v["CATEGORIES"] == "Kurs 999"


def test_url_fallback_to_the_course_and_only_canonical():
    assert vevent(body(course=72243))["URL"] == "https://panda.uni-paderborn.de/course/view.php?id=72243"
    assert "URL" not in vevent(body(url="https://panda.uni-paderborn.de/course/view.php?id=1&sesskey=abc"))
    assert vevent(body(url="https://example.org/info"))["URL"] == "https://example.org/info"


@pytest.mark.parametrize("value, escaped", [
    ("a,b;c\\d", "a\\,b\\;c\\\\d"), ("Zeile1\nZeile2", "Zeile1\\nZeile2"), ("x\r\ny", "x\\ny"),
])
def test_text_escaping(value, escaped):
    assert vevent(body(title=value))["SUMMARY"] == "Real World Crypto: " + escaped


def test_folding_at_75_octets_without_splitting_utf8():
    payload = body(title="ü" * 200 + "a" * 30)
    for line in payload.split(b"\r\n"):
        assert len(line) <= 75
        line.decode("utf-8")  # no line ends inside a character
    assert vevent(payload)["SUMMARY"] == "Real World Crypto: " + "ü" * 200 + "a" * 30


def test_deterministic_up_to_dtstamp_and_hash_ignores_it():
    a = ical.body("course-72243", event(), NAMES, SecretRegister(), NOW)
    b = ical.body("course-72243", event(), NAMES, SecretRegister(), NOW + timedelta(days=3))
    assert a != b and ical.content_sha256(a) == ical.content_sha256(b)
    assert [l for l in lines(a) if not l.startswith(("DTSTAMP", "LAST-MODIFIED"))] == \
        [l for l in lines(b) if not l.startswith(("DTSTAMP", "LAST-MODIFIED"))]
    assert ical.content_sha256(body(title="other")) != ical.content_sha256(a)


def test_body_over_64_kib_skipped():
    assert body(title="x" * (70 * 1024)) is None


def test_synthetic_secret_in_the_title_never_becomes_an_item():
    register = SecretRegister()
    register.remember("synthetic-secret-value")
    with pytest.raises(ical.SecretInBody):
        ical.item("course-72243", event(title="see synthetic-secret-value"), NAMES, register, NOW)


def test_mkcalendar_body_names_vevent_and_the_timezone():
    k2 = ical.mkcalendar_body("UPB Sync").decode()
    assert "<D:displayname>UPB Sync</D:displayname>" in k2 and '<C:comp name="VEVENT"/>' in k2
    assert "TZID:Europe/Berlin" in k2 and "<C:calendar-timezone>" in k2


# CC9 (plan calendar-confirmation §5.2; D311, D312): a deferred event carries STATUS:CANCELLED and the first
# description line CANCELED; an unmarked event keeps the bytes of the body before the package

# CT16 (plan calendar-tweaks §7): the golden bodies after the package. "date_location" (an all-day event) keeps its
# digest from before the package (byte-equal, plan §3.3); "plain" and "caveats" gain TRANSP:TRANSPARENT, "tentative"
# (a phase with a time) becomes an all-day bar with the line `Ab: …`.
GOLDEN = {
    "plain": ({}, "3a338b3dfbc89fb65dc74ea7c7b01174aabecd4929cb874dd73cfd86f398a07f"),
    "tentative": (dict(key="general-WS2026-27", id="rules:WS2026-27:lv-phase-1", source=Source.RULES,
                       subsources=frozenset({Subsource.RULES}), type=EventType.REGISTRATION, binding=False),
                  "ff90eb488e14886ca68beecc554a20924e2976d6a9ad082c129d3aa713732063"),
    "date_location": (dict(time=Date(date(2026, 10, 12), date(2027, 2, 5)), location="H 1, Raum; 2",
                           activity=3516727, course=72243),
                      "1602d4557503be1dd8b5e5bb6574581ba40d4dd7f2c3826aa83c673cf3e64ea9"),
    "caveats": (dict(key="general-WS2026-27", caveats=frozenset({Caveat.ID_PROVISIONAL}), title="Lange " * 30),
                "6c5cbd8efdd75282c8c04291e10109a4dc6f58e948a577ed5e3977981c5032d6"),
    "appointment": (dict(type=EventType.EXAM, time=TimePoint(datetime(2026, 11, 20, 10, 0, tzinfo=BERLIN),
                                                             datetime(2026, 11, 20, 12, 0, tzinfo=BERLIN))),
                    "025bdba353800f5283da17237c22c09c7f5c238690b8ae703b4658c88c2eeabc"),
}


@pytest.mark.parametrize("case", sorted(GOLDEN))
def test_unmarked_body_byte_equal_to_the_golden_body_cc9(case):
    kw, digest = GOLDEN[case]
    assert hashlib.sha256(body(**kw)).hexdigest() == digest
    key = kw.pop("key", "course-72243")
    assert ical.body(key, event(**kw), NAMES, SecretRegister(), NOW, marked=False) == body(key, **kw)


@pytest.mark.parametrize("case", sorted(GOLDEN))
def test_marked_body_status_cancelled_once_and_description_starts_with_canceled_cc9(case):
    kw, _ = GOLDEN[case]
    key = kw.pop("key", "course-72243")
    plain = ical.body(key, event(**kw), NAMES, SecretRegister(), NOW)
    marked = ical.body(key, event(**kw), NAMES, SecretRegister(), NOW, marked=True)
    found = lines(marked)
    assert [l for l in found if l.startswith("STATUS")] == ["STATUS:CANCELLED"]
    v, before = vevent(marked), vevent(plain)
    assert v["DESCRIPTION"] == "CANCELED\\n" + before["DESCRIPTION"]
    assert {k: x for k, x in v.items() if k not in ("DESCRIPTION", "STATUS")} == {
        k: x for k, x in before.items() if k not in ("DESCRIPTION", "STATUS")}
    assert all(len(l.encode()) <= 75 for l in marked.decode().split("\r\n")) and b"\n" not in marked.replace(b"\r\n", b"")
    assert marked == ical.body(key, event(**kw), NAMES, SecretRegister(), NOW, marked=True)  # deterministic
    assert ical.content_sha256(marked) != ical.content_sha256(plain)


def test_marked_item_carries_the_marker_cc9():
    plain = ical.item("course-72243", event(), NAMES, SecretRegister(), NOW)
    marked = ical.item("course-72243", event(), NAMES, SecretRegister(), NOW, marked=True)
    assert marked.name == plain.name and marked.sha256 != plain.sha256 and b"STATUS:CANCELLED\r\n" in marked.body


# CT1–CT3 (plan calendar-tweaks §3.1; D340, D343, D344, D350): busy only for an appointment with a duration; deadlines
# as a point in time; phases as an all-day free bar.

H10 = datetime(2026, 11, 20, 10, 0, tzinfo=BERLIN)
H12 = datetime(2026, 11, 20, 12, 0, tzinfo=BERLIN)
APPOINTMENTS = (EventType.COURSE_EVENT, EventType.EXAM, EventType.START, EventType.OTHER)
DEADLINES = (EventType.SUBMISSION, EventType.OPENS, EventType.CLOSES, EventType.CUTOFF, EventType.GRADING_OPENS,
             EventType.GRADING_CLOSES)
PHASES = (EventType.REGISTRATION, EventType.DEREGISTRATION)


def transp(payload):
    found = [l for l in lines(payload) if l.startswith("TRANSP")]
    assert len(found) == 1, found
    return found[0].split(":", 1)[1]


def dt_keys(payload):
    return {k: x for k, x in vevent(payload).items() if k.startswith(("DTSTART", "DTEND"))}


@pytest.mark.parametrize("type_", APPOINTMENTS)
def test_appointment_with_a_duration_is_busy_ct1(type_):
    payload = body(type=type_, time=TimePoint(H10, H12))
    assert dt_keys(payload) == {"DTSTART;TZID=Europe/Berlin": "20261120T100000",
                                "DTEND;TZID=Europe/Berlin": "20261120T120000"}
    assert transp(payload) == "OPAQUE"


@pytest.mark.parametrize("type_", APPOINTMENTS)
@pytest.mark.parametrize("time", [TimePoint(H10), TimePoint(H10, H10)])
def test_appointment_without_a_duration_is_a_free_point_ct1(type_, time):
    payload = body(type=type_, time=time)
    assert dt_keys(payload) == {"DTSTART;TZID=Europe/Berlin": "20261120T100000"}
    assert transp(payload) == "TRANSPARENT"


@pytest.mark.parametrize("type_", APPOINTMENTS + DEADLINES + (EventType.LECTURE_FREE,))
def test_every_date_is_all_day_and_free_ct1(type_):
    """An exam only with a date is free as well (D350, F-CT2)."""
    payload = body(type=type_, time=Date(date(2026, 11, 20), date(2026, 11, 21)))
    assert dt_keys(payload) == {"DTSTART;VALUE=DATE": "20261120", "DTEND;VALUE=DATE": "20261122"}
    assert transp(payload) == "TRANSPARENT"


def test_transp_after_status_once_per_body_ct1():
    rule = dict(id="rules:WS2026-27:x", source=Source.RULES, subsources=frozenset({Subsource.RULES}), binding=False)
    for kw in ({}, rule, dict(type=EventType.EXAM, time=TimePoint(H10, H12))):
        found = lines(body(**kw))
        assert found.index([l for l in found if l.startswith("TRANSP")][0]) == found.index("END:VEVENT") - 1
    found = lines(ical.body("course-72243", event(**rule), NAMES, SecretRegister(), NOW, marked=True))
    assert found[found.index("END:VEVENT") - 2:found.index("END:VEVENT")] == ["STATUS:CANCELLED", "TRANSP:TRANSPARENT"]


@pytest.mark.parametrize("type_", DEADLINES)
def test_deadline_with_an_end_is_a_point_in_time_ct2(type_):
    payload = body(type=type_, time=TimePoint(H10, H12))
    assert dt_keys(payload) == {"DTSTART;TZID=Europe/Berlin": "20261120T100000"}
    assert transp(payload) == "TRANSPARENT"


def phase(type_=EventType.REGISTRATION, **kw):
    values = dict(key="general-WS2026-27", id="rules:WS2026-27:lv-phase-1", source=Source.RULES,
                  subsources=frozenset({Subsource.RULES}), type=type_, binding=False, title="LV-Phase 1")
    values.update(kw)
    return body(**values)


@pytest.mark.parametrize("type_", PHASES)
def test_phase_with_times_is_an_all_day_bar_with_its_period_ct3(type_):
    payload = phase(type_, time=TimePoint(datetime(2026, 8, 17, 8, 0, tzinfo=BERLIN),
                                          datetime(2026, 9, 15, 23, 59, tzinfo=BERLIN)))
    assert dt_keys(payload) == {"DTSTART;VALUE=DATE": "20260817", "DTEND;VALUE=DATE": "20260916"}
    assert transp(payload) == "TRANSPARENT"
    label = "Anmeldung" if type_ is EventType.REGISTRATION else "Abmeldung"
    assert vevent(payload)["DESCRIPTION"] == (f"Art: {label}\\nZeitraum: 17.08.2026 08:00 – 15.09.2026 23:59\\n"
                                              "Quelle: Regel (unverbindlich)")


def test_phase_without_an_end_is_one_day_from_its_start_ct3():
    payload = phase(time=TimePoint(datetime(2026, 8, 17, 8, 0, tzinfo=BERLIN)))
    assert dt_keys(payload) == {"DTSTART;VALUE=DATE": "20260817", "DTEND;VALUE=DATE": "20260818"}
    assert vevent(payload)["DESCRIPTION"].split("\\n")[:2] == ["Art: Anmeldung", "Ab: 17.08.2026 08:00"]


def test_phase_as_a_date_has_no_period_line_ct3():
    payload = phase(time=Date(date(2026, 10, 22), date(2026, 11, 26)))
    assert dt_keys(payload) == {"DTSTART;VALUE=DATE": "20261022", "DTEND;VALUE=DATE": "20261127"}
    assert "Zeitraum" not in vevent(payload)["DESCRIPTION"] and "Ab:" not in vevent(payload)["DESCRIPTION"]
    one_day = phase(EventType.DEREGISTRATION, time=Date(date(2027, 2, 7), date(2027, 2, 7)))  # T−2
    assert dt_keys(one_day) == {"DTSTART;VALUE=DATE": "20270207", "DTEND;VALUE=DATE": "20270208"}


def test_phase_days_in_berlin_also_on_a_utc_evening_ct3():
    payload = phase(time=TimePoint(datetime(2026, 10, 31, 23, 30, tzinfo=UTC).astimezone(BERLIN),
                                   datetime(2026, 12, 31, 23, 30, tzinfo=UTC).astimezone(BERLIN)))
    assert dt_keys(payload) == {"DTSTART;VALUE=DATE": "20261101", "DTEND;VALUE=DATE": "20270102"}
    assert "Zeitraum: 01.11.2026 00:30 – 01.01.2027 00:30" in vevent(payload)["DESCRIPTION"]


def test_marked_phase_keeps_bar_and_cancels_ct3():
    payload = ical.body("general-WS2026-27", event(type=EventType.REGISTRATION, binding=False, source=Source.RULES,
                                                   id="rules:WS2026-27:lv-phase-1",
                                                   subsources=frozenset({Subsource.RULES}),
                                                   time=TimePoint(H10, H12 + timedelta(days=3))),
                        NAMES, SecretRegister(), NOW, marked=True)
    v = vevent(payload)
    assert v["STATUS"] == "CANCELLED" and v["DTSTART;VALUE=DATE"] == "20261120" and v["DTEND;VALUE=DATE"] == "20261124"
    assert v["DESCRIPTION"].startswith("CANCELED\\nArt: Anmeldung\\nZeitraum: 20.11.2026 10:00 – 23.11.2026 12:00")


# CT4, CT5 (plan calendar-tweaks §3.1, §3.2; D341): no resource for a semester, two markers for the lecture period;
# the three possible names of an event

LECTURE = dict(id="uni-web:WS2026-27:lecture-period", source=Source.UNI_WEB, subsources=frozenset({Subsource.UNI_WEB}),
               type=EventType.LECTURE_PERIOD, title="Vorlesungszeit*", time=Date(date(2026, 10, 12), date(2027, 2, 5)))
GENERAL = "general-WS2026-27"


def items(key=GENERAL, marked=False, **kw):
    return ical.items(key, event(**kw), NAMES, SecretRegister(), NOW, marked=marked)


@pytest.mark.parametrize("time", [Date(date(2026, 10, 1), date(2027, 3, 31)), TimePoint(H10, H12)])
def test_semester_gives_no_resource_ct4(time):
    assert items(**{**LECTURE, "id": "uni-web:WS2026-27:semester", "type": EventType.SEMESTER, "time": time}) == []


def test_lecture_period_gives_two_all_day_markers_ct4():
    begin, end = items(**LECTURE)
    assert begin.name == ical.marker_name(GENERAL, LECTURE["id"], "begin") + ".ics"
    assert end.name == ical.marker_name(GENERAL, LECTURE["id"], "end") + ".ics"
    assert begin.key == end.key == GENERAL
    for found, title, first in ((begin, "Vorlesungsbeginn", "20261012"), (end, "Vorlesungsende", "20270205")):
        v = vevent(found.body)
        assert v["UID"] == found.name.removesuffix(".ics") + "@upb-sync"
        assert v["SUMMARY"] == title and v["CATEGORIES"] == "Allgemein" and "STATUS" not in v
        assert dt_keys(found.body) == {"DTSTART;VALUE=DATE": first,
                                       "DTEND;VALUE=DATE": f"{date.fromisoformat(first) + timedelta(days=1):%Y%m%d}"}
        assert transp(found.body) == "TRANSPARENT" and "VALARM" not in found.body.decode()
        assert v["DESCRIPTION"] == "Art: Vorlesungszeit\\nZeitraum: 12.10.2026 – 05.02.2027\\nQuelle: Uni-Web"
        assert found.sha256 == ical.content_sha256(found.body)


def test_lecture_period_as_a_time_point_takes_the_days_in_berlin_ct4():
    begin, end = items(**{**LECTURE, "time": TimePoint(datetime(2026, 10, 11, 23, 30, tzinfo=UTC).astimezone(BERLIN),
                                                       datetime(2027, 2, 5, 18, 0, tzinfo=BERLIN))})
    assert dt_keys(begin.body)["DTSTART;VALUE=DATE"] == "20261012" and dt_keys(end.body)["DTSTART;VALUE=DATE"] == "20270205"
    assert "Zeitraum: 12.10.2026 – 05.02.2027" in vevent(begin.body)["DESCRIPTION"]


def test_marked_lecture_period_marks_both_markers_ct4():
    for found in items(marked=True, **LECTURE):
        v = vevent(found.body)
        assert v["STATUS"] == "CANCELLED" and v["DESCRIPTION"].startswith("CANCELED\\nArt: Vorlesungszeit\\n")


def test_other_events_give_one_item_or_none_ct4():
    (one,) = items("course-72243")
    assert one == ical.item("course-72243", event(), NAMES, SecretRegister(), NOW)
    assert items(time=Unknown("irgendwann")) is None and items(**{**LECTURE, "time": Unknown("x")}) is None
    assert items(title="x" * (70 * 1024)) is None


def test_marker_name_hash_and_names_of_an_event_ct5():
    digest = hashlib.sha256(f"upb-sync-calendar-v1\0{GENERAL}\0{LECTURE['id']}\0begin".encode()).hexdigest()[:32]
    assert ical.marker_name(GENERAL, LECTURE["id"], "begin") == digest
    assert ical.event_names(GENERAL, LECTURE["id"]) == {
        ical.item_name(GENERAL, LECTURE["id"]) + ".ics", ical.marker_name(GENERAL, LECTURE["id"], "begin") + ".ics",
        ical.marker_name(GENERAL, LECTURE["id"], "end") + ".ics"}


@pytest.mark.parametrize("key, event_id", [
    (GENERAL, "uni-web:WS2026-27:lecture-period"), (GENERAL, "uni-web:WS2026-27:semester"),
    ("general-SS2027", "uni-web:SS2027:lecture-period"), ("course-72243", "panda:event:1"),
    (GENERAL, "rules:WS2026-27:lv-phase-1"), ("timetable-WS2026-27", "paul:session:abc")])
def test_three_names_always_differ_ct5(key, event_id):
    assert len(ical.event_names(key, event_id)) == 3


def test_no_vevent_ever_carries_a_reminder_ct9():
    """CT9 (D345): reminders only in tasks; no VALARM in any body of CT1–CT4."""
    for type_ in EventType:
        for time in (TimePoint(H10), TimePoint(H10, H12), Date(date(2026, 11, 20), date(2026, 11, 22))):
            kw = dict(type=type_, time=time)
            for marked in (False, True):
                found = ical.items(GENERAL, event(**kw), NAMES, SecretRegister(), NOW, marked=marked) or []
                assert all(b"VALARM" not in i.body for i in found), (type_, time)
