"""Plan paul-modules: parsers of the module overview (C10) and the module details (C11); no requests."""
from decimal import Decimal
import pytest
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.paul_pages import module_list,module_details,PaulPageError,ModuleRow
from helpers.paul_mock import modules_page,module_details_page,module_row,blob,third

SESSION='382915640017263'
ROWS=[module_row('M.079.4067','Real World Crypto Engineering','6,0',third(),blob()),
      module_row('M.052.4050','B1 - Kognitionspsychologie und psychologische Methoden :: NF-PSY INF-BA v3','10,0',third(),blob(40)),
      module_row('A.079.2910','Bachelor-Abschlussarbeit','15,0',third(),blob(16))]
B1=('B1 - Kognitionspsychologie und psychologische Methoden :: NF-PSY INF-BA v3','10,0',2,1,
    ['Nebenfach/Studium Generale','Nebenfach','Psychologie für Informatik Bachelor v4','Pflichtmodul'],
    [('K.052.40501','B1.I - Einführung in die Psychologie+Tutorium','Ja','2,0',[('L.052.12010','Einführung in die Psychologie','WS 2026/27')]),
     ('K.052.40503','B1.II - Entwicklungspsychologie','Nein','2,0',[]),
     ('K.052.40504','B1.II - Einführung in die Kognitionspsychologie','Nein','2,0',[('L.052.12012','Einführung in die Kognitionspsychologie','SS 2026'),('L.052.12391','Übung','')]),
     ('K.052.40505','B1.III - Empirische Methoden','Ja','',[])])


def rows(page=None,current='WS2026-27'):
    return module_list(modules_page(ROWS,SESSION) if page is None else page,SESSION,current).rows


def unknown(call):
    with pytest.raises(PaulPageError) as e:call()
    assert e.value.error==ErrorCode.PAUL_MODULES_UNKNOWN


def test_module_list_rows_credits_and_links():
    r=rows()
    assert [x.number for x in r]==['M.079.4067','M.052.4050','A.079.2910']
    assert [x.credits for x in r]==[Decimal('6.0'),Decimal('10.0'),Decimal('15.0')]
    assert r[1].name.startswith('B1 - Kognitionspsychologie')
    for x,want in zip(r,ROWS):
        assert x.third==want['third'] and x.blob==want['blob']
        assert x.url==f'https://paul.uni-paderborn.de/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME=MODULEDETAILS&ARGUMENTS=-N{SESSION},-N000458,-N{want["third"]},-A{want["blob"]}'


def test_module_list_never_reads_person_names():
    text=repr(module_list(modules_page(ROWS,SESSION),SESSION,'WS2026-27'))
    assert 'Erika' not in text and 'Vorname' not in text and 'Nachname' not in text


def test_module_list_other_semester_chosen_is_unknown():
    unknown(lambda:rows(current='SS2027'))
    unknown(lambda:rows(modules_page(ROWS,SESSION,chosen='<Alle>')))


ROW='<tr class="tbdata ">\n<td class="rw rw-mod-logo">\n</td>\n<td headers="Nr." class="rw rw-mod-no">M.079.9999</td>\n<td headers="Name" class="rw rw-mod-name"><a class="link" href="/scripts/mgrqispi.dll?APPNAME=CampusNet&amp;PRGNAME=MODULEDETAILS&amp;ARGUMENTS=-N{s},-N000458,-N{t},-A{b}">X</a></td>\n<td headers="Modulverantwortliche" class="rw rw-mod-prof">N.N.</td>\n<td headers="Credits" class="rw rw-mod-credits"> 6,0</td>\n</tr>\n'


def page_with(body_rows,rows_=ROWS):
    return modules_page(rows_,SESSION,body_rows=body_rows)


