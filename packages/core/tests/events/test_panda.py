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
    assert all(t.type is EventType.OTHER and t.attribution is Attribution.OPEN and t.course == 980001 for t in ts)
    assert len(build_ics((FIXTURES/'sommerzeit.ics').read_bytes(),NOW,{})) == 4
    days = build_ics((FIXTURES/'ganztags.ics').read_bytes(),NOW,{})
    assert days[0].time == Date(date(2026,12,24),date(2026,12,24))
    assert days[1].time.finish == date(2026,12,26)
    assert days[2].time == Date(date(2026,12,31),date(2026,12,31))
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
    assert m.type is EventType.SUBMISSION and m.activity == 9900001
    assert m.attribution is Attribution.SAFE
    i = replace(m,type=EventType.OTHER,activity=None,title='Quiz opens',subsources=frozenset({Subsource.PANDA_ICS}))
    merged = join([i],[m],[],[]).events
    assert len(merged) == 1
    assert merged[0].type is EventType.SUBMISSION and merged[0].title == 'Quiz opens'
    assert merged[0].subsources == {Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}
    bad_url = month()
    bad_url['weeks'][0]['days'][0]['events'][0]['url'] = 'https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900001'
    assert build_month(bad_url,NOW)[0].activity is None
    assert build_month(bad_url,NOW)[0].attribution is Attribution.OPEN


@pytest.mark.parametrize('raw', [{},{'weeks':{}},{'weeks':[{'days':[{'events':[{'id':1}]}]}]}])
def test_month_unknown_structure(raw):
    with pytest.raises(ValueError):
        build_month(raw,NOW)


def test_html_date_unknown_zone_label():
    r = build_activity_data(course_raw(line()))
    assert r.events[0].type is EventType.SUBMISSION
    assert r.events[0].time.start.isoformat() == '2026-10-19T11:00:00+02:00'
    assert build_activity_data(course_raw(line(val='Montag, 19. Oktober 2026'))).events[0].time == Date(date(2026,10,19),date(2026,10,19),'Montag, 19. Oktober 2026')
    for val in ('nicht lesbar','Sonntag, 28. März 2027, 02:30'):
        assert isinstance(build_activity_data(course_raw(line(val=val))).events[0].time,Unknown)
    r = build_activity_data(course_raw(line(),profile_timezone='Europa/London'))
    assert isinstance(r.events[0].time,Unknown)
    assert not r.complete
    assert 'timezone_unknown' in r.warnings
    r = build_activity_data(course_raw(line(label='Unbekannt:')))
    assert not r.events and not r.complete
    assert 'event_label_unknown' in r.warnings


def test_html_english_dst_and_types():
    r = build_activity_data(course_raw(line(label='Due:',val='Monday, 19 October 2026, 11:00')))
    assert r.events[0].type is EventType.SUBMISSION
    r = build_activity_data(course_raw(line(val='Sonntag, 25. Oktober 2026, 02:30')))
    assert r.events[0].time.ambiguous
    for module_name,label,type in [('workshop','Beurteilungen öffnen:',EventType.GRADING_OPENS),
                            ('grouptool','Anmeldeende:',EventType.CLOSES),('zoom','Startet:',EventType.START),
                            ('assign','Letzte Abgabemöglichkeit:',EventType.CUTOFF)]:
        assert build_activity_data(course_raw(line(module_name=module_name,label=label))).events[0].type is type


@pytest.mark.parametrize('module_name, label, type', [
    ('assign','Schließt:',EventType.CLOSES), ('quiz','Schließt:',EventType.CLOSES),
    ('workshop','Abgaben schließen:',EventType.SUBMISSION),
    ('workshop','Beurteilungen schließen:',EventType.GRADING_CLOSES)])
def test_html_closing_labels_kb1(module_name, label, type):
    r = build_activity_data(course_raw(line(module_name=module_name,label=label,val='Montag, 2. November 2026, 23:59')))
    event, = r.events
    assert event.type is type
    assert event.time.start.isoformat() == '2026-11-02T23:59:00+01:00'
    assert 'event_label_unknown' not in r.warnings
    assert r.complete


