from dataclasses import replace
from datetime import date

import pytest

from panda_sync.termine.abdeckung import GANZ, monatsintervalle
from panda_sync.termine.modell import Datum, Quelle, Teilquelle
from panda_sync.termine.zusammenfuehrung import fuehre_zusammen
from termine.test_modell import termin


def test_alle_herkunftsteile_muessen_decken():
    t = termin(herkunft=frozenset({Teilquelle.PANDA_ICS,Teilquelle.PANDA_MONATSANSICHT}))
    assert fuehre_zusammen([t],[],{Teilquelle.PANDA_ICS:GANZ}).termine == (t,)
    assert not fuehre_zusammen([t],[],{h:GANZ for h in t.herkunft}).termine
    assert fuehre_zusammen([t],[],{h:monatsintervalle([(2026,10)]) for h in t.herkunft}).termine == (t,)
    assert not fuehre_zusammen([t],[],{},frozenset({t.id})).termine


def test_quellen_status_update_duplikate():
    t = termin()
    p = termin(id='paul:sitzung:42',quelle=Quelle.PAUL,herkunft=frozenset({Teilquelle.PAUL_ICS}))
    a = termin(id='panda:event:9000002',zeit=Datum(date(2026,1,1),date(2026,1,1)))
    neu = replace(t,titel='neu')
    r = fuehre_zusammen([t,p,a],[neu],{Teilquelle.PANDA_ICS:monatsintervalle([(2026,11)])})
    assert set(r.termine) == {neu,p,a}
    assert r.geaendert_ids == frozenset({t.id})
    assert r.behalten_ids == frozenset({p.id,a.id})
    assert not r.geloescht_ids
    with pytest.raises(ValueError):
        fuehre_zusammen([], [t,t],{})