@pytest.mark.parametrize('name,page',[
    # Review PM-R1: every element of the module table is classified; nothing is skipped
    ('leere Liste',lambda:modules_page([],SESSION)),
    ('unbekannte Zeilenklasse zwischen gültigen',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()).replace('tbdata ','tbdata2'))),
    ('nur unbekannte Zeilen',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()).replace('tbdata ','tbsubhead'),[])),
    ('Zeile mit vier Zellen',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()).replace('<td class="rw rw-mod-logo">\n</td>\n',''))),
    ('Zeile mit sechs Zellen',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()).replace('</tr>','<td>x</td></tr>'))),
    ('Text im tbody',lambda:page_with('mehr …\n')),
    ('Element im tbody',lambda:page_with('<div>mehr</div>\n')),
    ('zweites tbody',lambda:modules_page(ROWS,SESSION).replace('</tbody>','</tbody><tbody></tbody>')),
    ('Link außerhalb der Tabelle',lambda:modules_page(ROWS,SESSION).replace('</table>','</table><a href="/scripts/mgrqispi.dll?APPNAME=CampusNet&amp;PRGNAME=MODULEDETAILS&amp;ARGUMENTS=-N1,-N000458,-N1,-Ax">x</a>')),
    ('Text neben dem Link',lambda:modules_page(ROWS,SESSION).replace('</a></td>','</a> (alt)</td>',1)),
    ('zwei Links',lambda:modules_page(ROWS,SESSION).replace('</a></td>','</a><a href="#">y</a></td>',1)),
    ('kein Link',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()).replace('<a class="link"','<span class="link"').replace('X</a>','X</span>'))),
    ('anderer Tabellenkopf',lambda:modules_page(ROWS,SESSION).replace('>Credits</th>','>ECTS</th>')),
    ('fremde Vorlage',lambda:modules_page(ROWS,SESSION).replace('mymodules.htm','mymodules2.htm')),
    ('doppelte Nummer',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()).replace('M.079.9999','M.079.4067'))),
    ('Nummer fremder Form',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()).replace('M.079.9999','M.79.9999'))),
    ('Credits mit Punkt',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()).replace(' 6,0',' 6.0'))),
    ('Credits als Wort',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()).replace(' 6,0',' sechs'))),
    # Review PM-R2: link form; the blob has at least 16 and at most 2048 characters of [A-Za-z0-9-]
    ('Blob 15 Zeichen',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob(15)))),
    ('Blob 2049 Zeichen',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob(2049)))),
    ('Blob mit Unterstrich',lambda:page_with(ROW.format(s=SESSION,t=third(),b='a_'+blob(30)))),
    ('drittes Element 14 Ziffern',lambda:page_with(ROW.format(s=SESSION,t=third()[:14],b=blob()))),
    ('fremde Sitzung',lambda:page_with(ROW.format(s='382915640017264',t=third(),b=blob()))),
    ('Zusatzelement',lambda:page_with(ROW.format(s=SESSION,t=third(),b=blob()+',-N0'))),
])
def test_module_list_unknown(name,page):
    unknown(lambda:module_list(page(),SESSION,'WS2026-27'))


def test_module_list_accepts_the_bounds_of_the_blob():
    for n in (16,2048):
        assert rows(page_with(ROW.format(s=SESSION,t=third(),b=blob(n))))[0].number=='M.079.9999'


def details(number,spec,row=None,**kw):
    page=module_details_page(number,*spec,session=SESSION,**kw)
    return page,(row or next(r for r in rows() if r.number==number))


def test_module_details_informatics_module():
    page,row=details('M.079.4067',('Real World Crypto Engineering','6,0',1,0,['Focus Area','Security'],
                     [('K.079.40671','Real World Crypto Engineering','Ja','0,0',[('L.079.05704','Real World Crypto Engineering(in English)','WS 2026/27')])]),
                     study='Computer Science Master v1')
    d=module_details(page,row)
    assert (d.number,d.name,d.credits,d.duration,d.electives)==('M.079.4067','Real World Crypto Engineering',Decimal('6.0'),1,0)
    assert d.context==('Computer Science Master v1','Focus Area','Security')
    assert [(e.number,e.name,e.mandatory,e.courses) for e in d.elements]==[('K.079.40671','Real World Crypto Engineering',True,('L.079.05704',))]
    assert 'Erika' not in repr(d)


def test_module_details_minor_subject_with_electives():
    page,row=details('M.052.4050',B1);d=module_details(page,row)
    assert d.duration==2 and d.electives==1 and d.context[0]=='Informatik Bachelor v4' and d.context[-1]=='Pflichtmodul'
    assert [(e.number,e.mandatory,e.courses) for e in d.elements]==[('K.052.40501',True,('L.052.12010',)),('K.052.40503',False,()),
            ('K.052.40504',False,('L.052.12012','L.052.12391')),('K.052.40505',True,())]


def test_module_details_thesis_without_course_table():
    page,row=details('A.079.2910',('Bachelor-Abschlussarbeit','15,0',1,0,['Hauptfach','Abschlussarbeit'],None))
    d=module_details(page,row);assert d.elements==() and d.duration==1


