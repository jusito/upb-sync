"""Uni-Web lesen, dann gemeinsam mit PAUL unabhängig planbare Termine schreiben."""
from dataclasses import dataclass,replace
from datetime import UTC,date,datetime
from pathlib import Path
from panda_sync.ablage import state as state_modul
from panda_sync.ablage.ablage import SecretInAusgabe
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.fristen.regeldatei import lade,RegelnUngueltig
from panda_sync.fristen.berechnung import berechne,BezugFehlt
from panda_sync.lauf import Bereich,Zustand
from panda_sync.netz import regeln
from panda_sync.netz.antwort import AntwortZuGross,AntwortZurueckgehalten,NetzFehler
from panda_sync.netz.client import PolicyAbgelehnt
from panda_sync.quellen.uni_web_seiten import lese_termine,fristen_hash,UniWebFehler
from panda_sync.termine import ids
from panda_sync.termine.abdeckung import GANZ
from panda_sync.termine.modell import Termin,Datum,Zeitpunkt,Unbekannt,Quelle,Teilquelle,Typ,Zuordnung,Vorbehalt
from panda_sync.termine.semester import Semestergrenze,semester_von,name
from panda_sync.termine.zeit import aus_ortszeit,BERLIN
from panda_sync.termine.speicher import lese,schreibe
from panda_sync.termine.zusammenfuehrung import fuehre_zusammen

W1='https://'+regeln.HOST_UNIWEB+'/zv/3-3/studienorganisation/termine/'
W2='https://'+regeln.HOST_UNIWEB+'/studium/paul-info/fristen-und-termine'
NETZFEHLER=(NetzFehler,AntwortZuGross,AntwortZurueckgehalten,PolicyAbgelehnt,UnicodeError)


@dataclass(frozen=True)
class UniWebRoh:
    termine: str | None
    fristen: str | None


@dataclass(frozen=True)
class DateiPlan:
    pfad: Path
    bestand: object
    neu: tuple
    abdeckung: dict


@dataclass(frozen=True)
class QuellenPlan:
    name: str
    dateien: dict
    vollstaendig: frozenset
    bereiche: tuple
    abrufe: dict
    kennzahlen: dict
    warnungen: tuple
    bereich_quellen: dict


UniWebPlan=QuellenPlan


def _iso(dt):return dt.astimezone(UTC).isoformat().replace('+00:00','Z')


def _grenzen(state):
    try:return tuple(Semestergrenze.von_json(x) for x in state.abrufe.get('uni-web',{}).get('semestergrenzen',()))
    except (ValueError,TypeError):return ()


def _ersatzgrenze(sem):
    jahr=int(sem[2:6])
    if sem.startswith('WS'):return Semestergrenze(sem,date(jahr,10,1),date(jahr+1,3,31))
    return Semestergrenze(sem,date(jahr,4,1),date(jahr,9,30))


def _datei(u,sem,stundenplan=False):
    schluessel=('stundenplan-' if stundenplan else 'allgemein-')+sem
    pfad=u.ablage.wurzel/'data'/sem/'allgemein'/('stundenplan.json' if stundenplan else 'termine.json')
    return schluessel,DateiPlan(pfad,lese(u.ablage,schluessel,pfad),(),{})


def _zeit(beginn,ende,rohtext=None):
    if type(beginn) is date:return Datum(beginn,ende,rohtext)
    start=aus_ortszeit(beginn,rohtext or beginn.isoformat());end=aus_ortszeit(ende,rohtext or ende.isoformat())
    if isinstance(start,Unbekannt) or isinstance(end,Unbekannt):return Unbekannt(rohtext or beginn.isoformat()+'–'+ende.isoformat())
    return Zeitpunkt(start.start,end.start,start.mehrdeutig or end.mehrdeutig,rohtext)


