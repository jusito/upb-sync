from datetime import date,datetime
import pytest
from helpers.paths import FIXTURES
from upb_sync.sources.paul_pages import exams, export_form, export_link, date_value, PaulPageError
F=FIXTURES/'paul'

def test_exams_and_semester_choice_without_action_links():
    r=exams((F/'pruefungen.html').read_text())
    assert len(r.exams)==8 and len({x.paul_course_number for x in r.exams})==6
    assert sum(x.begin is None for x in r.exams)==4
    assert len(r.semester)>=2 and sum(s.chosen for s in r.semester)==1
    assert all(x not in repr(r) for x in ('REGEXAM','EXAMUNREG','EXAMDETAILS','COURSEDETAILS','href'))
    assert any(x.begin==datetime(2027,2,9,0,1) and x.finish==datetime(2027,2,9,23,59) for x in r.exams)

@pytest.mark.parametrize('a,b,code',[('filename: exam_registration.htm','filename: fremd.htm','paul_page_unknown'),('class="tbdata"','class="anders"','paul_exams_unknown'),('class="tbdata"','class="tbdata fremd"','paul_exams_unknown')])
def test_counter_checks(a,b,code):
    with pytest.raises(PaulPageError) as e:exams((F/'pruefungen.html').read_text().replace(a,b))
    assert e.value.error.value==code

def test_empty_no_unoccupied_null_listing_and_collision():
    s=(F/'pruefungen.html').read_text()
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(s,'html.parser')
    for row in soup.select('tr.tbdata'):row.decompose()
    with pytest.raises(PaulPageError):exams(str(soup))
    soup=BeautifulSoup(s,'html.parser');row=soup.select_one('tr.tbdata');row.insert_after(BeautifulSoup(str(row),'html.parser'))
    with pytest.raises(PaulPageError) as e:exams(str(soup))
    assert e.value.error.value=='paul_exam_id_collision'

@pytest.mark.parametrize('text,start,end',[('Di, 9. Feb. 2027 00:01-23:59',datetime(2027,2,9,0,1),datetime(2027,2,9,23,59)),('9. Feb. 2027',date(2027,2,9),date(2027,2,9)),('k.Terminbuchung',None,None),('9. Fremd. 2027',None,None),('31. Feb. 2027',None,None)])
def test_date_forms(text,start,end):
    assert date_value(text)==(start,end)


def test_export_form_link_version():
    f=export_form((F/'export.html').read_text())
    assert (2026,10) in f.months and (2027,3) in f.months
    assert export_link((F/'download.html').read_text().replace('{{FILETRANSFER}}','https://paul.uni-paderborn.de/scripts/filetransfer.exe?synthetic'))=='https://paul.uni-paderborn.de/scripts/filetransfer.exe?synthetic'
    p=exams((F/'pruefungen.html').read_text().replace('14.10.008','99.0'))
    assert 'paul_version' in [x.value for x in p.warnings]
    with pytest.raises(PaulPageError):export_form('<form></form>')
    with pytest.raises(PaulPageError):export_link((F/'download.html').read_text())



def test_observed_relative_export_destination_and_week_select():
    s=(F/'export.html').read_text()
    assert 'action="mgrqispi.dll"' in s and '<select name="week">' in s
    assert (2026,10) in export_form(s).months
    with pytest.raises(PaulPageError):export_form(s.replace('action="mgrqispi.dll"','action="https://fremd.invalid/scripts/mgrqispi.dll"'))
@pytest.mark.parametrize('version,warned',[('14.10.008',False),('15.00.007',False),('15.00.008',True),('99.0',True)])
def test_known_paul_versions_field_fixes_5(version,warned):
    """Plan field-fixes-5 §2 (D569): PAUL reports 15.00.007 since about 2026-11-10; the pages parse unchanged."""
    p=exams((F/'pruefungen.html').read_text().replace('14.10.008',version))
    assert ('paul_version' in [x.value for x in p.warnings])==warned


def test_no_date_booking_marker_without_warning_field_fixes_5():
    """Plan field-fixes-5 §3 (D570): `k.Terminbuchung` is the PAUL marker for "no date booked"; the exam stays
    without a date (`raw_text` kept), but only an otherwise unreadable date warns `paul_date_unknown`."""
    s=(F/'pruefungen.html').read_text()
    r=exams(s)
    assert sum(x.begin is None and x.raw_text=='k.Terminbuchung' for x in r.exams)==4
    assert 'paul_date_unknown' not in [x.value for x in r.warnings]
    r=exams(s.replace('k.Terminbuchung','9. Fremd. 2027',1))
    assert 'paul_date_unknown' in [x.value for x in r.warnings]
