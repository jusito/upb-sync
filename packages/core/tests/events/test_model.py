from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from upb_sync_core.events.model import (Date, Source, Subsource, Event, EventType,
                                      Unknown, Caveat, TimePoint, Attribution,
                                      from_json, to_json)
from upb_sync_core.events.times import BERLIN


def cal_event(**kwargs):
    return replace(Event('panda:event:9000001', Source.PANDA,
                         frozenset({Subsource.PANDA_ICS}), EventType.OTHER,
                         'Termin', Date(date(2026, 11, 8), date(2026, 11, 8)),
                         True, Attribution.OPEN, datetime(2026, 10, 27, tzinfo=UTC)), **kwargs)


def test_json_round_trip_and_optional_fields():
    t = cal_event(course=980001, activity=9900001, location='A 1', paul_course_number='L.999.00001',
               caveats=frozenset({Caveat.ID_PROVISIONAL}), related='paul:exam:42',
               scope='general', url='https://example.org/')
    assert from_json(to_json([t])) == (t,)
    assert 'location' not in to_json([cal_event()])['events'][0]


@pytest.mark.parametrize('kwargs', [dict(id='paul:session:1'), dict(subsources=frozenset()),
    dict(subsources=frozenset({Subsource.PAUL_ICS})), dict(binding=False),
    dict(source=Source.RULES, id='rules:WS2026-27:test', subsources=frozenset({Subsource.RULES})),
    dict(fetched=datetime(2026, 1, 1)), dict(course=True)])
def test_invariants(kwargs):
    with pytest.raises(ValueError):
        cal_event(**kwargs)


@pytest.mark.parametrize('change', [dict(fremd=1), dict(location=None), dict(binding=1),
    dict(subsources=[]), dict(time={'kind':'unknown'}), dict(fetched='2026-10-27T01:00:00+01:00'),
    dict(time={'kind':'time-point','start':'2026-11-08T23:59:00+02:00'}),
    dict(time={'kind':'time-point','start':'2027-03-28T02:30:00+01:00'}),
    dict(time={'kind':'date','start':'2026-11-08','end':'2026-11-07'})])
def test_json_strict(change):
    j = to_json([cal_event()])
    j['events'][0].update(change)
    with pytest.raises(ValueError):
        from_json(j)


def test_fold_round_trip_stays_distinguishable():
    a = cal_event(time=TimePoint(datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN), ambiguous=True))
    b = cal_event(id='panda:event:9000002', time=TimePoint(datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN, fold=1)))
    assert a.time != b.time
    result = from_json(to_json([b, a]))
    assert [x.time.start.isoformat() for x in result] == ['2026-10-25T02:30:00+02:00', '2026-10-25T02:30:00+01:00']
    assert result == (a, b)
    with pytest.raises(ValueError):
        TimePoint(b.time.start, a.time.start)


def test_unknown_and_json_duplicates():
    with pytest.raises(ValueError):
        Unknown('')
    with pytest.raises(ValueError):
        from_json({'version':1, 'events':to_json([cal_event()])['events'] * 2})
    with pytest.raises(ValueError):
        from_json({'version':True, 'events':[]})


def test_version_2_with_english_keys_and_version_1_rejected():
    """RD10 (plan readability §3.5): version 2, English fields and values; version 1 only for the migration."""
    t = cal_event(caveats=frozenset({Caveat.CUTOFF_DATE_UNCLEAR}), scope='general', location='H1', course=980011,
                  paul_course_number='L.999.00001', activity=9900001)
    payload = to_json([t])
    assert set(payload) == {'version', 'events'} and payload['version'] == 2
    assert set(payload['events'][0]) <= {'id', 'source', 'subsources', 'type', 'title', 'time', 'binding',
                                         'attribution', 'fetched', 'caveats', 'scope', 'location', 'course',
                                         'paul_course_number', 'activity', 'related', 'url'}
    assert payload['events'][0]['caveats'] == ['cutoff-date-unclear']
    assert {e.value for e in EventType} == {
        'submission', 'opens', 'closes', 'cutoff', 'start', 'exam', 'course-event', 'registration', 'deregistration',
        'lecture-period', 'semester', 'other', 'grading-opens', 'grading-closes', 'lecture-free'}
    assert {e.value for e in Subsource} == {'panda-ics', 'panda-month-view', 'panda-html', 'panda-assignment-page',
                                            'paul-ics', 'paul-exams', 'uni-web', 'rules'}
    assert {e.value for e in Attribution} == {'safe', 'open'} and Source.RULES.value == 'rules'
    for old in ({**payload, 'version': 1}, {'version': 1, 'termine': payload['events']}, {**payload, 'version': 3}):
        with pytest.raises(ValueError):
            from_json(old)
