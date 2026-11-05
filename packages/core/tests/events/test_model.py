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
    t = cal_event(kurs=980001, aktivitaet=9900001, ort='A 1', lv_nummer='L.999.00001',
               vorbehalt=frozenset({Caveat.ID_PROVISIONAL}), bezug='paul:pruefung:42',
               geltungsbereich='allgemein', url='https://example.org/')
    assert from_json(to_json([t])) == (t,)
    assert 'ort' not in to_json([cal_event()])['termine'][0]


@pytest.mark.parametrize('kwargs', [dict(id='paul:sitzung:1'), dict(herkunft=frozenset()),
    dict(herkunft=frozenset({Subsource.PAUL_ICS})), dict(verbindlich=False),
    dict(quelle=Source.RULES, id='regeln:WS2026-27:test', herkunft=frozenset({Subsource.RULES})),
    dict(abgerufen=datetime(2026, 1, 1)), dict(kurs=True)])
def test_invariants(kwargs):
    with pytest.raises(ValueError):
        cal_event(**kwargs)


@pytest.mark.parametrize('change', [dict(fremd=1), dict(ort=None), dict(verbindlich=1),
    dict(herkunft=[]), dict(zeit={'art':'unbekannt'}), dict(abgerufen='2026-10-27T01:00:00+01:00'),
    dict(zeit={'art':'zeitpunkt','start':'2026-11-08T23:59:00+02:00'}),
    dict(zeit={'art':'zeitpunkt','start':'2027-03-28T02:30:00+01:00'}),
    dict(zeit={'art':'datum','start':'2026-11-08','ende':'2026-11-07'})])
def test_json_strict(change):
    j = to_json([cal_event()])
    j['termine'][0].update(change)
    with pytest.raises(ValueError):
        from_json(j)


def test_fold_round_trip_stays_distinguishable():
    a = cal_event(zeit=TimePoint(datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN), ambiguous=True))
    b = cal_event(id='panda:event:9000002', zeit=TimePoint(datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN, fold=1)))
    assert a.zeit != b.zeit
    result = from_json(to_json([b, a]))
    assert [x.zeit.start.isoformat() for x in result] == ['2026-10-25T02:30:00+02:00', '2026-10-25T02:30:00+01:00']
    assert result == (a, b)
    with pytest.raises(ValueError):
        TimePoint(b.zeit.start, a.zeit.start)


def test_unknown_and_json_duplicates():
    with pytest.raises(ValueError):
        Unknown('')
    with pytest.raises(ValueError):
        from_json({'version':1, 'termine':to_json([cal_event()])['termine'] * 2})
    with pytest.raises(ValueError):
        from_json({'version':True, 'termine':[]})