def b1(transform):
    page,row=details('M.052.4050',B1);return lambda:module_details(transform(page),row)


@pytest.mark.parametrize('name,transform',[
    ('Dauer fehlt',lambda p:p.replace('<b>Dauer: </b>','<b>Länge: </b>')),
    ('Dauer doppelt',lambda p:p.replace('<b>Credits: </b>','<b>Dauer: </b>\n2\n<br /><br />\n<b>Credits: </b>')),
    ('Dauer null',lambda p:p.replace('<b>Dauer: </b>\n2','<b>Dauer: </b>\n0')),
    ('Dauer keine Zahl',lambda p:p.replace('<b>Dauer: </b>\n2','<b>Dauer: </b>\nzwei')),
    ('Wahlkurse fehlen',lambda p:p.replace('<b>Anzahl Wahlkurse: </b>\n1\n<br /><br />\n','')),
    ('Credits doppelt',lambda p:p.replace('<b>Dauer: </b>','<b>Credits: </b>\n10,0\n<br /><br />\n<b>Dauer: </b>')),
    ('Credits ungleich Zeile',lambda p:p.replace('<b>Credits: </b>\n10,0','<b>Credits: </b>\n12,0')),
    ('Modulnummer ungleich Zeile',lambda p:p.replace('M.052.4050&nbsp;','M.052.4051&nbsp;')),
    ('fremde Vorlage',lambda p:p.replace('moduledetails.htm','coursedetails.htm')),
    ('LV vor dem ersten Kurselement',lambda p:p.replace('<tr class="tbsubhead">\n<td class="rw rw-detail-logo">','<tr class="tbdata">\n<td class="tbdata"></td>\n<td><a href="#">L.052.99999</a></td>\n<td>x</td>\n<td>&nbsp;</td>\n<td>WS 2026/27</td>\n<td>&nbsp;</td>\n<td> </td>\n</tr>\n<tr class="tbsubhead">\n<td class="rw rw-detail-logo">',1)),
    ('fremde Zeilenklasse',lambda p:p.replace('<tr class="tbdata">\n<td class="tbdata"><!--logo column-->','<tr class="tbdata2">\n<td class="tbdata"><!--logo column-->',1)),
    ('LV-Zeile mit sechs Zellen',lambda p:p.replace('<td>&nbsp;</td>\n<td>\n</td>\n</tr>','<td>\n</td>\n</tr>',1)),
    ('LV-Nummer fremder Form',lambda p:p.replace('>L.052.12010<','>L.052.1201<')),
    ('Pflicht unbekannt',lambda p:p.replace('> Ja </td>','> Vielleicht </td>',1)),
    ('Kurselement fremder Form',lambda p:p.replace('>K.052.40501<','>X.052.40501<')),
    ('zwei Kurstabellen',lambda p:p.replace('<!-- Kurse END -->','<table class="tb"><caption>Kurse</caption></table>\n<!-- Kurse END -->')),
    ('LV-Link außerhalb der Kurstabelle',lambda p:p.replace('<!-- Kurse END -->','<!-- Kurse END -->\n<a href="/scripts/mgrqispi.dll?APPNAME=CampusNet&amp;PRGNAME=COURSEDETAILS&amp;ARGUMENTS=-N1">L.052.55555</a>')),
    ('Text in der Kurstabelle',lambda p:p.replace('<caption>Kurse</caption>','<caption>Kurse</caption>\nweitere Kurse …')),
    ('Kontext fehlt',lambda p:p.replace('class="breadcrumb-study"','class="study"')),
])
def test_module_details_unknown(name,transform):
    unknown(b1(transform))


