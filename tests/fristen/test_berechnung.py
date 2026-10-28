from datetime import date, time
from pathlib import Path
from dataclasses import replace
import pytest
from panda_sync.fristen.regeldatei import lade
from panda_sync.fristen.berechnung import berechne, BezugFehlt
R=Path(__file__).parents[2]/'config/fristen-regeln.yaml'

def ergebnisse(sem='WS2026-27',pruefungen=()):
    ende=date(2027,3,31) if sem.startswith('WS') else date(int(sem[2:]),9,30)
    return {x.regel_id:x for x in berechne(lade(R),sem,bezuege={'semester.ende':ende},pruefungen=pruefungen)}

@pytest.mark.parametrize('id,start,ende,uhr',[
 ('lv-phase-1','2026-08-17','2026-09-15','08:00'),('lv-phase-2','2026-10-01','2026-10-31','08:00'),
 ('lv-abmeldung','2026-12-31','2026-12-31',None),('lv-abmeldung-kw','2027-03-31','2027-03-31',None),
 ('pruefung-phase-1','2026-10-22','2026-11-26','00:01'),('pruefung-phase-1-kw','2026-10-22','2027-01-13','08:00'),
 ('pruefung-phase-2','2027-03-01','2027-03-12','00:01'),('pruefung-abmeldung','2027-02-07','2027-02-07',None)])
def test_ws_beispiele(id,start,ende,uhr):
    x=ergebnisse(pruefungen=(('L.999.00001:Klausur',date(2027,2,9)),))[id]
    assert (x.beginn,x.ende)==(date.fromisoformat(start),date.fromisoformat(ende))
    assert x.uhr_beginn==(time.fromisoformat(uhr) if uhr else None)
    assert x.uhr_ende==(time(23,59) if uhr else None)
    if id=='pruefung-abmeldung':assert x.pruefung=='L.999.00001:Klausur' and x.vorbehalt=='stichtag-unklar'

def test_ss_keine_erfundenen_pruefungsuhrzeiten():
    e=ergebnisse('SS2027')
    assert (e['lv-phase-1'].beginn,e['lv-phase-1'].ende,e['lv-phase-1'].uhr_beginn)==(date(2027,2,15),date(2027,3,15),time(8))
    assert (e['pruefung-phase-1'].beginn,e['pruefung-phase-1'].ende)==(date(2027,4,22),date(2027,5,27))
    assert e['pruefung-phase-1-kw'].ende==date(2027,6,30)
    assert (e['pruefung-phase-2'].beginn,e['pruefung-phase-2'].ende)==(date(2027,8,30),date(2027,9,10))
    assert all(e[k].uhr_beginn is None for k in e if k.startswith('pruefung'))
    assert 'pruefung-abmeldung' not in e

def test_ostermontag_verschiebt_tatsaechlichen_bezug():
    e=ergebnisse('SS2024')
    assert e['lv-phase-2'].beginn==date(2024,4,2)
    assert e['pruefung-phase-1'].beginn==date(2024,4,23)

def test_fehlender_pflichtbezug_keine_teilergebnisse():
    r=lade(R)
    daten=[dict(x) for x in r.regeln];daten[0]['beginn']={'bezug':'vorlesungszeit.beginn'}
    with pytest.raises(BezugFehlt):berechne(replace(r,regeln=tuple(daten)),'WS2026-27',bezuege={})

def test_konkrete_uhrzeit_gewinnt_und_festes_datum():
    r=lade(R);daten=[dict(x) for x in r.regeln]
    daten[0]['beginn']={'datum':{'WS2026-27':'2026-08-18','SS2027':'2027-02-15'}}
    daten[0]['uhrzeiten']={**daten[0]['uhrzeiten'],'WS2026-27':{'beginn':'09:00','ende':'22:00','beleg':'synthetisch'}}
    e=berechne(replace(r,regeln=tuple(daten)),'WS2026-27',bezuege={'semester.ende':date(2027,3,31)})
    assert (e[0].beginn,e[0].uhr_beginn,e[0].uhr_ende)==(date(2026,8,18),time(9),time(22))


@pytest.mark.parametrize('jahr,tag',[(2026,24),(2027,30),(2028,28),(2029,27)])
def test_kw_sommerfrist_letzter_mittwoch_statt_festem_tag(jahr,tag):
    r=ergebnisse(f'SS{jahr}')['pruefung-phase-1-kw']
    assert r.ende==date(jahr,6,tag)
    assert r.ende.weekday()==2 and (r.ende.replace(day=30)-r.ende).days<7
    assert r.uhr_beginn is None and r.uhr_ende is None
