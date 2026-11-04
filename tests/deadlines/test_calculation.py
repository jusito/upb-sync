from datetime import date, time
from pathlib import Path
from dataclasses import replace
import pytest
from panda_sync.deadlines.rule_file import load
from panda_sync.deadlines.calculation import calculate, ReferenceMissing
R=Path(__file__).parents[2]/'config/deadline-rules.yaml'

def results(sem='WS2026-27',exams=()):
    finish=date(2027,3,31) if sem.startswith('WS') else date(int(sem[2:]),9,30)
    return {x.rule_id:x for x in calculate(load(R),sem,references={'semester.ende':finish},exams=exams)}

@pytest.mark.parametrize('id,start,finish,time_of_day',[
 ('lv-phase-1','2026-08-17','2026-09-15','08:00'),('lv-phase-2','2026-10-01','2026-10-31','08:00'),
 ('lv-abmeldung','2026-12-31','2026-12-31',None),('lv-abmeldung-kw','2027-03-31','2027-03-31',None),
 ('pruefung-phase-1','2026-10-22','2026-11-26','00:01'),('pruefung-phase-1-kw','2026-10-22','2027-01-13','08:00'),
 ('pruefung-phase-2','2027-03-01','2027-03-12','00:01'),('pruefung-abmeldung','2027-02-07','2027-02-07',None)])
def test_ws_examples(id,start,finish,time_of_day):
    x=results(exams=(('L.999.00001:Klausur',date(2027,2,9)),))[id]
    assert (x.begin,x.finish)==(date.fromisoformat(start),date.fromisoformat(finish))
    assert x.time_start==(time.fromisoformat(time_of_day) if time_of_day else None)
    assert x.time_end==(time(23,59) if time_of_day else None)
    if id=='pruefung-abmeldung':assert x.exam=='L.999.00001:Klausur' and x.vorbehalt=='stichtag-unklar'

def test_ss_no_invented_exam_times():
    e=results('SS2027')
    assert (e['lv-phase-1'].begin,e['lv-phase-1'].finish,e['lv-phase-1'].time_start)==(date(2027,2,15),date(2027,3,15),time(8))
    assert (e['pruefung-phase-1'].begin,e['pruefung-phase-1'].finish)==(date(2027,4,22),date(2027,5,27))
    assert e['pruefung-phase-1-kw'].finish==date(2027,6,30)
    assert (e['pruefung-phase-2'].begin,e['pruefung-phase-2'].finish)==(date(2027,8,30),date(2027,9,10))
    assert all(e[k].time_start is None for k in e if k.startswith('pruefung'))
    assert 'pruefung-abmeldung' not in e

def test_easter_monday_moves_actual_reference():
    e=results('SS2024')
    assert e['lv-phase-2'].begin==date(2024,4,2)
    assert e['pruefung-phase-1'].begin==date(2024,4,23)

def test_missing_required_reference_no_partial_results():
    r=load(R)
    payload=[dict(x) for x in r.rules];payload[0]['beginn']={'bezug':'vorlesungszeit.beginn'}
    with pytest.raises(ReferenceMissing):calculate(replace(r,rules=tuple(payload)),'WS2026-27',references={})

def test_concrete_time_of_day_wins_and_fixed_date():
    r=load(R);payload=[dict(x) for x in r.rules]
    payload[0]['beginn']={'datum':{'WS2026-27':'2026-08-18','SS2027':'2027-02-15'}}
    payload[0]['uhrzeiten']={**payload[0]['uhrzeiten'],'WS2026-27':{'beginn':'09:00','ende':'22:00','beleg':'synthetisch'}}
    e=calculate(replace(r,rules=tuple(payload)),'WS2026-27',references={'semester.ende':date(2027,3,31)})
    assert (e[0].begin,e[0].time_start,e[0].time_end)==(date(2026,8,18),time(9),time(22))


@pytest.mark.parametrize('year,tag',[(2026,24),(2027,30),(2028,28),(2029,27)])
def test_kw_summer_deadline_last_wednesday_instead_of_fixed_tag(year,tag):
    r=results(f'SS{year}')['pruefung-phase-1-kw']
    assert r.finish==date(year,6,tag)
    assert r.finish.weekday()==2 and (r.finish.replace(day=30)-r.finish).days<7
    assert r.time_start is None and r.time_end is None
