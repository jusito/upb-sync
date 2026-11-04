from pathlib import Path
from collections import Counter
from datetime import date
import pytest
from panda_sync.sources.uni_web_pages import read_events, deadlines_hash, UniWebError
F=Path(__file__).parents[1]/'fixtures/uniweb'

def test_table_with_preview_and_both_separators():
    lines=read_events((F/'termine.html').read_text())
    assert Counter((z.kind,z.year) for z in lines)=={('WS',2026):3,('SS',2027):2}
    assert [(z.begin,z.finish) for z in lines if z.label=='semester']==[(date(2027,4,1),date(2027,9,30)),(date(2026,10,1),date(2027,3,31))]

@pytest.mark.parametrize('a,b',[('contenttable','anders'),('01.04.2027','kaputt'),('Semester</td>','Unbekannt</td>')])
def test_structure_error(a,b):
    with pytest.raises(UniWebError):read_events((F/'termine.html').read_text().replace(a,b))

def test_unknown_label_stays_other():
    z=read_events((F/'termine.html').read_text().replace('Vorlesungszeit*','Sonderzeit'))
    assert sum(x.label=='sonstiges-sonderzeit' for x in z)==2


def test_hash_only_panels_4_5_and_normalized_text():
    s=(F/'fristen.html').read_text();h=deadlines_hash(s)
    assert len(h)==64
    assert deadlines_hash(s+'<div>Panel 1 geändert</div>')==h
    assert deadlines_hash(s.replace('15.08.','16.08.'))!=h
    assert deadlines_hash(s.replace('An- und Abmeldephasen','An-  und\n Abmeldephasen').replace('Prüfungen','Prüf\u00adungen'))==h
    with pytest.raises(UniWebError):deadlines_hash(s.replace('accordion-button','fremd'))
