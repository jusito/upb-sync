from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from panda_sync.termine.modell import (Datum, Quelle, Teilquelle, Termin, Typ,
                                      Unbekannt, Vorbehalt, Zeitpunkt, Zuordnung,
                                      von_json, zu_json)
from panda_sync.termine.zeit import BERLIN


def termin(**kwargs):
    return replace(Termin('panda:event:9000001', Quelle.PANDA,
                         frozenset({Teilquelle.PANDA_ICS}), Typ.SONSTIGES,
                         'Termin', Datum(date(2026, 11, 8), date(2026, 11, 8)),
                         True, Zuordnung.OFFEN, datetime(2026, 10, 27, tzinfo=UTC)), **kwargs)


def test_json_rundreise_und_optionale_felder():
    t = termin(kurs=980001, aktivitaet=9900001, ort='A 1', lv_nummer='L.999.00001',
               vorbehalt=frozenset({Vorbehalt.ID_VORLAEUFIG}), bezug='paul:pruefung:42',
               geltungsbereich='allgemein', url='https://example.org/')
    assert von_json(zu_json([t])) == (t,)
    assert 'ort' not in zu_json([termin()])['termine'][0]


@pytest.mark.parametrize('kwargs', [dict(id='paul:sitzung:1'), dict(herkunft=frozenset()),
    dict(herkunft=frozenset({Teilquelle.PAUL_ICS})), dict(verbindlich=False),
    dict(quelle=Quelle.REGELN, id='regeln:WS2026-27:test', herkunft=frozenset({Teilquelle.REGELN})),
    dict(abgerufen=datetime(2026, 1, 1)), dict(kurs=True)])
def test_invarianten(kwargs):
    with pytest.raises(ValueError):
        termin(**kwargs)


@pytest.mark.parametrize('aenderung', [dict(fremd=1), dict(ort=None), dict(verbindlich=1),
    dict(herkunft=[]), dict(zeit={'art':'unbekannt'}), dict(abgerufen='2026-10-27T01:00:00+01:00'),
    dict(zeit={'art':'zeitpunkt','start':'2026-11-08T23:59:00+02:00'}),
    dict(zeit={'art':'zeitpunkt','start':'2027-03-28T02:30:00+01:00'}),
    dict(zeit={'art':'datum','start':'2026-11-08','ende':'2026-11-07'})])
def test_json_streng(aenderung):
    j = zu_json([termin()])
    j['termine'][0].update(aenderung)
    with pytest.raises(ValueError):
        von_json(j)


def test_fold_rundreise_bleibt_unterscheidbar():
    a = termin(zeit=Zeitpunkt(datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN), mehrdeutig=True))
    b = termin(id='panda:event:9000002', zeit=Zeitpunkt(datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN, fold=1)))
    assert a.zeit != b.zeit
    result = von_json(zu_json([b, a]))
    assert [x.zeit.start.isoformat() for x in result] == ['2026-10-25T02:30:00+02:00', '2026-10-25T02:30:00+01:00']
    assert result == (a, b)
    with pytest.raises(ValueError):
        Zeitpunkt(b.zeit.start, a.zeit.start)


def test_unbekannt_und_json_duplikate():
    with pytest.raises(ValueError):
        Unbekannt('')
    with pytest.raises(ValueError):
        von_json({'version':1, 'termine':zu_json([termin()])['termine'] * 2})
    with pytest.raises(ValueError):
        von_json({'version':True, 'termine':[]})
