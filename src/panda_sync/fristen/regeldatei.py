"""Strikte, ausschließlich mit SafeLoader gelesene Fristen-Regeldatei."""
import re
from dataclasses import dataclass
from datetime import date, time
import yaml
from panda_sync.ausgabe.fehler import Fehler


class RegelnUngueltig(ValueError):
    fehler = Fehler.REGELN_UNGUELTIG


@dataclass(frozen=True)
class Regeldatei:
    geprueft: date
    regeln: tuple[dict, ...]


class _Loader(yaml.SafeLoader):
    pass


def _mapping(loader,node):
    paare=loader.construct_pairs(node)
    if len({k for k,v in paare})!=len(paare):
        raise ValueError('Doppelter Schlüssel')
    return dict(paare)

_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,_mapping)


def _felder(d,pflicht,optional=()):
    if not isinstance(d,dict) or not set(pflicht)<=d.keys() or d.keys()-set(pflicht)-set(optional):
        raise ValueError('Regelfelder')


def _text(x):
    if not isinstance(x,str) or not x.strip():raise ValueError('Regeltext')


def _ausdruck(a,ids):
    if isinstance(a,dict) and set(a)=={'WS','SS'}:
        for x in a.values():_ausdruck(x,ids)
        return
    _felder(a,(),('tag_monat','bezug','tage','werktag','datum','nter_wochentag','wochentag_folgewoche'))
    formen=set(a)&{'tag_monat','bezug','datum','nter_wochentag','wochentag_folgewoche'}
    if len(formen)!=1:raise ValueError('Datumsform')
    if 'werktag' in a and a['werktag']!='naechster':raise ValueError('Werktag')
    if 'tage' in a and (type(a['tage']) is not int or 'bezug' not in a):raise ValueError('Tage')
    if 'tag_monat' in a:
        _felder(a['tag_monat'],('WS','SS'))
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
        n=a['nter_wochentag'];_felder(n,('monat','wochentag','n'))
        for k,lo,hi in [('monat',1,12),('wochentag',0,6),('n',-1,4)]:
            if type(n[k]) is not int or not lo<=n[k]<=hi or (k=='n' and n[k]==0):raise ValueError('Wochentag')
    if 'wochentag_folgewoche' in a:
        n=a['wochentag_folgewoche'];_felder(n,('bezug','wochentag'))
        _ausdruck({'bezug':n['bezug']},ids)
        if type(n['wochentag']) is not int or not 0<=n['wochentag']<=6:raise ValueError('Wochentag')


def pruefe(roh):
    try:
        _felder(roh,('version','geprueft','regeln'))
        if type(roh['version']) is not int or roh['version']!=1 or not isinstance(roh['regeln'],list) or not roh['regeln']:
            raise ValueError('Version/Regeln')
        datum=roh['geprueft'] if type(roh['geprueft']) is date else date.fromisoformat(roh['geprueft'])
        ids=[r['id'] for r in roh['regeln']]
        if len(set(ids))!=len(ids) or any(not isinstance(x,str) or not re.fullmatch(r'[a-z0-9-]+',x) for x in ids):raise ValueError('IDs')
        graph={}
        for r in roh['regeln']:
            _felder(r,('id','thema','geltungsbereich','typ','titel','beginn'),('ende','uhrzeiten','vorbehalt','hinweis'))
            if r['thema'] not in ('lv-anmeldung','lv-abmeldung','pruefung-anmeldung','pruefung-abmeldung') or r['typ'] not in ('anmeldung','abmeldung') or r['geltungsbereich'] not in ('allgemein','fakultaet-kw','lehreinheiten'):raise ValueError('Regeltyp')
            _text(r['titel'])
            if 'hinweis' in r:_text(r['hinweis'])
            if r.get('vorbehalt','stichtag-unklar')!='stichtag-unklar':raise ValueError('Vorbehalt')
            for feld in ('beginn','ende'):
                if feld in r:_ausdruck(r[feld],ids)
            zeiten=r.get('uhrzeiten',{})
            if not isinstance(zeiten,dict):raise ValueError('Uhrzeiten')
            for sem,u in zeiten.items():
                if not isinstance(sem,str) or not re.fullmatch(r'WS|SS|WS[0-9]{4}-[0-9]{2}|SS[0-9]{4}',sem):raise ValueError('Uhrzeitsemester')
                _felder(u,('beginn','ende','beleg'));_text(u['beleg'])
                for f in ('beginn','ende'):
                    if not isinstance(u[f],str) or not re.fullmatch(r'[0-9]{2}:[0-9]{2}',u[f]):raise ValueError('Uhrzeit')
                    time.fromisoformat(u[f])
            for feld in ('beginn','ende'):
                if feld not in r:continue
                def bezuege(a):
                    if set(a)=={'WS','SS'}:return [b for x in a.values() for b in bezuege(x)]
                    b=a.get('bezug',a.get('wochentag_folgewoche',{}).get('bezug',''))
                    return [b.split('@')[0]] if b.split('.')[0] in ids else []
                graph[r['id']+'.'+feld]=bezuege(r[feld])
        besucht,aktiv=set(),set()
        def suche(k):
            if k in aktiv:raise ValueError('Zyklus')
            if k in besucht:return
            aktiv.add(k)
            for z in graph.get(k,()):
                if z not in graph:raise ValueError('Fehlender Regelteil')
                suche(z)
            aktiv.remove(k);besucht.add(k)
        for k in graph:suche(k)
        return Regeldatei(datum,tuple(roh['regeln']))
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError,RecursionError):
        raise RegelnUngueltig('regeln_ungueltig') from None


def lade(pfad):
    try:
        with open(pfad,encoding='utf-8') as f:roh=yaml.load(f,Loader=_Loader)
        return pruefe(roh)
    except (yaml.YAMLError,UnicodeError,ValueError,TypeError):
        raise RegelnUngueltig('regeln_ungueltig') from None
