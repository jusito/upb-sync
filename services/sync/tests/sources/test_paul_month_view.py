"""Plan paul-timetable-fallback: month view (C9), its entry links (C4 menu, C8) and the structural completeness check."""
from datetime import datetime
import pytest
from bs4 import BeautifulSoup
from helpers.paths import FIXTURES
from upb_sync.sources.paul_pages import month_view,scheduler_menu_link,month_entry_link,PaulPageError
F=FIXTURES/'paul'
SESSION='123456789012345';PERSON='87654321'
DLL='https://paul.uni-paderborn.de/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME='


def fx(name,session=SESSION,person=PERSON):
    return (F/name).read_text().replace('{{SESSIONNO}}',session).replace('{{PERSON}}',person)


def unknown(text,expected=(2026,11)):
    with pytest.raises(PaulPageError) as e:month_view(text,SESSION,PERSON,expected)
    assert e.value.error.value=='paul_month_view_unknown'


def test_month_view_entries_rooms_titles_and_links():
    v=month_view(fx('month.html'),SESSION,PERSON,(2026,11))
    got=[(s.begin,s.finish,s.location,s.title) for s in v.sessions]
    assert got==[(datetime(2026,11,2,8),datetime(2026,11,2,11),'A 1 101','Veranstaltung 1'),
        (datetime(2026,11,2,11),datetime(2026,11,2,13),'A 1 101','Veranstaltung 2'),
        (datetime(2026,11,3,9),datetime(2026,11,3,11),None,'Veranstaltung 3'),
        (datetime(2026,11,5,18),datetime(2026,11,5,20),'B 2','Veranstaltung 4 / Übung'),
        (datetime(2026,11,16,8),datetime(2026,11,16,11),'Termin entfällt','Veranstaltung 1'),
        (datetime(2026,11,19,10),datetime(2026,11,19,12),'C 3','Veranstaltung 5'),
        (datetime(2026,11,19,10),datetime(2026,11,19,12),'C 4','Veranstaltung 5')]
    assert all(s.uid is None for s in v.sessions)
    assert v.next==(DLL+f'MONTH&ARGUMENTS=-N{SESSION},-N000440,-A01.11.2026,-AN,-N{PERSON}',(2026,12))
    assert v.prev==(DLL+f'MONTH&ARGUMENTS=-N{SESSION},-N000440,-A01.11.2026,-AP,-N{PERSON}',(2026,10))
    assert 'COURSEPREP' not in repr(v)


def test_entry_links_menu_and_month():
    assert scheduler_menu_link(fx('export.html'),SESSION)==(DLL+f'SCHEDULER&ARGUMENTS=-N{SESSION},-N000440,-A,-A,-N1,-N{PERSON},-N0',PERSON)
    assert month_entry_link(fx('week.html'),SESSION,PERSON)==(DLL+f'MONTH&ARGUMENTS=-N{SESSION},-N000440,-A01.11.2026,-A,-N{PERSON}',(2026,11))


@pytest.mark.parametrize('change',['missing','foreign_session','short_person','two'])
def test_menu_link_unknown(change):
    s=fx('export.html')
    if change=='missing':s=s.replace('PRGNAME=SCHEDULER','PRGNAME=SCHEDULERPRINT')
    if change=='foreign_session':s=s.replace(f'-N{SESSION},-N000440','-N'+'9'*15+',-N000440')
    if change=='short_person':s=fx('export.html',person='123')
    if change=='two':s=s+s.split('\n')[-2].replace(PERSON,'11112222')
    with pytest.raises(PaulPageError) as e:scheduler_menu_link(s,SESSION)
    assert e.value.error.value=='paul_month_view_unknown'


@pytest.mark.parametrize('change',['missing','other_person','not_first','template'])
def test_month_entry_link_unknown(change):
    s=fx('week.html')
    if change=='missing':s=s.replace('PRGNAME=MONTH','PRGNAME=MONTHX')
    if change=='other_person':s=s.replace(f'-A,-N{PERSON}"','-A,-N11112222"')
    if change=='not_first':s=s.replace('-A01.11.2026,-A,','-A02.11.2026,-A,')
    if change=='template':s=s.replace('week.htm','month.htm')
    with pytest.raises(PaulPageError) as e:month_entry_link(s,SESSION,PERSON)
    assert e.value.error.value=='paul_month_view_unknown'


