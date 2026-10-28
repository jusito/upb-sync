"""PAUL-Abruf, reine Vorbereitung und separat freigegebenes Schreiben über C."""
import json
import re
from dataclasses import dataclass,field,replace
from datetime import UTC,date,datetime
from panda_sync.ablage import state as state_modul
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.lauf import Bereich,Zustand
from panda_sync.netz.kontext import Herkunft
from panda_sync.quellen.paul_login import anmelden,PaulLoginFehler,DLL
from panda_sync.quellen.paul_seiten import pruefungen,semesterwahl,exportformular,exportlink,seite,PaulSeitenFehler
from panda_sync.quellen.paul_ics import lese as lese_ics,PaulIcsFehler
from panda_sync.quellen.uni_web import (QuellenPlan,_datei,_plan,_plane_regeln,_grenzen,_ersatzgrenze,_zeit,_iso,_schreibe,NETZFEHLER)
from panda_sync.termine import ids
from panda_sync.termine.abdeckung import GANZ,monatsintervalle
from panda_sync.termine.modell import Termin,Quelle,Teilquelle,Typ,Zuordnung,Vorbehalt,Unbekannt
from panda_sync.termine.semester import semester_von,name
from panda_sync.termine.zeit import BERLIN


@dataclass(frozen=True)
class PaulRoh:
    pruefungen: dict
    monate: dict
    fehler: dict = field(default_factory=dict)
    warnungen: tuple = ()


PaulPlan=QuellenPlan


def _anfrage(client,prg,session,menu,semester=None):
    args=f'-N{session},-N{menu},'+(f'-N{semester}' if semester else '')
    return client.senden('GET',DLL,query=dict(APPNAME='CampusNet',PRGNAME=prg,ARGUMENTS=args))


def _html(antwort):
    with antwort:
        if antwort.status!=200:return None
        return antwort.inhalt(max_bytes=2*1024*1024).decode('utf-8-sig')


def _monate(jetzt,ende):
    result=[];m=(jetzt.year,jetzt.month)
    while m<=(ende.year,ende.month):
        result.append(m);j,n=m;m=(j+1,1) if n==12 else (j,n+1)
    return tuple(result)


def lese_paul(umgebung,state,*,jetzt):
    session=anmelden(umgebung);client=umgebung.client
    grenzen=_grenzen(state);aktuell=semester_von(jetzt.astimezone(BERLIN).date(),grenzen)
    grenze=next((g for g in grenzen if g.name==aktuell),_ersatzgrenze(aktuell))
    listen={};monate={};fehler={};warnungen=[]
    try:
        text=_html(_anfrage(client,'EXAMREGISTRATION',session,'000534'))
        if text is None:raise PaulSeitenFehler(Fehler.PAUL_SEITE_UNBEKANNT)
        optionen=semesterwahl(text)
        for option in optionen:
            sem=name(option.art,option.jahr)
            if _ersatzgrenze(sem).beginn<grenze.beginn:continue
            try:
                listen[sem]=text if option.gewaehlt else _html(_anfrage(client,'EXAMREGISTRATION',session,'000534',option.id))
                if listen[sem] is not None:
                    gewaehlt=[o for o in semesterwahl(listen[sem]) if o.gewaehlt]
                    if len(gewaehlt)!=1 or name(gewaehlt[0].art,gewaehlt[0].jahr)!=sem:
                        listen[sem]=None;fehler['paul:pruefungen:'+sem]=Fehler.PAUL_PRUEFUNGEN_UNBEKANNT
            except (*NETZFEHLER,PaulSeitenFehler):listen[sem]=None
        if aktuell not in listen:listen[aktuell]=None
    except (*NETZFEHLER,PaulSeitenFehler):listen[aktuell]=None
    zielmonate=_monate(jetzt.astimezone(BERLIN),grenze.ende)
    try:
        text=_html(_anfrage(client,'SCHEDULER_EXPORT',session,'000441'))
        if text is None:raise PaulSeitenFehler(Fehler.PAUL_SEITE_UNBEKANNT)
        formular=exportformular(text);warnungen.extend(formular.warnungen)
    except (*NETZFEHLER,PaulSeitenFehler):formular=None
    for monat in zielmonate:
        key='paul:sitzungen:%04d-%02d'%monat
        if formular is None or monat not in formular.monate:
            monate[monat]=None;fehler[key]=Fehler.PAUL_MONAT_FEHLT if formular else Fehler.PAUL_SEITE_UNBEKANNT
            continue
        try:
            wert='Y%04dM%02d'%monat
            text=_html(client.senden('POST',DLL,form=dict(APPNAME='CampusNet',PRGNAME='SCHEDULER_EXPORT_START',ARGUMENTS='sessionno,menuid,date',sessionno=session,menuid='000441',month=wert,week='0',date=wert)))
            if text is None:raise PaulSeitenFehler(Fehler.PAUL_SEITE_UNBEKANNT)
            warnungen.extend(seite(text,'download_printed_files.htm')[1])
            link=exportlink(text);umgebung.register.merke(link);umgebung.kontext.merke_link(link,Herkunft(regel='C5'))
            with client.senden('GET',link) as antwort:
                if antwort.status!=200 or antwort.kopf.get('content-type','').split(';')[0].strip().lower()!='text/calendar':raise PaulSeitenFehler(Fehler.PAUL_SEITE_UNBEKANNT)
                monate[monat]=antwort.inhalt(max_bytes=2*1024*1024)
        except NETZFEHLER:monate[monat]=None
        except PaulSeitenFehler as exc:monate[monat]=None;fehler[key]=exc.fehler
    return PaulRoh(listen,monate,fehler,tuple(warnungen))


