"""Pure date calculation; missing required references discard the whole semester."""
from dataclasses import dataclass
from datetime import date, time, timedelta
from upb_sync.deadlines.holidays import next_workday


class ReferenceMissing(ValueError):
    pass


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    title: str
    type: str
    scope: str
    begin: date
    finish: date
    time_start: time | None = None
    time_end: time | None = None
    exam: str | None = None
    caveats: str | None = None
    faculties: frozenset[str] = frozenset({'non-kw'})


def faculties_of(rule):
    """Plan calendar-tweaks §5.1 (D342, D351): the field `faculties`, else kw for `faculty-kw`, non-kw otherwise."""
    if 'faculties' in rule:return frozenset(rule['faculties'])
    return frozenset({'kw'} if rule['scope']=='faculty-kw' else {'non-kw'})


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
        if ref.endswith('@next-semester'):
            ref=ref.removesuffix('@next-semester');sequence=True
        if ref in ('semester.begin','semester.end','lecture-period.begin'):
            if sequence or ref not in references:raise ReferenceMissing('rule_reference_missing')
            return references[ref]
        id,field=ref.split('.')
        key=(id,field,sequence)
        if key not in cache:cache[key]=expression(rules[id][field],sequence)
        return cache[key]
    def expression(a,sequence=False,exam=None):
        aart,j=season(sequence)
        if set(a)=={'WS','SS'}:return expression(a[aart],sequence,exam)
        if 'day_month' in a:
            s=a['day_month'][aart];tag,month=int(s[:2]),int(s[3:5]);d=date(calendar_year(month,sequence),month,tag)
        elif 'date' in a:
            # Concrete semester values have no implicit fallback.
            key=f'WS{j}-{(j+1)%100:02d}' if aart=='WS' else f'SS{j}'
            if key not in a['date']:raise ReferenceMissing('rule_reference_missing')
            v=a['date'][key];d=v if type(v) is date else date.fromisoformat(v)
        elif 'reference' in a:
            d=exam if a['reference']=='exam-date' else point(a['reference'],sequence)
            if d is None:raise ReferenceMissing('rule_reference_missing')
            d+=timedelta(days=a.get('days',0))
        elif 'nth_weekday' in a:
            n=a['nth_weekday'];first=date(calendar_year(n['month'],sequence),n['month'],1)
            if n['n']==-1:
                next_month=date(first.year+1,1,1) if first.month==12 else date(first.year,first.month+1,1)
                last=next_month-timedelta(days=1)
                d=last-timedelta(days=(last.weekday()-n['weekday'])%7)
            else:d=first+timedelta(days=(n['weekday']-first.weekday())%7+7*(n['n']-1))
        else:
            n=a['weekday_next_week'];b=point(n['reference'],sequence)
            d=b+timedelta(days=7-b.weekday()+n['weekday'])
        return next_workday(d) if a.get('workday')=='next' else d
    results=[]
    for r in file.rules:
        dynamic=r['begin'].get('reference')=='exam-date'
        for exam,date_value in (exams if dynamic else ((None,None),)):
            begin=expression(r['begin'],exam=date_value) if dynamic else point(r['id']+'.begin')
            finish=expression(r['end'],exam=date_value) if 'end' in r else begin
            if finish<begin:raise ReferenceMissing('rule_reference_missing')
            u=r.get('times',{});u=u.get(semester,u.get(kind))
            results.append(RuleResult(r['id'],r['title'],r['type'],r['scope'],begin,finish,
                time.fromisoformat(u['begin']) if u else None,time.fromisoformat(u['end']) if u else None,
                exam,r.get('caveat'),faculties_of(r)))
    return tuple(results)
