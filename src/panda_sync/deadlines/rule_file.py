"""Strikte, ausschließlich mit SafeLoader gelesene Fristen-Regeldatei."""
import re
from dataclasses import dataclass
from datetime import date, time
import yaml
from panda_sync.output.errors import ErrorCode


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
        raise ValueError('Doppelter Schlüssel')
    return dict(pairs)

_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,_mapping)


def _fields(d,required,optional=()):
    if not isinstance(d,dict) or not set(required)<=d.keys() or d.keys()-set(required)-set(optional):
        raise ValueError('Regelfelder')


def _text(x):
    if not isinstance(x,str) or not x.strip():raise ValueError('Regeltext')


def _expression(a,ids):
    if isinstance(a,dict) and set(a)=={'WS','SS'}:
        for x in a.values():_expression(x,ids)
        return
    _fields(a,(),('tag_monat','bezug','tage','werktag','datum','nter_wochentag','wochentag_folgewoche'))
    forms=set(a)&{'tag_monat','bezug','datum','nter_wochentag','wochentag_folgewoche'}
    if len(forms)!=1:raise ValueError('Datumsform')
    if 'werktag' in a and a['werktag']!='naechster':raise ValueError('Werktag')
    if 'tage' in a and (type(a['tage']) is not int or 'bezug' not in a):raise ValueError('Tage')
    if 'tag_monat' in a:
        _fields(a['tag_monat'],('WS','SS'))
        for x in a['tag_monat'].values():
            if not isinstance(x,str) or not re.fullmatch(r'[0-9]{2}\.[0-9]{2}\.',x):raise ValueError('Tag/Monat')
            date(2000,int(x[3:5]),int(x[:2]))
    if 'datum' in a:
        if not isinstance(a['datum'],dict) or not a['datum']:raise ValueError('Fixdatum')
        for k,v in a['datum'].items():
            if not re.fullmatch(r'WS[0-9]{4}-[0-9]{2}|SS[0-9]{4}',k):raise ValueError('Semester')
            if type(v) is not date:date.fromisoformat(v)
    if 'bezug' in a:
        b=a['bezug']
        if b!='pruefungstermin' and b not in ('semester.beginn','semester.ende','vorlesungszeit.beginn'):
            m=re.fullmatch(r'([a-z0-9-]+)\.(beginn|ende)(@folgesemester)?',b) if isinstance(b,str) else None
            if not m or m[1] not in ids:raise ValueError('Bezug')
    if 'nter_wochentag' in a:
        n=a['nter_wochentag'];_fields(n,('monat','wochentag','n'))
        for k,lo,hi in [('monat',1,12),('wochentag',0,6),('n',-1,4)]:
            if type(n[k]) is not int or not lo<=n[k]<=hi or (k=='n' and n[k]==0):raise ValueError('Wochentag')
    if 'wochentag_folgewoche' in a:
        n=a['wochentag_folgewoche'];_fields(n,('bezug','wochentag'))
        _expression({'bezug':n['bezug']},ids)
        if type(n['wochentag']) is not int or not 0<=n['wochentag']<=6:raise ValueError('Wochentag')


def check(unparsed):
    try:
        _fields(unparsed,('version','geprueft','regeln'))
        if type(unparsed['version']) is not int or unparsed['version']!=1 or not isinstance(unparsed['regeln'],list) or not unparsed['regeln']:
            raise ValueError('Version/Regeln')
        date_value=unparsed['geprueft'] if type(unparsed['geprueft']) is date else date.fromisoformat(unparsed['geprueft'])
        ids=[r['id'] for r in unparsed['regeln']]
        if len(set(ids))!=len(ids) or any(not isinstance(x,str) or not re.fullmatch(r'[a-z0-9-]+',x) for x in ids):raise ValueError('IDs')
        graph={}
        for r in unparsed['regeln']:
            _fields(r,('id','thema','geltungsbereich','typ','titel','beginn'),('ende','uhrzeiten','vorbehalt','hinweis'))
            if r['thema'] not in ('lv-anmeldung','lv-abmeldung','pruefung-anmeldung','pruefung-abmeldung') or r['typ'] not in ('anmeldung','abmeldung') or r['geltungsbereich'] not in ('allgemein','fakultaet-kw','lehreinheiten'):raise ValueError('Regeltyp')
            _text(r['titel'])
            if 'hinweis' in r:_text(r['hinweis'])
            if r.get('vorbehalt','stichtag-unklar')!='stichtag-unklar':raise ValueError('Vorbehalt')
            for field in ('beginn','ende'):
                if field in r:_expression(r[field],ids)
            times=r.get('uhrzeiten',{})
            if not isinstance(times,dict):raise ValueError('Uhrzeiten')
            for sem,u in times.items():
                if not isinstance(sem,str) or not re.fullmatch(r'WS|SS|WS[0-9]{4}-[0-9]{2}|SS[0-9]{4}',sem):raise ValueError('Uhrzeitsemester')
                _fields(u,('beginn','ende','beleg'));_text(u['beleg'])
                for f in ('beginn','ende'):
                    if not isinstance(u[f],str) or not re.fullmatch(r'[0-9]{2}:[0-9]{2}',u[f]):raise ValueError('Uhrzeit')
                    time.fromisoformat(u[f])
            for field in ('beginn','ende'):
                if field not in r:continue
                def references(a):
                    if set(a)=={'WS','SS'}:return [b for x in a.values() for b in references(x)]
                    b=a.get('bezug',a.get('wochentag_folgewoche',{}).get('bezug',''))
                    return [b.split('@')[0]] if b.split('.')[0] in ids else []
                graph[r['id']+'.'+field]=references(r[field])
        visited,active=set(),set()
        def search(k):
            if k in active:raise ValueError('Zyklus')
            if k in visited:return
            active.add(k)
            for z in graph.get(k,()):
                if z not in graph:raise ValueError('Fehlender Regelteil')
                search(z)
            active.remove(k);visited.add(k)
        for k in graph:search(k)
        return RuleFile(date_value,tuple(unparsed['regeln']))
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError,RecursionError):
        raise RulesInvalid('regeln_ungueltig') from None


def load(path):
    try:
        with open(path,encoding='utf-8') as f:unparsed=yaml.load(f,Loader=_Loader)
        return check(unparsed)
    except (yaml.YAMLError,UnicodeError,ValueError,TypeError):
        raise RulesInvalid('regeln_ungueltig') from None
