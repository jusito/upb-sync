from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from panda_sync.termine.ics import IcsUngueltig
from panda_sync.termine.modell import Datum, Teilquelle, Typ, Unbekannt, Zuordnung
from panda_sync.termine.panda import (AktivitaetsDatum, KursTermineRoh, Seite,
    bilde_aktivitaetsdaten, bilde_ics, bilde_monat, verbinde)
from termine.test_fixtures import FIXTURES

JETZT = datetime(2026,10,27,10,tzinfo=UTC)


def kursroh(*daten, **kwargs):
    return replace(KursTermineRoh(980001,True,frozenset({9900001}),frozenset({9900001}),
                   'Europa/Berlin',tuple(daten),JETZT),**kwargs)


def zeile(label='Fällig:',wert='Montag, 19. Oktober 2026, 11:00',seite=Seite.KURS,**kwargs):
    return replace(AktivitaetsDatum(9900001,'assign',seite,'Aufgabe 1',label,wert),**kwargs)


def monat(event=None):
    if event is None:
        event = dict(id=9000001,name='Aufgabe',timestart=1792400400,timeduration=0,
                     eventtype='due',modulename='assign',course={'id':980001},
                     url='https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001')
    return {'weeks':[{'days':[{'events':[event]}]}]}


def test_ics_fixture_und_zeitvarianten():
    from panda_sync.termine.ics import lese
    data = (FIXTURES/'panda_export.ics').read_bytes()
    kategorien = {e.eins('CATEGORIES').text:980001 for e in lese(data).komponenten}
    ts = bilde_ics(data,JETZT,kategorien)
    assert len(ts) == 9
    assert all(t.typ is Typ.SONSTIGES and t.zuordnung is Zuordnung.OFFEN and t.kurs == 980001 for t in ts)
    assert len(bilde_ics((FIXTURES/'sommerzeit.ics').read_bytes(),JETZT,{})) == 4
    days = bilde_ics((FIXTURES/'ganztags.ics').read_bytes(),JETZT,{})
    assert days[0].zeit == Datum(date(2026,12,24),date(2026,12,24))
    assert days[1].zeit.ende == date(2026,12,26)
    assert days[2].zeit == Datum(date(2026,12,31),date(2026,12,31))
    assert bilde_ics(b'BEGIN:VCALENDAR\nEND:VCALENDAR',JETZT,{}) == ()


@pytest.mark.parametrize('properties', ['UID:wrong\nDTSTART:20261101T120000Z',
    'UID:9000001@panda.uni-paderborn.de\nDTSTART:20261101T120000',
    'UID:9000001@panda.uni-paderborn.de\nDTSTART;TZID=Europe/Berlin:20261101T120000',
    'UID:9000001@panda.uni-paderborn.de\nDTSTART:20261101T120000Z\nDTEND:20261101T110000Z'])
def test_ics_fehler(properties):
    with pytest.raises(IcsUngueltig):
        bilde_ics(('BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:T\n'+properties+'\nEND:VEVENT\nEND:VCALENDAR').encode(),JETZT,{})


def test_ics_duplikat():
    event = 'BEGIN:VEVENT\nUID:9000001@panda.uni-paderborn.de\nSUMMARY:T\nDTSTART:20261101T120000Z\nEND:VEVENT\n'
    with pytest.raises(IcsUngueltig):
        bilde_ics(('BEGIN:VCALENDAR\n'+event*2+'END:VCALENDAR').encode(),JETZT,{})


