"""Plan paul-modules (D565, D566): PANDA course → PAUL module, estimated workload and the readable file
`general/modules.md`; pure, no requests and no writing."""
import re
from dataclasses import dataclass
from datetime import date,timedelta
from decimal import Decimal,ROUND_HALF_UP
from upb_sync_core.output.views import _cell

HOURS_PER_CREDIT=Decimal(30)  # Allgemeine Bestimmungen EIM (AM.Uni.PB 31.24, 24.05.2024) § 6 Abs. 2; only in code
_LV=re.compile(r'(?<![A-Za-z0-9])L\.[0-9]{3}\.[0-9]{5,6}(?![0-9])')  # six digits: project groups (L-MOD3)


@dataclass(frozen=True)
class Course:
    name: str  # name of the course folder (D93)
    shortname: str


def _workdays(begin,end):
    return sum(1 for i in range((end-begin).days+1) if (begin+timedelta(days=i)).weekday()<5) if end>=begin else 0


def lecture_weeks(period,free):
    """W(S) = (Mon–Fri of the lecture period V − Mon–Fri of the lecture-free time P inside V) ÷ 5 (review PM-R4);
    None without a valid lecture period or with W ≤ 0."""
    if period is None:return None
    begin,end=date.fromisoformat(period['begin']),date.fromisoformat(period['end'])
    if end<begin:return None
    days=_workdays(begin,end)
    if free is not None:days-=_workdays(max(free[0],begin),min(free[1],end))
    return Decimal(days)/5 if days>0 else None


def semester_weeks(semester,period,free):
    """Code review PMC-2: a winter semester has a lecture-free time at Christmas; without it the weekly value would be
    about 12 % too low, so it stays unknown. A summer semester has none."""
    if semester.startswith('WS') and free is None:return None
    return lecture_weeks(period,free)


def _num(value):
    return str(value.quantize(Decimal('0.1'),rounding=ROUND_HALF_UP)).replace('.',',')


def _plural(n,one,many):
    return f'{n} {one if n==1 else many}'


def _table(head,rows):
    return '\n'.join(['| '+' | '.join(head)+' |','|'+'---|'*len(head),*('| '+' | '.join(_cell(c) for c in r)+' |' for r in rows)])