def _soup():
    return BeautifulSoup(fx('month.html'),'html.parser')


def _first_entry(s):
    return s.select_one('div.appMonth')


STRUCTURE={
    'container_without_link':lambda s:_first_entry(s).find('a').decompose(),
    'container_with_two_links':lambda s:_first_entry(s).append(BeautifulSoup('<a class="apmntLink" title="08:00 - 09:00 / X / Y">08:00 - Y</a>','html.parser')),
    'link_without_container':lambda s:_first_entry(s).insert_after(BeautifulSoup('<a class="apmntLink" title="08:00 - 09:00 / X / Y">08:00 - Y</a>','html.parser')),
    'more_hint_element':lambda s:_first_entry(s).insert_after(BeautifulSoup('<div class="more"><a href="#">mehr …</a></div>','html.parser')),
    'more_hint_text':lambda s:_first_entry(s).insert_after('weitere Termine'),
    'text_in_container':lambda s:_first_entry(s).append('+2'),
    'all_day_title':lambda s:_first_entry(s).find('a').__setitem__('title','ganztägig / A 1 101 / Veranstaltung 1'),
    'link_outside_grid':lambda s:s.select_one('div.tbhead').insert_after(BeautifulSoup('<div class="appMonth"><a class="apmntLink" title="08:00 - 09:00 / X / Y">08:00 - Y</a></div>','html.parser')),
    'empty_day_with_content':lambda s:s.select_one('div.emptyDay').append(BeautifulSoup('<span>x</span>','html.parser')),
    'other_cell_class':lambda s:s.select_one('td.tbMonthDayCell').__setitem__('class','tbMonthDayCell anders'),
    'missing_day':lambda s:s.find('div',title='17').find_parent('td').decompose(),
    'duplicate_day':lambda s:s.find('div',title='17')['title'].__class__ and s.find('div',title='17').__setitem__('title','16'),
    'end_before_start':lambda s:_first_entry(s).find('a').__setitem__('title','08:00 - 07:00 / A 1 101 / Veranstaltung 1'),
    'empty_title':lambda s:_first_entry(s).find('a').__setitem__('title','08:00 - 11:00 / A 1 101 /  '),
    'link_text_other_start':lambda s:_first_entry(s).find('a').string.replace_with('09:00 - V1'),
    'day_header_text':lambda s:s.select_one('div.tbsubhead a').string.replace_with('3'),
}


@pytest.mark.parametrize('name',sorted(STRUCTURE))
def test_structural_completeness(name):
    s=_soup();STRUCTURE[name](s);unknown(str(s))


@pytest.mark.parametrize('a,b,expected',[('November 2026','Dezember 2026',(2026,11)),('filename: month.htm','filename: week.htm',(2026,11)),('','',(2026,12))])
def test_heading_and_template(a,b,expected):
    unknown(fx('month.html').replace(a,b) if a else fx('month.html'),expected)


def test_skip_links_need_same_person_and_session():
    v=month_view(fx('month.html').replace(f'-AN,-N{PERSON}','-AN,-N11112222'),SESSION,PERSON,(2026,11))
    assert v.next is None and v.prev is not None


def test_fixture_matches_mock_month_page():
    from helpers.paul_mock import month_page
    entries={2:[('08:00 - 11:00 / A 1 101 / Veranstaltung 1','08:00 - V1'),('11:00 - 13:00 / A 1 101 / Veranstaltung 2','11:00 - V2')],
        3:[('09:00 - 11:00 /  / Veranstaltung 3','09:00 - V3')],5:[('18:00 - 20:00 / B 2 / Veranstaltung 4 / Übung','18:00 - V4')],
        16:[('08:00 - 11:00 / Termin entfällt / Veranstaltung 1','08:00 - V1')],
        19:[('10:00 - 12:00 / C 3 / Veranstaltung 5','10:00 - V5'),('10:00 - 12:00 / C 4 / Veranstaltung 5','10:00 - V5')]}
    assert month_page(2026,11,entries)==(F/'month.html').read_text()