def test_monat_metadaten_und_join_nie_summary():
    m, = bilde_monat(monat(),JETZT)
    assert m.typ is Typ.ABGABE and m.aktivitaet == 9900001
    assert m.zuordnung is Zuordnung.SICHER
    i = replace(m,typ=Typ.SONSTIGES,aktivitaet=None,titel='Quiz opens',herkunft=frozenset({Teilquelle.PANDA_ICS}))
    merged = verbinde([i],[m],[],[]).termine
    assert len(merged) == 1
    assert merged[0].typ is Typ.ABGABE and merged[0].titel == 'Quiz opens'
    assert merged[0].herkunft == {Teilquelle.PANDA_ICS,Teilquelle.PANDA_MONATSANSICHT}
    bad_url = monat()
    bad_url['weeks'][0]['days'][0]['events'][0]['url'] = 'https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900001'
    assert bilde_monat(bad_url,JETZT)[0].aktivitaet is None
    assert bilde_monat(bad_url,JETZT)[0].zuordnung is Zuordnung.OFFEN


@pytest.mark.parametrize('raw', [{},{'weeks':{}},{'weeks':[{'days':[{'events':[{'id':1}]}]}]}])
def test_monat_unbekannte_struktur(raw):
    with pytest.raises(ValueError):
        bilde_monat(raw,JETZT)


def test_html_datum_unbekannt_zone_label():
    r = bilde_aktivitaetsdaten(kursroh(zeile()))
    assert r.termine[0].typ is Typ.ABGABE
    assert r.termine[0].zeit.start.isoformat() == '2026-10-19T11:00:00+02:00'
    assert bilde_aktivitaetsdaten(kursroh(zeile(wert='Montag, 19. Oktober 2026'))).termine[0].zeit == Datum(date(2026,10,19),date(2026,10,19),'Montag, 19. Oktober 2026')
    for wert in ('nicht lesbar','Sonntag, 28. März 2027, 02:30'):
        assert isinstance(bilde_aktivitaetsdaten(kursroh(zeile(wert=wert))).termine[0].zeit,Unbekannt)
    r = bilde_aktivitaetsdaten(kursroh(zeile(),profilzeitzone='Europa/London'))
    assert isinstance(r.termine[0].zeit,Unbekannt)
    assert not r.vollstaendig
    assert 'zeitzone_unbekannt' in r.warnungen
    r = bilde_aktivitaetsdaten(kursroh(zeile(label='Unbekannt:')))
    assert not r.termine and not r.vollstaendig
    assert 'termin_label_unbekannt' in r.warnungen


def test_html_englisch_dst_und_typen():
    r = bilde_aktivitaetsdaten(kursroh(zeile(label='Due:',wert='Monday, 19 October 2026, 11:00')))
    assert r.termine[0].typ is Typ.ABGABE
    r = bilde_aktivitaetsdaten(kursroh(zeile(wert='Sonntag, 25. Oktober 2026, 02:30')))
    assert r.termine[0].zeit.mehrdeutig
    for modul,label,typ in [('workshop','Beurteilungen öffnen:',Typ.BEURTEILUNG_OEFFNET),
                            ('grouptool','Anmeldeende:',Typ.SCHLIESST),('zoom','Startet:',Typ.START),
                            ('assign','Letzte Abgabemöglichkeit:',Typ.CUTOFF)]:
        assert bilde_aktivitaetsdaten(kursroh(zeile(modul=modul,label=label))).termine[0].typ is typ


def test_html_aufgabenseite_event_bestand_und_override():
    html = bilde_aktivitaetsdaten(kursroh(zeile(),zeile(seite=Seite.AUFGABE,wert='Montag, 19. Oktober 2026, 12:00')))
    r = verbinde([],[],html.termine,[])
    assert len(r.termine) == 1
    assert r.termine[0].zeit.start.hour == 12
    assert r.termine[0].herkunft == {Teilquelle.PANDA_HTML,Teilquelle.PANDA_AUFGABENSEITE}
    assert 'termin_zeit_abweichung' in r.warnungen
    m, = bilde_monat(monat(),JETZT)
    twin = replace(m,id='panda:event:9000002')
    r = verbinde([],[],html.termine,[m,twin])
    assert len(r.termine) == 1 and r.termine[0].id == m.id
    assert 'termin_mehrdeutig' in r.warnungen
    assert r.termine[0].zeit == m.zeit
