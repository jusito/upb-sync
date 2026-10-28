from pathlib import Path
from collections import Counter
from datetime import date
import pytest
from panda_sync.quellen.uni_web_seiten import lese_termine, fristen_hash, UniWebFehler
F=Path(__file__).parents[1]/'fixtures/uniweb'

def test_tabelle_mit_vorschau_und_beiden_trennern():
    zeilen=lese_termine((F/'termine.html').read_text())
    assert Counter((z.art,z.jahr) for z in zeilen)=={('WS',2026):3,('SS',2027):2}
    assert [(z.beginn,z.ende) for z in zeilen if z.label=='semester']==[(date(2027,4,1),date(2027,9,30)),(date(2026,10,1),date(2027,3,31))]

@pytest.mark.parametrize('a,b',[('contenttable','anders'),('01.04.2027','kaputt'),('Semester</td>','Unbekannt</td>')])
def test_strukturfehler(a,b):
    with pytest.raises(UniWebFehler):lese_termine((F/'termine.html').read_text().replace(a,b))

def test_unbekanntes_label_bleibt_sonstiges():
    z=lese_termine((F/'termine.html').read_text().replace('Vorlesungszeit*','Sonderzeit'))
    assert sum(x.label=='sonstiges-sonderzeit' for x in z)==2


def test_hash_nur_panels_4_5_und_normalisierter_text():
    s=(F/'fristen.html').read_text();h=fristen_hash(s)
    assert len(h)==64
    assert fristen_hash(s+'<div>Panel 1 geändert</div>')==h
    assert fristen_hash(s.replace('15.08.','16.08.'))!=h
    assert fristen_hash(s.replace('An- und Abmeldephasen','An-  und\n Abmeldephasen').replace('Prüfungen','Prüf\u00adungen'))==h
    with pytest.raises(UniWebFehler):fristen_hash(s.replace('accordion-button','fremd'))