def _kurse(umgebung,sem,lv):
    treffer=set()
    for p in (umgebung.ablage.wurzel/'data'/sem).glob('*/kurs.json'):
        try:
            umgebung.ablage._teile(p,('data',))
            with open(p,encoding='utf-8') as f:d=json.load(f)
            if type(d.get('id')) is int and 0<d['id']<10**18 and isinstance(d.get('shortname'),str) and re.search(r'(?<![A-Za-z0-9])'+re.escape(lv)+r'(?![A-Za-z0-9])',d['shortname']):treffer.add(d['id'])
        except (OSError,ValueError,TypeError,AttributeError):continue
    return next(iter(treffer)) if len(treffer)==1 else None


def bereite_paul_vor(umgebung,roh,*,jetzt):
    state=state_modul.lade(umgebung.ablage);grenzen=_grenzen(state)
    dateien={};bereiche=[];warnungen=list(roh.warnungen);voll=set();abrufe={};kennzahlen={};bq={};neue_pruefungen={}
    if not any(g.beginn<=jetzt.astimezone(BERLIN).date()<=g.ende for g in grenzen):warnungen.append(Fehler.SEMESTERGRENZEN_ERSATZ)
    for sem,text in sorted(roh.pruefungen.items()):
        key,d=_datei(umgebung,sem);dateien[key]=d;bname='paul:pruefungen:'+sem
        try:
            if text is None:raise PaulSeitenFehler(roh.fehler.get(bname,Fehler.PAUL_PRUEFUNGEN_UNBEKANNT))
            liste=pruefungen(text);warnungen.extend(liste.warnungen);termine=[]
            for p in liste.pruefungen:
                kurs=_kurse(umgebung,sem,p.lv_nummer)
                zeit=_zeit(p.beginn,p.ende,p.rohtext) if p.beginn else Unbekannt(p.rohtext)
                try:id=ids.paul_pruefung_vorlaeufig(p.lv_nummer,p.bezeichnung)
                except ValueError:raise PaulSeitenFehler(Fehler.PAUL_PRUEFUNGEN_UNBEKANNT) from None
                termine.append(Termin(id,Quelle.PAUL,frozenset({Teilquelle.PAUL_PRUEFUNGEN}),Typ.PRUEFUNG,p.lv_titel+' – '+p.bezeichnung,zeit,True,Zuordnung.SICHER if kurs else Zuordnung.OFFEN,jetzt,
                    vorbehalt=frozenset({Vorbehalt.ID_VORLAEUFIG}),kurs=kurs,lv_nummer=p.lv_nummer))
            dateien[key]=replace(d,neu=tuple(termine),abdeckung={Teilquelle.PAUL_PRUEFUNGEN:GANZ});neue_pruefungen[sem]=tuple(termine)
            voll.add(Teilquelle.PAUL_PRUEFUNGEN);bereiche.append(Bereich(bname,Zustand.VOLLSTAENDIG));bq[bname]=Teilquelle.PAUL_PRUEFUNGEN
            abrufe['paul-pruefungen:'+sem]=(Teilquelle.PAUL_PRUEFUNGEN,{'abgerufen':_iso(jetzt)},(key,))
            kennzahlen['paul_pruefungen_'+sem.replace('-','_').lower()]=len(termine)
        except PaulSeitenFehler as exc:
            warnungen.append(exc.fehler);bereiche.append(Bereich(bname,Zustand.UNVOLLSTAENDIG,exc.fehler))
    for monat,daten in sorted(roh.monate.items()):
        sem=semester_von(date(*monat,1),grenzen);key='stundenplan-'+sem
        if key not in dateien:k,d=_datei(umgebung,sem,True);dateien[k]=d
        d=dateien[key];bname='paul:sitzungen:%04d-%02d'%monat
        try:
            if daten is None:raise PaulIcsFehler(roh.fehler.get(bname,Fehler.ICS_UNGUELTIG))
            sitzungen=lese_ics(daten);termine=[]
            for s in sitzungen:
                try:id=ids.paul_sitzung(s.uid)
                except ValueError:raise PaulIcsFehler(Fehler.ICS_UNGUELTIG) from None
                termine.append(Termin(id,Quelle.PAUL,frozenset({Teilquelle.PAUL_ICS}),Typ.VERANSTALTUNG,s.titel,_zeit(s.beginn,s.ende,s.beginn.isoformat()+'–'+s.ende.isoformat()),True,Zuordnung.OFFEN,jetzt,ort=s.ort))
            vorhanden={t.id:t for t in d.neu}
            if any(t.id in vorhanden and vorhanden[t.id]!=t for t in termine):raise PaulIcsFehler(Fehler.ICS_UNGUELTIG)
            vorhanden.update({t.id:t for t in termine});intervalle=(*d.abdeckung.get(Teilquelle.PAUL_ICS,()),*monatsintervalle([monat]))
            dateien[key]=replace(d,neu=tuple(vorhanden.values()),abdeckung={Teilquelle.PAUL_ICS:intervalle})
            voll.add(Teilquelle.PAUL_ICS);bereiche.append(Bereich(bname,Zustand.VOLLSTAENDIG));bq[bname]=Teilquelle.PAUL_ICS
            i=monatsintervalle([monat])[0]
            abrufe['paul-ics:%04d-%02d'%monat]=(Teilquelle.PAUL_ICS,dict(abgerufen=_iso(jetzt),von=_iso(i.von),bis=_iso(i.bis)),(key,))
            kennzahlen['paul_sitzungen_%04d_%02d'%monat]=len(termine)
        except PaulIcsFehler as exc:
            warnungen.append(exc.fehler);bereiche.append(Bereich(bname,Zustand.UNVOLLSTAENDIG,exc.fehler))
    vorlesungen=state.abrufe.get('uni-web',{}).get('vorlesungszeiten',{})
    gedeckt,rb,rw,_=_plane_regeln(umgebung,dateien,grenzen,vorlesungen,jetzt,neue_pruefungen)
    bereiche.extend(rb);warnungen.extend(rw)
    if gedeckt:
        voll.add(Teilquelle.REGELN);abrufe['regeln']=(Teilquelle.REGELN,{'abgerufen':_iso(jetzt)},tuple(gedeckt))
    for b in rb:bq[b.name]=Teilquelle.REGELN
    return _plan('paul',dateien,voll,bereiche,abrufe,kennzahlen,warnungen,bq)


