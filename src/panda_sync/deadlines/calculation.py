"""Pure date calculation; missing required references discard the whole semester."""
from dataclasses import dataclass
from datetime import date, time, timedelta
from panda_sync.deadlines.holidays import next_workday


class ReferenceMissing(ValueError):
    pass


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    titel: str
    typ: str
    geltungsbereich: str
    begin: date
    finish: date
    time_start: time | None = None
    time_end: time | None = None
    exam: str | None = None
    vorbehalt: str | None = None


def calculate(file, semester, *, references, exams=()):
    kind=semester[:2];year=int(semester[2:6])
    rules={r['id']:r for r in file.rules}
    cache={}
    def season(sequence):
        return (('SS',year+1) if kind=='WS' else ('WS',year)) if sequence else (kind,year)
    def calendar_year(month,sequence):
        a,j=season(sequence)
        return j+int(a=='WS' and month<=3)
    def point(ref,sequence=False):
        if ref.endswith('@folgesemester'):
            ref=ref.removesuffix('@folgesemester');sequence=True
        if ref in ('semester.beginn','semester.ende','vorlesungszeit.beginn'):
            if sequence or ref not in references:raise ReferenceMissing('rule_reference_missing')
            return references[ref]
        id,field=ref.split('.')
        key=(id,field,sequence)
        if key not in cache:cache[key]=expression(rules[id][field],sequence)
        return cache[key]
    def expression(a,sequence=False,exam=None):
        aart,j=season(sequence)
        if set(a)=={'WS','SS'}:return expression(a[aart],sequence,exam)
        if 'tag_monat' in a:
            s=a['tag_monat'][aart];tag,month=int(s[:2]),int(s[3:5]);d=date(calendar_year(month,sequence),month,tag)
        elif 'datum' in a:
            # Concrete semester values have no implicit fallback.
            key=f'WS{j}-{(j+1)%100:02d}' if aart=='WS' else f'SS{j}'
            if key not in a['datum']:raise ReferenceMissing('rule_reference_missing')
            v=a['datum'][key];d=v if type(v) is date else date.fromisoformat(v)
        elif 'bezug' in a:
            d=exam if a['bezug']=='pruefungstermin' else point(a['bezug'],sequence)
            if d is None:raise ReferenceMissing('rule_reference_missing')
            d+=timedelta(days=a.get('tage',0))
        elif 'nter_wochentag' in a:
            n=a['nter_wochentag'];first=date(calendar_year(n['monat'],sequence),n['monat'],1)
            if n['n']==-1:
                next_month=date(first.year+1,1,1) if first.month==12 else date(first.year,first.month+1,1)
                last=next_month-timedelta(days=1)
                d=last-timedelta(days=(last.weekday()-n['wochentag'])%7)
            else:d=first+timedelta(days=(n['wochentag']-first.weekday())%7+7*(n['n']-1))
        else:
            n=a['wochentag_folgewoche'];b=point(n['bezug'],sequence)
            d=b+timedelta(days=7-b.weekday()+n['wochentag'])
        return next_workday(d) if a.get('werktag')=='naechster' else d
    results=[]
    for r in file.rules:
        dynamic=r['beginn'].get('bezug')=='pruefungstermin'
        for exam,date_value in (exams if dynamic else ((None,None),)):
            begin=expression(r['beginn'],exam=date_value) if dynamic else point(r['id']+'.beginn')
            finish=expression(r['ende'],exam=date_value) if 'ende' in r else begin
            if finish<begin:raise ReferenceMissing('rule_reference_missing')
            u=r.get('uhrzeiten',{});u=u.get(semester,u.get(kind))
            results.append(RuleResult(r['id'],r['titel'],r['typ'],r['geltungsbereich'],begin,finish,
                time.fromisoformat(u['beginn']) if u else None,time.fromisoformat(u['ende']) if u else None,
                exam,r.get('vorbehalt')))
    return tuple(results)
