from datetime import UTC, date, datetime, timedelta

from panda_sync.termine.abdeckung import (GANZ, Aktivitaeten, Intervall, deckt,
    ics_fenster, monate_zu_lesen, monatsintervalle)
from panda_sync.termine.modell import Datum, Unbekannt
from panda_sync.termine.zeit import aus_utc
from termine.test_modell import termin


def test_ics_fenster_und_monatslisten():
    jetzt = datetime(2026,11,8,12,tzinfo=UTC)
    assert ics_fenster(jetzt) == (Intervall(jetzt-timedelta(days=4), jetzt+timedelta(days=364)),)
    assert monate_zu_lesen(datetime(2026,11,1,tzinfo=UTC),date(2026,10,1),jetzt)[0] == (2026,11)
    assert monate_zu_lesen(jetzt-timedelta(days=21),date(2026,10,1),jetzt)[0] == (2026,10)
    assert monate_zu_lesen(None,date(2026,10,1),jetzt)[0] == (2026,10)
    assert monate_zu_lesen(None,date(2026,10,1),jetzt)[-1] == (2027,11)


def test_herbstmonat_und_25_stunden_tag():
    okt = monatsintervalle([(2026,10)])
    assert okt == (Intervall(datetime(2026,9,30,22,tzinfo=UTC),datetime(2026,10,31,23,tzinfo=UTC)),)
    for h in (0,1):
        assert deckt(okt,termin(zeit=aus_utc(datetime(2026,10,25,h,30,tzinfo=UTC))))
    t = termin(zeit=Datum(date(2026,10,25),date(2026,10,25)))
    tag = (Intervall(datetime(2026,10,24,22,tzinfo=UTC),datetime(2026,10,25,23,tzinfo=UTC)),)
    assert deckt(tag,t)
    assert not deckt((Intervall(tag[0].von,tag[0].bis-timedelta(hours=1)),),t)
    assert not deckt(okt,termin(zeit=Datum(date(2026,10,31),date(2026,11,1))))


def test_ganztags_ueber_benachbarte_intervalle_und_unbekannt():
    assert deckt(monatsintervalle([(2026,10),(2026,11)]),termin(zeit=Datum(date(2026,10,31),date(2026,11,1))))
    t = termin(aktivitaet=9900001,zeit=Unbekannt('unbekannt'))
    assert not deckt(monatsintervalle([(2026,10)]),t)
    assert deckt(GANZ,t)
    assert deckt(Aktivitaeten(frozenset({9900001})),t)
    assert not deckt(Aktivitaeten(frozenset({9900002})),t)
