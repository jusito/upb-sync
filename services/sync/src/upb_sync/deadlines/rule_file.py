"""Strict deadline rule file, read exclusively with SafeLoader."""
import re
from dataclasses import dataclass
from datetime import date, time
import yaml
from upb_sync_core.output.errors import ErrorCode


class RulesInvalid(ValueError):
    error = ErrorCode.RULES_INVALID


@dataclass(frozen=True)
class RuleFile:
    checked: date
    rules: tuple[dict, ...]


class _Loader(yaml.SafeLoader):
    pass


def _mapping(loader,node):
    pairs=loader.construct_pairs(node)
    if len({k for k,v in pairs})!=len(pairs):
        raise ValueError('duplicate key')
    return dict(pairs)

_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,_mapping)


def _fields(d,required,optional=()):
    if not isinstance(d,dict) or not set(required)<=d.keys() or d.keys()-set(required)-set(optional):
        raise ValueError('rule fields')


def _text(x):
    if not isinstance(x,str) or not x.strip():raise ValueError('rule text')


def _expression(a,ids):
    if isinstance(a,dict) and set(a)=={'WS','SS'}:
        for x in a.values():_expression(x,ids)
        return
    _fields(a,(),('day_month','reference','days','workday','date','nth_weekday','weekday_next_week'))
    forms=set(a)&{'day_month','reference','date','nth_weekday','weekday_next_week'}
    if len(forms)!=1:raise ValueError('date form')
    if 'workday' in a and a['workday']!='next':raise ValueError('workday')
    if 'days' in a and (type(a['days']) is not int or 'reference' not in a):raise ValueError('days')
    if 'day_month' in a:
        _fields(a['day_month'],('WS','SS'))
        for x in a['day_month'].values():
            if not isinstance(x,str) or not re.fullmatch(r'[0-9]{2}\.[0-9]{2}\.',x):raise ValueError('day/month')
            date(2000,int(x[3:5]),int(x[:2]))
    if 'date' in a:
        if not isinstance(a['date'],dict) or not a['date']:raise ValueError('fixed date')
        for k,v in a['date'].items():
            if not re.fullmatch(r'WS[0-9]{4}-[0-9]{2}|SS[0-9]{4}',k):raise ValueError('Semester')
            if type(v) is not date:date.fromisoformat(v)
    if 'reference' in a:
        b=a['reference']
        if b!='exam-date' and b not in ('semester.begin','semester.end','lecture-period.begin'):
            m=re.fullmatch(r'([a-z0-9-]+)\.(begin|end)(@next-semester)?',b) if isinstance(b,str) else None
            if not m or m[1] not in ids:raise ValueError('reference')
    if 'nth_weekday' in a:
        n=a['nth_weekday'];_fields(n,('month','weekday','n'))
        for k,lo,hi in [('month',1,12),('weekday',0,6),('n',-1,4)]:
            if type(n[k]) is not int or not lo<=n[k]<=hi or (k=='n' and n[k]==0):raise ValueError('weekday')
    if 'weekday_next_week' in a:
        n=a['weekday_next_week'];_fields(n,('reference','weekday'))
        _expression({'reference':n['reference']},ids)
        if type(n['weekday']) is not int or not 0<=n['weekday']<=6:raise ValueError('weekday')


def check(unparsed):
    try:
        _fields(unparsed,('version','checked','rules'))
        if type(unparsed['version']) is not int or unparsed['version']!=2 or not isinstance(unparsed['rules'],list) or not unparsed['rules']:
            raise ValueError('version/rules')
        date_value=unparsed['checked'] if type(unparsed['checked']) is date else date.fromisoformat(unparsed['checked'])
        ids=[r['id'] for r in unparsed['rules']]
        if len(set(ids))!=len(ids) or any(not isinstance(x,str) or not re.fullmatch(r'[a-z0-9-]+',x) for x in ids):raise ValueError('IDs')
        graph={}
        for r in unparsed['rules']:
            _fields(r,('id','topic','scope','type','title','begin'),('end','times','caveat','note','faculties'))
            if r['topic'] not in ('course-registration','course-deregistration','exam-registration','exam-deregistration') or r['type'] not in ('registration','deregistration') or r['scope'] not in ('general','faculty-kw','teaching-units'):raise ValueError('rule type')
            _text(r['title'])
            if 'note' in r:_text(r['note'])
            if r.get('caveat','cutoff-date-unclear')!='cutoff-date-unclear':raise ValueError('caveat')
            if 'faculties' in r:
                f=r['faculties']  # plan calendar-tweaks §5.1 (D351): non-empty, non-kw and kw, no repetition
                if not isinstance(f,list) or not f or any(x not in ('non-kw','kw') for x in f) or len(set(f))!=len(f):
                    raise ValueError('faculties')
            for field in ('begin','end'):
                if field in r:_expression(r[field],ids)
            times=r.get('times',{})
            if not isinstance(times,dict):raise ValueError('times of day')
            for sem,u in times.items():
                if not isinstance(sem,str) or not re.fullmatch(r'WS|SS|WS[0-9]{4}-[0-9]{2}|SS[0-9]{4}',sem):raise ValueError('time-of-day semester')
                _fields(u,('begin','end','evidence'));_text(u['evidence'])
                for f in ('begin','end'):
                    if not isinstance(u[f],str) or not re.fullmatch(r'[0-9]{2}:[0-9]{2}',u[f]):raise ValueError('time of day')
                    time.fromisoformat(u[f])
            for field in ('begin','end'):
                if field not in r:continue
                def references(a):
                    if set(a)=={'WS','SS'}:return [b for x in a.values() for b in references(x)]
                    b=a.get('reference',a.get('weekday_next_week',{}).get('reference',''))
                    return [b.split('@')[0]] if b.split('.')[0] in ids else []
                graph[r['id']+'.'+field]=references(r[field])
        visited,active=set(),set()
        def search(k):
            if k in active:raise ValueError('cycle')
            if k in visited:return
            active.add(k)
            for z in graph.get(k,()):
                if z not in graph:raise ValueError('missing rule part')
                search(z)
            active.remove(k);visited.add(k)
        for k in graph:search(k)
        return RuleFile(date_value,tuple(unparsed['rules']))
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError,RecursionError):
        raise RulesInvalid('rules_invalid') from None


def load(path):
    try:
        with open(path,encoding='utf-8') as f:unparsed=yaml.load(f,Loader=_Loader)
        return check(unparsed)
    except (yaml.YAMLError,UnicodeError,ValueError,TypeError):
        raise RulesInvalid('rules_invalid') from None
