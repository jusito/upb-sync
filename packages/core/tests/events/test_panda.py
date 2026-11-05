from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from upb_sync_core.events.ics import IcsInvalid
from upb_sync_core.events.model import Date, Subsource, EventType, Unknown, Attribution
from upb_sync_core.events.panda import (ActivityDate, CourseEventsRaw, Page,
    build_activity_data, build_ics, build_month, join)
from helpers.paths import EVENT_FIXTURES as FIXTURES

NOW = datetime(2026,10,27,10,tzinfo=UTC)


def course_raw(*payload, **kwargs):
    return replace(CourseEventsRaw(980001,True,frozenset({9900001}),frozenset({9900001}),
                   'Europa/Berlin',tuple(payload),NOW),**kwargs)


def line(label='Fällig:',val='Montag, 19. Oktober 2026, 11:00',page=Page.COURSE,**kwargs):
    return replace(ActivityDate(9900001,'assign',page,'Aufgabe 1',label,val),**kwargs)


def month(event=None):
    if event is None:
        event = dict(id=9000001,name='Aufgabe',timestart=1792400400,timeduration=0,
                     eventtype='due',modulename='assign',course={'id':980001},
                     url='https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001')
    return {'weeks':[{'days':[{'events':[event]}]}]}


def test_ics_fixture_and_time_variants():
    from upb_sync_core.events.ics import read
    data = (FIXTURES/'panda_export.ics').read_bytes()
    categories = {e.one('CATEGORIES').text:980001 for e in read(data).components}
    ts = build_ics(data,NOW,categories)
    assert len(ts) == 9
    assert all(t.typ is EventType.OTHER and t.zuordnung is Attribution.OPEN and t.kurs == 980001 for t in ts)
    assert len(build_ics((FIXTURES/'sommerzeit.ics').read_bytes(),NOW,{})) == 4
    days = build_ics((FIXTURES/'ganztags.ics').read_bytes(),NOW,{})
    assert days[0].zeit == Date(date(2026,12,24),date(2026,12,24))
    assert days[1].zeit.finish == date(2026,12,26)
    assert days[2].zeit == Date(date(2026,12,31),date(2026,12,31))
    assert build_ics(b'BEGIN:VCALENDAR\nEND:VCALENDAR',NOW,{}) == ()


@pytest.mark.parametrize('properties', ['UID:wrong\nDTSTART:20261101T120000Z',
    'UID:9000001@panda.uni-paderborn.de\nDTSTART:20261101T120000',
    'UID:9000001@panda.uni-paderborn.de\nDTSTART;TZID=Europe/Berlin:20261101T120000',
    'UID:9000001@panda.uni-paderborn.de\nDTSTART:20261101T120000Z\nDTEND:20261101T110000Z'])
def test_ics_error(properties):
    with pytest.raises(IcsInvalid):
        build_ics(('BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:T\n'+properties+'\nEND:VEVENT\nEND:VCALENDAR').encode(),NOW,{})


def test_ics_duplicate():
    event = 'BEGIN:VEVENT\nUID:9000001@panda.uni-paderborn.de\nSUMMARY:T\nDTSTART:20261101T120000Z\nEND:VEVENT\n'
    with pytest.raises(IcsInvalid):
        build_ics(('BEGIN:VCALENDAR\n'+event*2+'END:VCALENDAR').encode(),NOW,{})


def test_month_metadata_and_join_never_summary():
    m, = build_month(month(),NOW)
    assert m.typ is EventType.SUBMISSION and m.aktivitaet == 9900001
    assert m.zuordnung is Attribution.SAFE
    i = replace(m,typ=EventType.OTHER,aktivitaet=None,titel='Quiz opens',herkunft=frozenset({Subsource.PANDA_ICS}))
    merged = join([i],[m],[],[]).cal_events
    assert len(merged) == 1
    assert merged[0].typ is EventType.SUBMISSION and merged[0].titel == 'Quiz opens'
    assert merged[0].herkunft == {Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}
    bad_url = month()
    bad_url['weeks'][0]['days'][0]['events'][0]['url'] = 'https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900001'
    assert build_month(bad_url,NOW)[0].aktivitaet is None
    assert build_month(bad_url,NOW)[0].zuordnung is Attribution.OPEN


@pytest.mark.parametrize('raw', [{},{'weeks':{}},{'weeks':[{'days':[{'events':[{'id':1}]}]}]}])
def test_month_unknown_structure(raw):
    with pytest.raises(ValueError):
        build_month(raw,NOW)


def test_html_date_unknown_zone_label():
    r = build_activity_data(course_raw(line()))
    assert r.cal_events[0].typ is EventType.SUBMISSION
    assert r.cal_events[0].zeit.start.isoformat() == '2026-10-19T11:00:00+02:00'
    assert build_activity_data(course_raw(line(val='Montag, 19. Oktober 2026'))).cal_events[0].zeit == Date(date(2026,10,19),date(2026,10,19),'Montag, 19. Oktober 2026')
    for val in ('nicht lesbar','Sonntag, 28. März 2027, 02:30'):
        assert isinstance(build_activity_data(course_raw(line(val=val))).cal_events[0].zeit,Unknown)
    r = build_activity_data(course_raw(line(),profile_timezone='Europa/London'))
    assert isinstance(r.cal_events[0].zeit,Unknown)
    assert not r.complete
    assert 'timezone_unknown' in r.warnings
    r = build_activity_data(course_raw(line(label='Unbekannt:')))
    assert not r.cal_events and not r.complete
    assert 'event_label_unknown' in r.warnings


def test_html_english_dst_and_types():
    r = build_activity_data(course_raw(line(label='Due:',val='Monday, 19 October 2026, 11:00')))
    assert r.cal_events[0].typ is EventType.SUBMISSION
    r = build_activity_data(course_raw(line(val='Sonntag, 25. Oktober 2026, 02:30')))
    assert r.cal_events[0].zeit.ambiguous
    for module_name,label,typ in [('workshop','Beurteilungen öffnen:',EventType.GRADING_OPENS),
                            ('grouptool','Anmeldeende:',EventType.CLOSES),('zoom','Startet:',EventType.START),
                            ('assign','Letzte Abgabemöglichkeit:',EventType.CUTOFF)]:
        assert build_activity_data(course_raw(line(module_name=module_name,label=label))).cal_events[0].typ is typ


def test_html_assignment_page_event_inventory_and_override():
    html = build_activity_data(course_raw(line(),line(page=Page.ASSIGNMENT,val='Montag, 19. Oktober 2026, 12:00')))
    r = join([],[],html.cal_events,[])
    assert len(r.cal_events) == 1
    assert r.cal_events[0].zeit.start.hour == 12
    assert r.cal_events[0].herkunft == {Subsource.PANDA_HTML,Subsource.PANDA_ASSIGNMENT_PAGE}
    assert 'event_time_deviation' in r.warnings
    m, = build_month(month(),NOW)
    twin = replace(m,id='panda:event:9000002')
    r = join([],[],html.cal_events,[m,twin])
    assert len(r.cal_events) == 1 and r.cal_events[0].id == m.id
    assert 'event_ambiguous' in r.warnings
    assert r.cal_events[0].zeit == m.zeit
