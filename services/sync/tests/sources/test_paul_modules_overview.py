"""Plan paul-modules (D565, D566): lecture weeks, assignment PANDA course → module and the file general/modules.md."""
from datetime import date
from decimal import Decimal
import pytest
from upb_sync.sources.paul_pages import ModuleDetails,CourseElement
from upb_sync.sources.paul_modules import Course,lecture_weeks,overview

WS={'begin':'2026-10-12','end':'2027-02-05'};XMAS=(date(2026,12,23),date(2027,1,6))


def module(number,name,credits,duration,courses,context=('Informatik Bachelor v4','Hauptfach'),electives=0,mandatory=True):
    return ModuleDetails(number,name,Decimal(credits),duration,electives,context,
                         (CourseElement('K'+number[1:]+'1',name,mandatory,tuple(courses)),) if courses is not None else ())


RWCE=module('M.079.4067','Real World Crypto Engineering','6.0',1,['L.079.05704'],('Computer Science Master v1','Focus Area','Security'))
B1=module('M.052.4050','B1 - Kognitionspsychologie','10.0',2,['L.052.12010','L.052.12012'],electives=1)
THESIS=module('A.079.2910','Bachelor-Abschlussarbeit','15.0',1,None)


@pytest.mark.parametrize('period,free,weeks',[
    (WS,XMAS,Decimal('14.8')),  # fixture tests/fixtures/uniweb/termine.html: (85 - 11) / 5
    ({'begin':'2027-04-05','end':'2027-07-16'},None,Decimal('15')),  # SS 2027, P empty
    # review PM-R4/PM-R6: only working days of P ∩ V are subtracted
    (WS,(date(2026,10,5),date(2026,10,16)),Decimal('16')),  # P starts before V: 12.–16.10. (5 days)
    (WS,(date(2027,2,1),date(2027,2,20)),Decimal('16')),  # P ends after V: 1.–5.2. (5 days)
    (WS,(date(2027,3,1),date(2027,3,31)),Decimal('17')),  # P completely outside V
])
def test_lecture_weeks_computed(period,free,weeks):
    assert lecture_weeks(period,free)==weeks


@pytest.mark.parametrize('period,free',[
    (None,None),  # lecture period missing (not yet published)
    ({'begin':'2027-02-05','end':'2026-10-12'},None),  # end < begin
    (WS,(date(2026,10,1),date(2027,2,28))),  # P covers V: W = 0
    ({'begin':'2026-11-14','end':'2026-11-15'},None),  # Saturday–Sunday only: W = 0
])
def test_lecture_weeks_unknown(period,free):
    assert lecture_weeks(period,free) is None


def text(courses,modules=(RWCE,B1,THESIS),weeks=Decimal('14.8')):
    return overview('WS2026-27',courses,modules,weeks)


def test_unique_module_computed_and_in_partial_sum():
    t=text([Course('Real World Crypto Engineering','L.079.05704.WS2627')])
    assert '| Real World Crypto Engineering | L.079.05704 | M.079.4067 Real World Crypto Engineering | K.079.40671 Real World Crypto Engineering, Pflicht | 6,0 | 1 | 12,2 |' in t
    assert '**Teilsumme der eindeutig zugeordneten Module: 12,2 h je Vorlesungswoche** (180,0 h im Semester, 1 Modul).' in t
    assert '| M.079.4067 Real World Crypto Engineering | Computer Science Master v1 › Focus Area › Security | 6,0 | 1 | 0 | 180,0 | 12,2 |' in t
    assert 'Summe' not in t.replace('Teilsumme','')


def test_two_courses_of_one_module_share_the_value_and_count_once():
    t=text([Course('Einführung in die Psychologie','L.052.12010'),Course('Kognitionspsychologie','L.052.12012 Kogni')])
    assert '| 10,0 | 2 | 10,1 (Modulwert, geteilt mit „Kognitionspsychologie“) |' in t
    assert '| 10,0 | 2 | 10,1 (Modulwert, geteilt mit „Einführung in die Psychologie“) |' in t
    assert '(150,0 h im Semester, 1 Modul)' in t