def schreibe_paul(umgebung,plan,state,*,vollstaendig,loeschen=frozenset()):
    return _schreibe(umgebung,plan,state,vollstaendig=vollstaendig,loeschen=loeschen)


class PaulQuelle:
    name='paul'
    braucht_zugang=True

    def synchronisiere(self,umgebung):
        if umgebung.kontext.abgebrochen:
            umgebung.log.ereignis(stufe='fehler',quelle=self.name,fehler=Fehler.LAUF_ABGEBROCHEN,ort='panda_sync.quellen.paul:synchronisiere')
            return [Bereich('paul',Zustand.UNVOLLSTAENDIG,Fehler.LAUF_ABGEBROCHEN)]
        jetzt=datetime.now(UTC);state=state_modul.lade(umgebung.ablage)
        try:roh=lese_paul(umgebung,state,jetzt=jetzt)
        except PaulLoginFehler as exc:
            umgebung.log.ereignis(stufe='fehler',quelle='paul',fehler=exc.fehler,ort='panda_sync.quellen.paul:synchronisiere')
            return [Bereich('paul:login',Zustand.UNVOLLSTAENDIG,exc.fehler)]
        plan=bereite_paul_vor(umgebung,roh,jetzt=jetzt)
        bereiche=schreibe_paul(umgebung,plan,state,vollstaendig=plan.vollstaendig)
        if not umgebung.ablage.dry_run:state_modul.speichere(umgebung.ablage,state)
        return bereiche