def test_fixtures_equal_the_generators_and_parse():
    """Fixtures with provenance (herkunft.json) are the generator output; parsed with a session filled in."""
    from helpers.paul_mock import F
    rows_=[module_row('M.079.4067','Real World Crypto Engineering','6,0','{{THIRD1}}','Ab-'*20+'1'),
           module_row('M.052.4050',B1[0],'10,0','{{THIRD2}}','Cd-'*20+'2'),
           module_row('A.079.2910','Bachelor-Abschlussarbeit','15,0','{{THIRD3}}','Ef-'*20+'3')]
    listing=(F/'mymodules.html').read_text();assert listing==modules_page(rows_)  # third element as placeholder (pre-commit)
    for n in (1,2,3):listing=listing.replace('{{THIRD%d}}'%n,'4'+'0'*13+str(n))
    r=module_list(listing.replace('{{SESSIONNO}}',SESSION),SESSION,'WS2026-27').rows
    assert [x.number for x in r]==['M.079.4067','M.052.4050','A.079.2910']
    page=(F/'moduledetails.html').read_text()
    assert page==module_details_page('M.052.4050',B1[0],'10,0',2,1,list(B1[4]),
        [('K.052.40501','B1.I - Einführung in die Psychologie+Tutorium :: NF-PSY INF-BA','Ja','2,0',[('L.052.12010','Einführung in die Psychologie','WS 2026/27')]),
         ('K.052.40503','B1.II - Entwicklungspsychologie :: NF-PSY INF-BA','Nein','2,0',[]),
         ('K.052.40504','B1.II - Einführung in die Kognitionspsychologie :: NF-PSY INF-BA','Nein','2,0',[('L.052.12012','Einführung in die Kognitionspsychologie','SS 2026')]),
         ('K.052.40505','B1.III - Empirische Methoden :: NF-PSY INF-BA','Ja','4,0',[])])
    d=module_details(page.replace('{{SESSIONNO}}',SESSION),r[1])
    assert d.duration==2 and [e.courses for e in d.elements]==[('L.052.12010',),(),('L.052.12012',),()]


# Live check L-MOD3 round 1 (root, 2026-11-16): 3 of 16 live detail pages were rejected although legitimate.
PG=ModuleRow('M.079.4201','Project Group',Decimal('20.0'),'u',third(),blob())
ANALYSIS=ModuleRow('M.105.9611','Analysis für Informatiker',Decimal('8.0'),'u',third(),blob())


def test_project_group_with_six_digit_course_numbers():
    """M.079.4201: course numbers L.079.070402 (six digits after the second dot)."""
    page=module_details_page('M.079.4201','Project Group','20,0',1,0,['Project Group'],
        [('K.079.42011','Project Group','Ja','0,0',[('L.079.070402','Project Group: A','SS 2026'),('L.079.070404','Project Group: B','SS 2026')])],
        session=SESSION,study='Computer Science Master v1')
    d=module_details(page,PG);assert d.elements[0].courses==('L.079.070402','L.079.070404') and d.credits==Decimal('20.0')


def test_linked_courses_link_in_the_last_cell():
    """M.105.9611/M.105.9621: the last cell of a course row carries the link "Verbundene Veranstaltungen"
    (COURSEOFFERINGCLUSTER, never requested); element semester cell "1"."""
    page=module_details_page('M.105.9611','Analysis für Informatiker','8,0',1,0,['Hauptfach','1. Studienabschnitt','Mathematik (ohne NF Mathematik)'],
        [('K.105.97100','Analysis für Informatiker','Ja','0,0',[('L.105.96200','Analysis für Informatik','SS 2026',True)]),
         ('K.105.97101','Analysis für Informatiker (Übung)','Nein','0,0',[('L.105.96201','Analysis für Informatik (Übung)','SS 2026',True)])],session=SESSION)
    page=page.replace('<td class="rw rw-detail-semester"></td>','<td class="rw rw-detail-semester">1</td>')
    d=module_details(page,ANALYSIS)
    assert [e.courses for e in d.elements]==[('L.105.96200',),('L.105.96201',)]
    assert d.context==('Informatik Bachelor v4','Hauptfach','1. Studienabschnitt','Mathematik (ohne NF Mathematik)')


def analysis(transform):
    page=module_details_page('M.105.9611','Analysis für Informatiker','8,0',1,0,['Hauptfach'],
        [('K.105.97100','Analysis für Informatiker','Ja','0,0',[('L.105.96200','Analysis für Informatik','SS 2026',True)])],session=SESSION)
    return lambda:module_details(transform(page),ANALYSIS)