def overview(semester,courses,modules,weeks):
    """Text of `general/modules.md` of `semester`. Only modules with a uniquely assigned course of the semester enter
    the partial sum (D565); everything left out is listed. Without PANDA courses (e.g. a PAUL-only run before the first
    PANDA run) every module is listed as without course (L-MOD3 round 2)."""
    hours={m.number:m.credits*HOURS_PER_CREDIT/m.duration for m in modules}
    weekly=lambda n:_num(hours[n]/weeks) if weeks else 'unbekannt'
    label=lambda m:f'{m.number} {m.name}'
    assigned=[];unknown=[];ambiguous=[]
    for c in sorted(courses,key=lambda c:(c.name.casefold(),c.name,c.shortname)):
        lvs=list(dict.fromkeys(_LV.findall(c.shortname)))
        found=[m for m in sorted(modules,key=lambda m:m.number) if any(lv in e.courses for e in m.elements for lv in lvs)]
        if not lvs:unknown.append((c.name,'–','keine LV-Nummer im Kurznamen'))
        elif not found:unknown.append((c.name,', '.join(lvs),'LV-Nummer in keinem eigenen Modul'))
        elif len(found)>1:ambiguous.append((c.name,', '.join(lvs),'; '.join(label(m) for m in found)))
        else:assigned.append((c,lvs,found[0]))
    counted=sorted({m.number:m for _,_,m in assigned}.values(),key=lambda m:m.number)
    others=[m for m in sorted(modules,key=lambda m:m.number) if m.number not in {x.number for x in counted}]
    total=sum((hours[m.number] for m in counted),Decimal(0))
    parts=[]
    count=_plural(len(counted),'Modul','Module')
    if weeks:
        parts.append(f'**Teilsumme der eindeutig zugeordneten Module: {_num(total/weeks)} h je Vorlesungswoche** ({_num(total)} h im Semester, {count}).')
    else:
        parts.append(f'**Teilsumme der eindeutig zugeordneten Module: {_num(total)} h im Semester** ({count}); h je Vorlesungswoche unbekannt (Vorlesungszeit oder vorlesungsfreie Zeit von Uni-Web fehlt).')
    left=[x for x in (_plural(len(unknown),'Kurs','Kurse')+' ohne Modul' if unknown else '',
                      _plural(len(ambiguous),'Kurs','Kurse')+' mit mehrdeutigem Modul' if ambiguous else '',
                      _plural(len(others),'Modul','Module')+' ohne eindeutig zugeordneten PANDA-Kurs in diesem Semester' if others else '') if x]
    if not courses:
        parts[-1]+=('\nKeine PANDA-Kurse dieses Semesters im Bestand (PANDA noch nicht gelesen oder in keinem Kurs dieses '
                    'Semesters eingeschrieben); alle Module stehen unter „Nicht in der Teilsumme“.')
    if left:
        parts[-1]+=('\nNicht enthalten: '+', '.join(left)+' (Listen unten). Zusätzlicher Aufwand aus diesen Einträgen ist nicht '
                    'berücksichtigt; ob und in welcher Höhe er dieses Semester anfällt, ist unbekannt.')
    w=f'{_num(weeks)} Vorlesungswochen' if weeks else 'Vorlesungswochen (unbekannt: Vorlesungszeit oder vorlesungsfreie Zeit von Uni-Web fehlt)'
    sections=['## Teilsumme der eindeutig zugeordneten Module\n\n'+parts[0],
              '## So ist geschätzt\n\n'
              f'- Je Modul: Credits × 30 h (Allgemeine Bestimmungen EIM, § 6 Abs. 2) ÷ Dauer in Semestern ÷ {w} (Uni-Web: '
              'Werktage der Vorlesungszeit ohne vorlesungsfreie Zeit, ÷ 5).\n'
              '- Module über mehrere Semester: gleichmäßig auf die Dauer verteilt; PAUL sagt nicht, wie viel in dieses '
              'Semester fällt.\n'
              '- Mehrere Kurse eines Moduls teilen sich einen Modulwert; er steht bei jedem dieser Kurse und zählt in der '
              'Teilsumme einmal.\n'
              '- Prüfungsvorbereitung steckt in den Credits, wird aber auf die Vorlesungswochen verteilt.']
    if assigned:
        rows=[]
        for c,lvs,m in assigned:
            roles='; '.join(f'{e.number} {e.name}, '+('Pflicht' if e.mandatory else 'Wahl') for e in m.elements if any(lv in e.courses for lv in lvs))
            shared=[x.name for x,_,y in assigned if y.number==m.number and x is not c]
            value=weekly(m.number)+(' (Modulwert, geteilt mit '+', '.join(f'„{s}“' for s in shared)+')' if shared else '')
            rows.append((c.name,', '.join(lvs),label(m),roles,_num(m.credits),str(m.duration),value))
        sections.append('## Kurse\n\n'+_table(('Kurs','LV','Modul','Rolle im Modul','Credits','Dauer','h je Woche'),rows))
        sections.append('## Module in der Teilsumme\n\n'+_table(('Modul','Kontext','Credits','Dauer','Wahlkurse','h im Semester','h je Woche'),
            [(label(m),' › '.join(m.context),_num(m.credits),str(m.duration),str(m.electives),_num(hours[m.number]),weekly(m.number)) for m in counted]))
    if left:
        rest=['## Nicht in der Teilsumme']
        if unknown:rest.append('### Kurse ohne Modul\n\n'+_table(('Kurs','LV','Grund'),unknown))
        if ambiguous:rest.append('### Kurse mit mehrdeutigem Modul\n\n'+_table(('Kurs','LV','mögliche Module'),ambiguous))
        if others:rest.append('### Module ohne eindeutig zugeordneten PANDA-Kurs in diesem Semester\n\n'+_table(('Modul','Kontext','Credits','Dauer'),
            [(label(m),' › '.join(m.context),_num(m.credits),str(m.duration)) for m in others]))
        sections.append('\n\n'.join(rest))
    return f'# Module und Aufwand – {semester}\n\nQuelle: PAUL „Modulübersicht“ und Moduldetails, Kurse aus PANDA.\n\n'+'\n\n'.join(sections)+'\n'