def _regel_semester(grenzen,heute):
    aktuell=semester_von(heute,grenzen);g=next((g for g in grenzen if g.name==aktuell),_ersatzgrenze(aktuell))
    spaeter=sorted((x for x in grenzen if x.beginn>g.ende),key=lambda x:x.beginn)
    return (g,*(spaeter[:1]))


def _regeltermine(u,dateien,grenzen,vorlesungen,jetzt,neue_pruefungen):
    bereiche=[];warnungen=[];abdeckung=set()
    try:datei=lade(u.ablage.wurzel/'config/fristen-regeln.yaml')
    except FileNotFoundError:
        return {},(),(Bereich('regeln',Zustand.UNVOLLSTAENDIG,Fehler.REGELN_FEHLEN),),(Fehler.REGELN_FEHLEN,),None
    except (OSError,RegelnUngueltig):
        return {},(),(Bereich('regeln',Zustand.UNVOLLSTAENDIG,Fehler.REGELN_UNGUELTIG),),(Fehler.REGELN_UNGUELTIG,),None
    result={}
    for grenze in _regel_semester(grenzen,jetzt.astimezone(BERLIN).date()):
        sem=grenze.name;key='allgemein-'+sem
        if key not in dateien:
            k,d=_datei(u,sem);dateien[k]=d
        d=dateien[key]
        if d.bestand.zustand=='gesperrt':continue
        exams=neue_pruefungen.get(sem,tuple(t for t in d.bestand.termine if t.herkunft=={Teilquelle.PAUL_PRUEFUNGEN}))
        pruefungsdaten=tuple((t.id.removeprefix('paul:pruefung:'),t.zeit.start.date() if isinstance(t.zeit,Zeitpunkt) else t.zeit.start) for t in exams if not isinstance(t.zeit,Unbekannt))
        bezuege={'semester.beginn':grenze.beginn,'semester.ende':grenze.ende}
        if sem in vorlesungen:bezuege['vorlesungszeit.beginn']=date.fromisoformat(vorlesungen[sem]['beginn'])
        try:
            raw=berechne(datei,sem,bezuege=bezuege,pruefungen=pruefungsdaten)
            termine=[]
            for r in raw:
                zeit=_zeit(datetime.combine(r.beginn,r.uhr_beginn),datetime.combine(r.ende,r.uhr_ende)) if r.uhr_beginn else Datum(r.beginn,r.ende)
                termine.append(Termin(ids.regel(sem,r.regel_id,r.pruefung),Quelle.REGELN,frozenset({Teilquelle.REGELN}),Typ(r.typ),r.titel,zeit,False,Zuordnung.OFFEN,jetzt,
                    vorbehalt=frozenset({Vorbehalt(r.vorbehalt)}) if r.vorbehalt else frozenset(),geltungsbereich=r.geltungsbereich))
            result[key]=tuple(termine);abdeckung.add(key)
            bereiche.append(Bereich('regeln:'+sem,Zustand.VOLLSTAENDIG))
        except (BezugFehlt,ValueError):
            warnungen.append(Fehler.REGEL_BEZUG_FEHLT);bereiche.append(Bereich('regeln:'+sem,Zustand.UNVOLLSTAENDIG,Fehler.REGEL_BEZUG_FEHLT))
    return result,abdeckung,tuple(bereiche),tuple(warnungen),datei


def _plane_regeln(u,dateien,grenzen,vorlesungen,jetzt,pruefungen):
    neu,gedeckt,bereiche,warnungen,datei=_regeltermine(u,dateien,grenzen,vorlesungen,jetzt,pruefungen)
    for key,termine in neu.items():
        d=dateien[key];dateien[key]=replace(d,neu=(*d.neu,*termine),abdeckung={**d.abdeckung,Teilquelle.REGELN:GANZ})
    return gedeckt,bereiche,warnungen,datei