def test_excluded_courses_and_modules_are_listed():
    other=module('M.079.4070','Andere Veranstaltung','6.0',1,['L.079.05704'])
    t=text([Course('Real World Crypto Engineering','L.079.05704'),Course('Vorkurs','Vorkurs Mathe'),Course('Fremd','L.999.00001'),
            Course('Kognitionspsychologie','L.052.12012')],(RWCE,B1,THESIS,other))
    assert '| Vorkurs | – | keine LV-Nummer im Kurznamen |' in t
    assert '| Fremd | L.999.00001 | LV-Nummer in keinem eigenen Modul |' in t
    assert '| Real World Crypto Engineering | L.079.05704 | M.079.4067 Real World Crypto Engineering; M.079.4070 Andere Veranstaltung |' in t
    # a module reached only through an ambiguous course is not in the partial sum (review PM-R3)
    assert 'Nicht enthalten: 2 Kurse ohne Modul, 1 Kurs mit mehrdeutigem Modul, 3 Module ohne eindeutig zugeordneten PANDA-Kurs' in t
    assert 'Zusätzlicher Aufwand aus diesen Einträgen ist nicht berücksichtigt; ob und in welcher Höhe er dieses Semester anfällt, ist unbekannt.' in t
    for m in ('| M.079.4067 Real World Crypto Engineering | Computer Science Master v1','| A.079.2910 Bachelor-Abschlussarbeit |','| M.079.4070 Andere Veranstaltung |'):
        assert m in t.split('### Module ohne eindeutig zugeordneten PANDA-Kurs')[1]
    assert '(150,0 h im Semester, 1 Modul)' in t


def test_explanation_in_the_file():
    t=text([Course('Real World Crypto Engineering','L.079.05704')])
    assert 'Credits × 30 h (Allgemeine Bestimmungen EIM, § 6 Abs. 2) ÷ Dauer in Semestern ÷ 14,8 Vorlesungswochen' in t
    assert 'gleichmäßig auf die Dauer verteilt' in t and 'teilen sich einen Modulwert' in t and 'Prüfungsvorbereitung' in t
    assert '### Kurse ohne Modul' not in t and '### Kurse mit mehrdeutigem Modul' not in t  # empty subsections omitted


def test_unknown_lecture_weeks_keep_hours_per_semester():
    t=text([Course('Kognitionspsychologie','L.052.12012')],weeks=None)
    assert '| 10,0 | 2 | unbekannt |' in t and '| 150,0 | unbekannt |' in t
    assert '**Teilsumme der eindeutig zugeordneten Module: 150,0 h im Semester** (1 Modul); h je Vorlesungswoche unbekannt' in t


def test_without_panda_courses_all_modules_are_listed():
    """L-MOD3 round 2: the file exists whenever the module reading is complete; without PANDA courses of the semester
    every module is listed as without course and a note says why."""
    t=text([])
    assert 'Keine PANDA-Kurse dieses Semesters im Bestand' in t
    assert '**Teilsumme der eindeutig zugeordneten Module: 0,0 h je Vorlesungswoche** (0,0 h im Semester, 0 Module).' in t
    assert 'Nicht enthalten: 3 Module ohne eindeutig zugeordneten PANDA-Kurs in diesem Semester' in t
    for m in ('| A.079.2910 Bachelor-Abschlussarbeit |','| M.052.4050 B1 - Kognitionspsychologie |','| M.079.4067 Real World Crypto Engineering |'):
        assert m in t
    assert '## Kurse\n' not in t and '### Kurse ohne Modul' not in t


def test_no_partial_sum_without_assignment():
    t=text([Course('Vorkurs','Vorkurs')])
    assert 'Keine PANDA-Kurse' not in t
    assert '**Teilsumme der eindeutig zugeordneten Module: 0,0 h je Vorlesungswoche** (0,0 h im Semester, 0 Module).' in t
    assert '## Kurse\n' not in t and '## Module in der Teilsumme' not in t


def test_cells_masked_and_output_deterministic():
    odd=module('M.079.4999','A | B\nC','6.0',1,['L.079.09999'])
    a=text([Course('Z | Kurs','L.079.09999'),Course('A','Vorkurs')],(odd,RWCE));b=text([Course('A','Vorkurs'),Course('Z | Kurs','L.079.09999')],(RWCE,odd))
    assert a==b and 'Z \\| Kurs' in a and 'A \\| B C' in a


def test_six_digit_course_number_in_the_short_name():
    """L-MOD3: project groups have course numbers with six digits after the second dot."""
    pg=module('M.079.4201','Project Group','20.0',1,['L.079.070402'])
    t=text([Course('PG A','L.079.070402.SS26'),Course('Zu lang','L.079.0704021')],(pg,))
    assert '| PG A | L.079.070402 | M.079.4201 Project Group |' in t and '| Zu lang | – | keine LV-Nummer im Kurznamen |' in t


def test_winter_semester_without_known_break_has_unknown_weeks():
    """Code review PMC-2: a winter semester without the lecture-free time (e.g. general store missing) gives no weekly
    value instead of one about 12 % too low; a summer semester has no such break and is computed."""
    from upb_sync.sources.paul_modules import semester_weeks
    assert semester_weeks('WS2026-27',WS,None) is None
    assert semester_weeks('WS2026-27',WS,XMAS)==Decimal('14.8')
    assert semester_weeks('SS2027',{'begin':'2027-04-05','end':'2027-07-16'},None)==Decimal('15')
    t=text([Course('Kognitionspsychologie','L.052.12012')],weeks=None)
    assert 'unbekannt: Vorlesungszeit oder vorlesungsfreie Zeit von Uni-Web fehlt' in t
