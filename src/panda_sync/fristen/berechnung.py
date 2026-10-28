"""Reine Datumsberechnung; fehlende Pflichtbezüge verwerfen das ganze Semester."""
from dataclasses import dataclass
from datetime import date, time, timedelta
from panda_sync.fristen.feiertage import naechster_werktag


class BezugFehlt(ValueError):
    pass


@dataclass(frozen=True)
class RegelErgebnis:
    regel_id: str
    titel: str
    typ: str
    geltungsbereich: str
    beginn: date
    ende: date
    uhr_beginn: time | None = None
    uhr_ende: time | None = None
    pruefung: str | None = None
    vorbehalt: str | None = None


def berechne(datei, semester, *, bezuege, pruefungen=()):
    art=semester[:2];jahr=int(semester[2:6])
    regeln={r['id']:r for r in datei.regeln}
    cache={}
    def saison(folge):
        return (('SS',jahr+1) if art=='WS' else ('WS',jahr)) if folge else (art,jahr)
    def kalenderjahr(monat,folge):
        a,j=saison(folge)
        return j+int(a=='WS' and monat<=3)
    def punkt(ref,folge=False):
        if ref.endswith('@folgesemester'):
            ref=ref.removesuffix('@folgesemester');folge=True
        if ref in ('semester.beginn','semester.ende','vorlesungszeit.beginn'):
            if folge or ref not in bezuege:raise BezugFehlt('regel_bezug_fehlt')
            return bezuege[ref]
        id,feld=ref.split('.')
        key=(id,feld,folge)
        if key not in cache:cache[key]=ausdruck(regeln[id][feld],folge)
        return cache[key]
    def ausdruck(a,folge=False,pruefung=None):
        aart,j=saison(folge)
        if set(a)=={'WS','SS'}:return ausdruck(a[aart],folge,pruefung)
        if 'tag_monat' in a:
            s=a['tag_monat'][aart];tag,monat=int(s[:2]),int(s[3:5]);d=date(kalenderjahr(monat,folge),monat,tag)
        elif 'datum' in a:
            # Konkrete Semesterwerte haben keinen impliziten Ersatz.
            key=f'WS{j}-{(j+1)%100:02d}' if aart=='WS' else f'SS{j}'
            if key not in a['datum']:raise BezugFehlt('regel_bezug_fehlt')
            v=a['datum'][key];d=v if type(v) is date else date.fromisoformat(v)
        elif 'bezug' in a:
            d=pruefung if a['bezug']=='pruefungstermin' else punkt(a['bezug'],folge)
            if d is None:raise BezugFehlt('regel_bezug_fehlt')
            d+=timedelta(days=a.get('tage',0))
        elif 'nter_wochentag' in a:
            n=a['nter_wochentag'];erster=date(kalenderjahr(n['monat'],folge),n['monat'],1)
            if n['n']==-1:
                folgemonat=date(erster.year+1,1,1) if erster.month==12 else date(erster.year,erster.month+1,1)
                letzter=folgemonat-timedelta(days=1)
                d=letzter-timedelta(days=(letzter.weekday()-n['wochentag'])%7)
            else:d=erster+timedelta(days=(n['wochentag']-erster.weekday())%7+7*(n['n']-1))
        else:
            n=a['wochentag_folgewoche'];b=punkt(n['bezug'],folge)
            d=b+timedelta(days=7-b.weekday()+n['wochentag'])
        return naechster_werktag(d) if a.get('werktag')=='naechster' else d
    ergebnisse=[]
    for r in datei.regeln:
        dynamisch=r['beginn'].get('bezug')=='pruefungstermin'
        for pruefung,datum in (pruefungen if dynamisch else ((None,None),)):
            beginn=ausdruck(r['beginn'],pruefung=datum) if dynamisch else punkt(r['id']+'.beginn')
            ende=ausdruck(r['ende'],pruefung=datum) if 'ende' in r else beginn
            if ende<beginn:raise BezugFehlt('regel_bezug_fehlt')
            u=r.get('uhrzeiten',{});u=u.get(semester,u.get(art))
            ergebnisse.append(RegelErgebnis(r['id'],r['titel'],r['typ'],r['geltungsbereich'],beginn,ende,
                time.fromisoformat(u['beginn']) if u else None,time.fromisoformat(u['ende']) if u else None,
                pruefung,r.get('vorbehalt')))
    return tuple(ergebnisse)