def bereite_uni_web_vor(umgebung,roh,*,jetzt):
    state=state_modul.lade(umgebung.ablage);dateien={};bereiche=[];warnungen=[];voll=set();abrufe={};kennzahlen={};bq={}
    grenzen=_grenzen(state);vorlesungen=state.abrufe.get('uni-web',{}).get('vorlesungszeiten',{})
    try:
        if roh.termine is None:raise UniWebFehler(Fehler.UNIWEB_TABELLE_UNBEKANNT)
        zeilen=lese_termine(roh.termine);grenzen=tuple(Semestergrenze(name(z.art,z.jahr),z.beginn,z.ende) for z in zeilen if z.label=='semester')
        vorlesungen={name(z.art,z.jahr):{'beginn':z.beginn.isoformat(),'ende':z.ende.isoformat()} for z in zeilen if z.label=='vorlesungszeit'}
        for z in zeilen:
            sem=name(z.art,z.jahr);key='allgemein-'+sem
            if key not in dateien:k,d=_datei(umgebung,sem);dateien[k]=d
            d=dateien[key]
            typ={'semester':Typ.SEMESTER,'vorlesungszeit':Typ.VORLESUNGSZEIT,'vorlesungsfrei-weihnachten':Typ.VORLESUNGSFREI}.get(z.label,Typ.SONSTIGES)
            if typ==Typ.SONSTIGES:warnungen.append(Fehler.TERMIN_LABEL_UNBEKANNT)
            t=Termin(ids.uni_web(sem,z.label),Quelle.UNI_WEB,frozenset({Teilquelle.UNI_WEB}),typ,z.titel,Datum(z.beginn,z.ende),True,Zuordnung.OFFEN,jetzt)
            dateien[key]=replace(d,neu=(*d.neu,t),abdeckung={Teilquelle.UNI_WEB:GANZ})
        voll.add(Teilquelle.UNI_WEB);bereiche.append(Bereich('uni-web:tabelle',Zustand.VOLLSTAENDIG));bq['uni-web:tabelle']=Teilquelle.UNI_WEB
        abrufe['uni-web']=(Teilquelle.UNI_WEB,dict(abgerufen=_iso(jetzt),semestergrenzen=[g.zu_json() for g in grenzen],vorlesungszeiten=vorlesungen),tuple(dateien))
        kennzahlen['uniweb_zeilen']=len(zeilen)
    except UniWebFehler as exc:
        warnungen.append(exc.fehler);bereiche.append(Bereich('uni-web:tabelle',Zustand.UNVOLLSTAENDIG,exc.fehler))
    gedeckt,rb,rw,datei=_plane_regeln(umgebung,dateien,grenzen,vorlesungen,jetzt,{})
    bereiche.extend(rb);warnungen.extend(rw)
    if gedeckt:
        voll.add(Teilquelle.REGELN);abrufe['regeln']=(Teilquelle.REGELN,{'abgerufen':_iso(jetzt)},tuple(gedeckt))
    for b in rb:bq[b.name]=Teilquelle.REGELN
    try:
        if roh.fristen is None:raise UniWebFehler(Fehler.FRISTEN_SEITE_UNBEKANNT)
        sha=fristen_hash(roh.fristen);alt=state.abrufe.get('uni-web-fristen',{})
        geaendert=alt.get('geaendert',jetzt.astimezone(BERLIN).date().isoformat()) if alt.get('sha256')==sha else jetzt.astimezone(BERLIN).date().isoformat()
        if datei and date.fromisoformat(geaendert)>datei.geprueft:warnungen.append(Fehler.REGELN_PRUEFEN)
        abrufe['uni-web-fristen']=(Teilquelle.UNI_WEB,dict(sha256=sha,geaendert=geaendert),())
        voll.add(Teilquelle.UNI_WEB);bereiche.append(Bereich('uni-web:fristen',Zustand.VOLLSTAENDIG));bq['uni-web:fristen']=Teilquelle.UNI_WEB
    except UniWebFehler as exc:
        warnungen.append(exc.fehler);bereiche.append(Bereich('uni-web:fristen',Zustand.UNVOLLSTAENDIG,exc.fehler))
    return _plan('uni-web',dateien,voll,bereiche,abrufe,kennzahlen,warnungen,bq)


