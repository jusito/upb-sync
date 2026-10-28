from pathlib import Path
from datetime import date,datetime
import pytest
from panda_sync.quellen.paul_seiten import pruefungen, exportformular, exportlink, datum, PaulSeitenFehler
F=Path(__file__).parents[1]/'fixtures/paul'

def test_pruefungen_und_semesterwahl_ohne_aktionslinks():
    r=pruefungen((F/'pruefungen.html').read_text())
    assert len(r.pruefungen)==8 and len({x.lv_nummer for x in r.pruefungen})==6
    assert sum(x.beginn is None for x in r.pruefungen)==4
    assert len(r.semester)>=2 and sum(s.gewaehlt for s in r.semester)==1
    assert all(x not in repr(r) for x in ('REGEXAM','EXAMUNREG','EXAMDETAILS','COURSEDETAILS','href'))
    assert any(x.beginn==datetime(2027,2,9,0,1) and x.ende==datetime(2027,2,9,23,59) for x in r.pruefungen)

@pytest.mark.parametrize('a,b,code',[('filename: exam_registration.htm','filename: fremd.htm','paul_seite_unbekannt'),('class="tbdata"','class="anders"','paul_pruefungen_unbekannt'),('class="tbdata"','class="tbdata fremd"','paul_pruefungen_unbekannt')])
def test_gegenproben(a,b,code):
    with pytest.raises(PaulSeitenFehler) as e:pruefungen((F/'pruefungen.html').read_text().replace(a,b))
    assert e.value.fehler.value==code

def test_leer_keine_unbelegte_null_liste_und_kollision():
    s=(F/'pruefungen.html').read_text()
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(s,'html.parser')
    for row in soup.select('tr.tbdata'):row.decompose()
    with pytest.raises(PaulSeitenFehler):pruefungen(str(soup))
    soup=BeautifulSoup(s,'html.parser');row=soup.select_one('tr.tbdata');row.insert_after(BeautifulSoup(str(row),'html.parser'))
    with pytest.raises(PaulSeitenFehler) as e:pruefungen(str(soup))
    assert e.value.fehler.value=='paul_pruefung_id_kollision'

@pytest.mark.parametrize('text,start,end',[('Di, 9. Feb. 2027 00:01-23:59',datetime(2027,2,9,0,1),datetime(2027,2,9,23,59)),('9. Feb. 2027',date(2027,2,9),date(2027,2,9)),('k.Terminbuchung',None,None),('9. Fremd. 2027',None,None),('31. Feb. 2027',None,None)])
def test_datumsformen(text,start,end):
    assert datum(text)==(start,end)


def test_exportformular_link_version():
    f=exportformular((F/'export.html').read_text())
    assert (2026,10) in f.monate and (2027,3) in f.monate
    assert exportlink((F/'download.html').read_text().replace('{{FILETRANSFER}}','https://paul.uni-paderborn.de/scripts/filetransfer.exe?synthetic'))=='https://paul.uni-paderborn.de/scripts/filetransfer.exe?synthetic'
    p=pruefungen((F/'pruefungen.html').read_text().replace('14.10.008','99.0'))
    assert 'paul_version' in [x.value for x in p.warnungen]
    with pytest.raises(PaulSeitenFehler):exportformular('<form></form>')
    with pytest.raises(PaulSeitenFehler):exportlink((F/'download.html').read_text())



def test_beobachtetes_relatives_exportziel_und_week_select():
    s=(F/'export.html').read_text()
    assert 'action="mgrqispi.dll"' in s and '<select name="week">' in s
    assert (2026,10) in exportformular(s).monate
    with pytest.raises(PaulSeitenFehler):exportformular(s.replace('action="mgrqispi.dll"','action="https://fremd.invalid/scripts/mgrqispi.dll"'))