@pytest.mark.parametrize('name,transform',[
    ('LV-Nummer sieben Ziffern',lambda p:p.replace('>L.105.96200<','>L.105.9620000<')),
    ('LV-Nummer vier Ziffern',lambda p:p.replace('>L.105.96200<','>L.105.9620<')),
    ('anderes Ziel in der letzten Zelle',lambda p:p.replace('PRGNAME=COURSEOFFERINGCLUSTER','PRGNAME=REGISTRATION')),
    ('anderer Text in der letzten Zelle',lambda p:p.replace('>Verbundene Veranstaltungen<','>Anmelden<')),
    ('Text neben dem Link',lambda p:p.replace('Verbundene Veranstaltungen</a>\n','Verbundene Veranstaltungen</a>\nmehr\n')),
    ('zwei Links',lambda p:p.replace('Verbundene Veranstaltungen</a>\n','Verbundene Veranstaltungen</a>\n<a href="/scripts/mgrqispi.dll?APPNAME=CampusNet&amp;PRGNAME=COURSEOFFERINGCLUSTER&amp;ARGUMENTS=-N1">Verbundene Veranstaltungen</a>\n')),
    ('Link in der vierten Zelle',lambda p:p.replace('<td>&nbsp;</td>\n<td><a name="eventLink"','<td><a href="/scripts/mgrqispi.dll?APPNAME=CampusNet&amp;PRGNAME=COURSEOFFERINGCLUSTER&amp;ARGUMENTS=-N1">Verbundene Veranstaltungen</a></td>\n<td><a name="eventLink"',1)),
])
def test_last_cell_and_course_numbers_stay_strict(name,transform):
    unknown(analysis(transform))


LMOD3=('M.105.9611','Analysis für Informatiker','8,0',1,0,['Hauptfach','1. Studienabschnitt','Mathematik (ohne NF Mathematik)'],
       [('K.105.97100','Analysis für Informatiker','Ja','0,0',[('L.105.96200','Analysis für Informatik','SS 2026',True)]),
        ('K.105.97101','Analysis für Informatiker (Übung)','Nein','0,0',[('L.105.96201','Analysis für Informatik (Übung)','SS 2026',True),
                                                                          ('L.079.070402','Project Group: A','SS 2026')])])


def test_lmod3_fixture_equals_the_generator_and_parses():
    """Fixture moduledetails_lmod3.html (herkunft.json): both live shapes of L-MOD3 round 1 on one minimised page."""
    from helpers.paul_mock import F
    page=(F/'moduledetails_lmod3.html').read_text();assert page==module_details_page(*LMOD3)
    d=module_details(page.replace('{{SESSIONNO}}',SESSION),ANALYSIS)
    assert [e.courses for e in d.elements]==[('L.105.96200',),('L.105.96201','L.079.070402')]


# Code review round 1 (Claude reviewer under D71), PMC-1 and PMC-4
@pytest.mark.parametrize('name,transform',[
    ('Logozelle des Kurselements mit Text',lambda p:p.replace('<td class="rw rw-detail-logo"><!--Logo column--></td>','<td class="rw rw-detail-logo">x</td>',1)),
    ('letzte Zelle des Kurselements mit Text',lambda p:p.replace('<td class="rw rw-detail-credits"> 2,0</td>\n<td>&nbsp;</td>','<td class="rw rw-detail-credits"> 2,0</td>\n<td>mehr</td>',1)),
    ('letzte Zelle des Kurselements mit Link',lambda p:p.replace('<td class="rw rw-detail-credits"> 2,0</td>\n<td>&nbsp;</td>','<td class="rw rw-detail-credits"> 2,0</td>\n<td><a href="#">x</a></td>',1)),
    ('Semesterzelle des Kurselements mit Text',lambda p:p.replace('<td class="rw rw-detail-semester"></td>','<td class="rw rw-detail-semester">WS</td>',1)),
    ('Semesterzelle des Kurselements dreistellig',lambda p:p.replace('<td class="rw rw-detail-semester"></td>','<td class="rw rw-detail-semester">100</td>',1)),
    ('Semesterzelle des Kurselements mit Element',lambda p:p.replace('<td class="rw rw-detail-semester"></td>','<td class="rw rw-detail-semester"><b>1</b></td>',1)),
])
def test_course_element_cells_strict(name,transform):
    unknown(b1(transform))


@pytest.mark.parametrize('value',['1','12'])
def test_course_element_semester_cell_small_number(value):
    d=b1(lambda p:p.replace('<td class="rw rw-detail-semester"></td>',f'<td class="rw rw-detail-semester">{value}</td>'))()
    assert len(d.elements)==4


def test_responsible_persons_are_not_taken_into_the_labels():
    from bs4 import BeautifulSoup
    from upb_sync.sources.paul_pages import _labels
    page,_=details('M.052.4050',B1)
    td=[t for t in BeautifulSoup(page,'html.parser').find_all('td') if t.find('b',string='Kontext: ',recursive=False)][0]
    labels=_labels(td);assert 'Modulverantwortliche' not in labels and 'Erika' not in repr(labels) and labels['Dauer']==['2']