def _plan(name,dateien,voll,bereiche,abrufe,kennzahlen,warnungen,bq):
    for key,d in dateien.items():
        if d.bestand.zustand=='gesperrt':bereiche.append(Bereich(name+':termine-bestand:'+key,Zustand.UNVOLLSTAENDIG,Fehler.TERMINE_BESTAND_UNGUELTIG))
    return QuellenPlan(name,dateien,frozenset(voll),tuple(bereiche),abrufe,kennzahlen,tuple(sorted(set(warnungen))),bq)


def _schreibe(umgebung,plan,state,*,vollstaendig,loeschen):
    if not vollstaendig<=plan.vollstaendig or not loeschen<=vollstaendig:raise ValueError('Lösch-/Vollständigkeitsfreigabe')
    bereiche=[replace(b,zustand=Zustand.UNVOLLSTAENDIG) if b.zustand==Zustand.VOLLSTAENDIG and plan.bereich_quellen.get(b.name) not in vollstaendig and b.name in plan.bereich_quellen else b for b in plan.bereiche]
    for fehler in plan.warnungen:umgebung.log.ereignis(stufe='warnung',quelle=plan.name,fehler=fehler,ort='panda_sync.quellen.uni_web:_schreibe')
    try:
        for key,d in plan.dateien.items():
            if d.bestand.zustand=='gesperrt':continue
            zusammen=fuehre_zusammen(d.bestand.termine,d.neu,{h:a for h,a in d.abdeckung.items() if h in loeschen})
            schreibe(umgebung.ablage,umgebung.register,key,d.pfad,zusammen.termine)
    except (OSError,SecretInAusgabe):
        umgebung.log.ereignis(stufe='fehler',quelle=plan.name,fehler=Fehler.INTERNER_FEHLER,ort='panda_sync.quellen.uni_web:_schreibe')
        return [*bereiche,Bereich(plan.name+':schreiben',Zustand.UNVOLLSTAENDIG,Fehler.INTERNER_FEHLER)]
    if not umgebung.ablage.dry_run:
        for key,(teilquelle,daten,dateien) in plan.abrufe.items():
            if teilquelle in vollstaendig and all(plan.dateien[k].bestand.zustand!='gesperrt' for k in dateien):state.abrufe[key]=dict(daten)
    for key,wert in plan.kennzahlen.items():umgebung.log.ereignis(stufe='info',quelle=plan.name,kennzahl=key,wert=wert)
    return bereiche


def schreibe_uni_web(umgebung,plan,state,*,vollstaendig,loeschen=frozenset()):
    return _schreibe(umgebung,plan,state,vollstaendig=vollstaendig,loeschen=loeschen)


class UniWebQuelle:
    name='uni-web'
    braucht_zugang=False

    def synchronisiere(self,umgebung):
        if umgebung.kontext.abgebrochen:
            umgebung.log.ereignis(stufe='fehler',quelle=self.name,fehler=Fehler.LAUF_ABGEBROCHEN,ort='panda_sync.quellen.uni_web:synchronisiere')
            return [Bereich(self.name,Zustand.UNVOLLSTAENDIG,Fehler.LAUF_ABGEBROCHEN)]
        daten=[]
        for url in (W1,W2):
            try:
                with umgebung.client.senden('GET',url) as antwort:
                    daten.append(antwort.inhalt(max_bytes=2*1024*1024).decode('utf-8-sig') if antwort.status==200 else None)
            except NETZFEHLER:daten.append(None)
        jetzt=datetime.now(UTC);state=state_modul.lade(umgebung.ablage)
        plan=bereite_uni_web_vor(umgebung,UniWebRoh(*daten),jetzt=jetzt)
        bereiche=schreibe_uni_web(umgebung,plan,state,vollstaendig=plan.vollstaendig)
        if not umgebung.ablage.dry_run:state_modul.speichere(umgebung.ablage,state)
        return bereiche