# Plan field-fixes-5 §1 (D568): every `activitydate:*` label of Moodle 4.5 core (`mod/*/classes/dates.php`) in English
# (`lang/en`) and in the German language pack 4.5 (`de`). Workshop switches to the past tense once a date has passed.
@pytest.mark.parametrize('module_name, label, type', [
    *[('workshop',label,type) for label,type in [
        ('Abgaben öffnen:',EventType.OPENS),('Abgaben geöffnet:',EventType.OPENS),
        ('Submissions open:',EventType.OPENS),('Submissions opened:',EventType.OPENS),
        ('Abgaben schließen:',EventType.SUBMISSION),('Abgaben geschlossen:',EventType.SUBMISSION),
        ('Submissions close:',EventType.SUBMISSION),('Submissions closed:',EventType.SUBMISSION),
        ('Beurteilungen öffnen:',EventType.GRADING_OPENS),('Beurteilungen geöffnet:',EventType.GRADING_OPENS),
        ('Assessments open:',EventType.GRADING_OPENS),('Assessments opened:',EventType.GRADING_OPENS),
        ('Beurteilungen schließen:',EventType.GRADING_CLOSES),('Beurteilungen geschlossen:',EventType.GRADING_CLOSES),
        ('Assessments close:',EventType.GRADING_CLOSES),('Assessments closed:',EventType.GRADING_CLOSES)]],
    *[('assign',label,type) for label,type in [
        ('Öffnet:',EventType.OPENS),('Geöffnet:',EventType.OPENS),('Opens:',EventType.OPENS),('Opened:',EventType.OPENS),
        ('Fällig:',EventType.SUBMISSION),('Due:',EventType.SUBMISSION)]],
    ('forum','Fällig:',EventType.SUBMISSION),('forum','Due:',EventType.SUBMISSION),
    *[(module_name,label,type) for module_name in ('choice','data','feedback','lesson','quiz','scorm')
      for label,type in [('Öffnet:',EventType.OPENS),('Geöffnet:',EventType.OPENS),('Opens:',EventType.OPENS),
                         ('Opened:',EventType.OPENS),('Schließt:',EventType.CLOSES),('Geschlossen:',EventType.CLOSES),
                         ('Closes:',EventType.CLOSES),('Closed:',EventType.CLOSES)]]])
def test_html_moodle_45_activity_date_labels_field_fixes_5(module_name, label, type):
    r = build_activity_data(course_raw(line(module_name=module_name,label=label,val='Montag, 2. November 2026, 23:59')))
    event, = r.events
    assert event.type is type
    assert 'event_label_unknown' not in r.warnings
    assert r.complete


def test_html_unknown_label_names_activity_field_fixes_5():
    """Plan field-fixes-5 §4 (D571): an unknown label names course, cmid and module, never the label text."""
    r = build_activity_data(course_raw(line(),line(cmid=9900002,module_name='workshop',label='Unbekannt:')))
    assert not r.complete
    assert r.unknown_labels == ((9900002,'workshop'),)
    r = build_activity_data(course_raw(*[line(cmid=9900002,module_name='workshop',label=x) for x in ('A:','B:')]))
    assert r.unknown_labels == ((9900002,'workshop'),(9900002,'workshop'))  # FF5-R2: one entry per date line


def test_html_assignment_page_event_inventory_and_override():
    html = build_activity_data(course_raw(line(),line(page=Page.ASSIGNMENT,val='Montag, 19. Oktober 2026, 12:00')))
    r = join([],[],html.events,[])
    assert len(r.events) == 1
    assert r.events[0].time.start.hour == 12
    assert r.events[0].subsources == {Subsource.PANDA_HTML,Subsource.PANDA_ASSIGNMENT_PAGE}
    assert 'event_time_deviation' in r.warnings
    m, = build_month(month(),NOW)
    twin = replace(m,id='panda:event:9000002')
    r = join([],[],html.events,[m,twin])
    assert len(r.events) == 1 and r.events[0].id == m.id
    assert 'event_ambiguous' in r.warnings
    assert r.events[0].time == m.time


# Plan field-fixes-6 §1 (D572): PANDA sends names as HTML (Moodle `format_string()`, one level); the events hold the
# plain text. The ICS export escapes `;` of `&amp;` per RFC 5545 (`&amp\;`): RFC 5545 first, then HTML.
def ics_event(summary, categories=None):
    lines = ['BEGIN:VCALENDAR', 'BEGIN:VEVENT', 'UID:9000001@panda.uni-paderborn.de', f'SUMMARY:{summary}',
             'DTSTART:20261102T225900Z', *([f'CATEGORIES:{categories}'] if categories else []), 'END:VEVENT',
             'END:VCALENDAR']
    return '\r\n'.join(lines).encode()


def test_ics_title_and_category_are_plain_text_field_fixes_6():
    short_names = {'L.999.00001.WS2627 R&W': 980001}  # read_courses gives plain text as well
    event, = build_ics(ics_event(r'Research &amp\; Writing Skills beginnt', r'L.999.00001.WS2627 R&amp\;W'),NOW,
                       short_names)
    assert (event.title, event.course) == ('Research & Writing Skills beginnt', 980001)
    event, = build_ics(ics_event(r'Tags &amp\;lt\;b&amp\;gt\; &lt\;Pflicht&gt\;'),NOW,{})
    assert event.title == 'Tags &lt;b&gt; <Pflicht>'  # exactly one level


def test_month_view_name_is_plain_text_field_fixes_6():
    e = month()['weeks'][0]['days'][0]['events'][0] | {'name':'Q&amp;A Forum &lt;Pflicht&gt; ist fällig'}
    event, = build_month(month(e),NOW)
    assert event.title == 'Q&A Forum <Pflicht> ist fällig'


def test_name_of_whitespace_only_keeps_its_text_field_fixes_6():
    """Guard (green before the fix as well): `&nbsp;` alone would be an empty title and fail the whole export."""
    event, = build_ics(ics_event(r'&nbsp\;'),NOW,{})
    assert event.title == '&nbsp;'
    e = month()['weeks'][0]['days'][0]['events'][0] | {'name':'&nbsp;'}
    assert build_month(month(e),NOW)[0].title == '&nbsp;'
