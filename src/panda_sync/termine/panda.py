"""Offline-Abbildung der von B gelesenen PANDA-Daten; keine Requests."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from panda_sync.ablage.ablage import SecretInAusgabe
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.lauf import Bereich, Zustand
from panda_sync.termine import ids
from panda_sync.termine.abdeckung import GANZ, Aktivitaeten, ics_fenster, monatsintervalle
from panda_sync.termine.ics import IcsUngueltig, lese as lese_ics
from panda_sync.termine.modell import (Datum, Quelle, Teilquelle, Termin, Typ, Unbekannt,
                                      Zeitpunkt, Zuordnung)
from panda_sync.termine.zeit import aus_ortszeit, aus_unix, aus_utc
from panda_sync.termine.semester import Semestergrenze, semester_von
from panda_sync.termine.speicher import Bestand, lese, schreibe
from panda_sync.termine.zusammenfuehrung import fuehre_zusammen


class Seite(StrEnum):
    KURS = 'kurs'
    AUFGABE = 'aufgabe'


@dataclass(frozen=True)
class AktivitaetsDatum:
    cmid: int
    modul: str
    seite: Seite
    aktivitaet_name: str
    label: str
    wert: str


@dataclass(frozen=True)
class KursTermineRoh:
    kurs: int
    vollstaendig: bool
    cmids: frozenset[int]
    aufgabenseiten: frozenset[int]
    profilzeitzone: str
    daten: tuple[AktivitaetsDatum, ...]
    abgerufen: datetime


@dataclass(frozen=True)
class PandaTermineRoh:
    ics: bytes | None
    ics_abgerufen: datetime
    monate: Mapping[tuple[int,int], Mapping] | None
    monate_abgerufen: datetime
    kurse: tuple[KursTermineRoh, ...]


@dataclass(frozen=True)
class PandaZiele:
    kurse: Mapping[int, Path]
    kurzname: Mapping[str,int]
    grenzen: tuple[Semestergrenze, ...] = ()


@dataclass(frozen=True)
class Abbildung:
    termine: tuple[Termin, ...]
    warnungen: tuple[Fehler, ...] = ()
    vollstaendig: bool = True


def _termin(id, herkunft, titel, zeit, abruf, **kwargs):
    return Termin(id,Quelle.PANDA,frozenset({herkunft}),kwargs.pop('typ',Typ.SONSTIGES),
                  titel,zeit,True,kwargs.pop('zuordnung',Zuordnung.OFFEN),abruf,**kwargs)


def _ics_zeit(eigenschaft):
    if eigenschaft.parameter == {'VALUE':'DATE'}:
        if not re.fullmatch(r'[0-9]{8}',eigenschaft.wert):
            raise IcsUngueltig('ICS-Datum')
        return datetime.strptime(eigenschaft.wert,'%Y%m%d').date()
    if eigenschaft.parameter or not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z',eigenschaft.wert):
        raise IcsUngueltig('ICS-UTC')
    return datetime.strptime(eigenschaft.wert,'%Y%m%dT%H%M%SZ').replace(tzinfo=UTC)


def bilde_ics(daten, abgerufen, kurznamen):
    result, gesehen = [], set()
    try:
        kalender = lese_ics(daten)
        for event in kalender.komponenten:
            if event.name != 'VEVENT' or event.komponenten:
                raise IcsUngueltig('PANDA-Komponente')
            uid = event.eins('UID').wert
            if not (match := re.fullmatch(r'([0-9]{1,18})@panda\.uni-paderborn\.de',uid)) or uid in gesehen:
                raise IcsUngueltig('PANDA-UID')
            gesehen.add(uid)
            start = _ics_zeit(event.eins('DTSTART'))
            ende_eigenschaft = event.eins('DTEND',pflicht=False)
            ende = _ics_zeit(ende_eigenschaft) if ende_eigenschaft else None
            if type(start) is date:
                if ende is not None and (type(ende) is not date or ende <= start):
                    raise IcsUngueltig('ICS-Datumsende')
                zeit = Datum(start,ende-timedelta(days=1) if ende else start)
            else:
                if ende is not None and (type(ende) is not datetime or ende < start):
                    raise IcsUngueltig('ICS-Zeitende')
                zeit = Zeitpunkt(aus_utc(start).start,aus_utc(ende).start if ende and ende != start else None)
            kategorie = event.eins('CATEGORIES',pflicht=False)
            kurs = kurznamen.get(kategorie.text) if kategorie else None
            result.append(_termin(ids.panda_event(int(match[1])),Teilquelle.PANDA_ICS,
                event.eins('SUMMARY').text,zeit,abgerufen,kurs=kurs,
                url=f'https://panda.uni-paderborn.de/course/view.php?id={kurs}' if kurs else None))
        return tuple(result)
    except (ValueError, TypeError, OverflowError) as exc:
        raise IcsUngueltig('PANDA-ICS') from exc


_EVENT_TYP = {'open':Typ.OEFFNET,'close':Typ.SCHLIESST,
              'opensubmission':Typ.OEFFNET,'closesubmission':Typ.ABGABE,
              'openassessment':Typ.BEURTEILUNG_OEFFNET,'closeassessment':Typ.BEURTEILUNG_SCHLIESST}


def _event_typ(modul, eventtype):
    if modul == 'assign' and eventtype == 'due':
        return Typ.ABGABE
    if eventtype in ('open','close') or modul == 'workshop':
        return _EVENT_TYP.get(eventtype,Typ.SONSTIGES)
    return Typ.SONSTIGES


def _cmid(url, modul):
    if not isinstance(url,str) or not modul:
        return None
    try:
        u = urlsplit(url)
        values = parse_qs(u.query).get('id',[])
        if u.hostname != 'panda.uni-paderborn.de' or u.path != f'/mod/{modul}/view.php' or len(values) != 1 \
                or not re.fullmatch(r'[0-9]{1,18}',values[0]):
            return None
        cmid = int(values[0])
        return cmid if cmid > 0 else None
    except ValueError:
        return None


def bilde_monat(roh, abgerufen):
    result = {}
    try:
        if not isinstance(roh, Mapping) or not isinstance(roh['weeks'],list):
            raise ValueError('Monatsstruktur')
        for woche in roh['weeks']:
            if not isinstance(woche['days'],list):
                raise ValueError('Tagesstruktur')
            for tag in woche['days']:
                if not isinstance(tag['events'],list):
                    raise ValueError('Eventstruktur')
                for e in tag['events']:
                    id = ids.panda_event(e['id'])
                    if type(e['timestart']) is not int or type(e['timeduration']) is not int or e['timeduration'] < 0 \
                            or not isinstance(e['name'],str) or not isinstance(e['eventtype'],str):
                        raise ValueError('Eventfelder')
                    modul = e.get('modulename','')
                    if not isinstance(modul,str):
                        raise ValueError('Modul')
                    kurs = e.get('course')
                    if kurs is not None:
                        if not isinstance(kurs,Mapping) or type(kurs['id']) is not int or kurs['id'] < 0:
                            raise ValueError('Kurs')
                        kurs = kurs['id'] if kurs['id'] > 1 else None
                    aktivitaet = _cmid(e.get('url'),modul)
                    start = aus_unix(e['timestart']).start
                    ende = aus_unix(e['timestart']+e['timeduration']).start if e['timeduration'] else None
                    url = f'https://panda.uni-paderborn.de/mod/{modul}/view.php?id={aktivitaet}' if aktivitaet \
                        else f'https://panda.uni-paderborn.de/course/view.php?id={kurs}' if kurs else None
                    t = _termin(id,Teilquelle.PANDA_MONATSANSICHT,e['name'],Zeitpunkt(start,ende),abgerufen,
                        typ=_event_typ(modul,e['eventtype']),kurs=kurs,aktivitaet=aktivitaet,url=url,
                        zuordnung=Zuordnung.SICHER if not modul or (kurs and aktivitaet) else Zuordnung.OFFEN)
                    if id in result and result[id] != t:
                        raise ValueError('Widersprüchliche Event-ID')
                    result[id] = t
        return tuple(result.values())
    except (KeyError,TypeError,AttributeError,OverflowError,OSError) as exc:
        raise ValueError('Monatsansicht unbekannt') from exc


_LABELS = {
    'öffnet':Typ.OEFFNET,'geöffnet':Typ.OEFFNET,'opens':Typ.OEFFNET,'opened':Typ.OEFFNET,
    'fällig':Typ.ABGABE,'due':Typ.ABGABE,'schließt':Typ.SCHLIESST,'geschlossen':Typ.SCHLIESST,
    'closes':Typ.SCHLIESST,'closed':Typ.SCHLIESST,
}
_MODUL_LABELS = {
    'assign': {'letzte abgabemöglichkeit':Typ.CUTOFF,'cut-off date':Typ.CUTOFF},
    'workshop': {'abgaben öffnen':Typ.OEFFNET,'submissions open':Typ.OEFFNET,
        'abgaben schließen':Typ.ABGABE,'submissions close':Typ.ABGABE,
        'beurteilungen öffnen':Typ.BEURTEILUNG_OEFFNET,'assessments open':Typ.BEURTEILUNG_OEFFNET,
        'beurteilungen schließen':Typ.BEURTEILUNG_SCHLIESST,'assessments close':Typ.BEURTEILUNG_SCHLIESST},
    'grouptool': {'anmeldebeginn':Typ.OEFFNET,'registration starts':Typ.OEFFNET,
        'anmeldeende':Typ.SCHLIESST,'registration ends':Typ.SCHLIESST},
    'zoom': {'startet':Typ.START,'starts':Typ.START},
}
_MONATE = dict(zip(('januar','februar','märz','april','mai','juni','juli','august','september',
                   'oktober','november','dezember'),range(1,13)))
_MONATE.update(zip(('january','february','march','april','may','june','july','august','september',
                   'october','november','december'),range(1,13)))


def _html_zeit(text):
    match = re.fullmatch(r'(?:[^,]+,\s*)?([0-9]{1,2})\.?\s+([^\W\d_]+)\s+([0-9]{4})(?:,?\s+([0-9]{1,2}):([0-9]{2}))?',text.strip())
    if not match:
        return Unbekannt(text)
    tag,monat,jahr,stunde,minute = match.groups()
    try:
        datum = date(int(jahr),_MONATE[monat.casefold()],int(tag))
        return aus_ortszeit(datetime(datum.year,datum.month,datum.day,int(stunde),int(minute)),text) \
            if stunde is not None else Datum(datum,datum,text)
    except (ValueError,KeyError):
        return Unbekannt(text)


def bilde_aktivitaetsdaten(roh):
    termine, warnungen = [], set()
    vollstaendig = roh.vollstaendig
    for datum in roh.daten:
        label = datum.label.strip().rstrip(':').casefold()
        typ = _MODUL_LABELS.get(datum.modul,{}).get(label,_LABELS.get(label))
        if typ is None:
            warnungen.add(Fehler.TERMIN_LABEL_UNBEKANNT)
            vollstaendig = False
            continue
        if roh.profilzeitzone not in ('Europa/Berlin','Europe/Berlin'):
            zeit = Unbekannt(datum.wert)
            warnungen.add(Fehler.ZEITZONE_UNBEKANNT)
            vollstaendig = False
        else:
            zeit = _html_zeit(datum.wert)
            if isinstance(zeit,Unbekannt):
                warnungen.add(Fehler.DATUM_UNLESBAR)
        teilquelle = Teilquelle.PANDA_AUFGABENSEITE if datum.seite == Seite.AUFGABE else Teilquelle.PANDA_HTML
        termine.append(_termin(ids.panda_cm(datum.cmid,typ),teilquelle,datum.aktivitaet_name,zeit,roh.abgerufen,
            typ=typ,kurs=roh.kurs,aktivitaet=datum.cmid,zuordnung=Zuordnung.SICHER,
            url=f'https://panda.uni-paderborn.de/mod/{datum.modul}/view.php?id={datum.cmid}'))
    return Abbildung(tuple(termine),tuple(sorted(warnungen)),vollstaendig)


def _zeitgleich(a,b):
    if type(a) is not type(b):
        return False
    if isinstance(a,Zeitpunkt):
        return (a.start.astimezone(UTC),a.ende.astimezone(UTC) if a.ende else None) == \
               (b.start.astimezone(UTC),b.ende.astimezone(UTC) if b.ende else None)
    if isinstance(a,Datum):
        return (a.start,a.ende) == (b.start,b.ende)
    return a == b


def verbinde(ics, monate, html, bestand):
    """Verbindet Quelldaten; bestand enthält ausschließlich weiter zu behaltende Events."""
    geliefert = {t.id:t for t in ics}
    warnungen = set()
    for t in monate:
        if t.id in geliefert:
            i = geliefert[t.id]
            t = replace(t,titel=i.titel,zeit=i.zeit,herkunft=i.herkunft|t.herkunft)
        geliefert[t.id] = t
    # Nicht gelieferte Events dürfen weiterhin HTML-Daten aufnehmen, z.B. außerhalb des Fensters.
    kandidaten = {t.id:t for t in bestand if t.id.startswith('panda:event:')}
    kandidaten.update(geliefert)
    html_gruppen = {}
    for t in html:
        if t.id in html_gruppen:
            alt = html_gruppen[t.id]
            if not _zeitgleich(alt.zeit,t.zeit):
                warnungen.add(Fehler.TERMIN_ZEIT_ABWEICHUNG)
            gewinner = t if Teilquelle.PANDA_AUFGABENSEITE in t.herkunft else alt
            t = replace(gewinner,herkunft=alt.herkunft|t.herkunft)
        html_gruppen[t.id] = t
    for t in html_gruppen.values():
        passend = [e for e in kandidaten.values() if e.aktivitaet == t.aktivitaet and e.typ == t.typ]
        if passend:
            if len(passend)>1:
                warnungen.add(Fehler.TERMIN_MEHRDEUTIG)
            gleich = [e for e in passend if _zeitgleich(e.zeit,t.zeit)]
            event = min(gleich or passend,key=lambda e:int(e.id.rsplit(':',1)[1]))
            if not _zeitgleich(event.zeit,t.zeit):
                warnungen.add(Fehler.TERMIN_ZEIT_ABWEICHUNG)
            event = replace(event,herkunft=event.herkunft|t.herkunft,abgerufen=max(t.abgerufen,event.abgerufen))
            geliefert[event.id] = event
            kandidaten[event.id] = event
        else:
            geliefert[t.id] = t
    return Abbildung(tuple(geliefert.values()),tuple(sorted(warnungen)))


@dataclass(frozen=True)
class DateiPlan:
    pfad: Path
    bestand: Bestand
    neu: tuple[Termin, ...]
    abdeckung: Mapping
    html: tuple[Termin, ...] = ()


@dataclass(frozen=True)
class PandaPlan:
    dateien: Mapping[str, DateiPlan]
    vollstaendig: frozenset[Teilquelle]
    bereiche: tuple[Bereich, ...]
    abrufe: Mapping[str, tuple[Teilquelle, dict]]
    kennzahlen: Mapping[Teilquelle, int]


def _iso(dt):
    return dt.astimezone(UTC).isoformat().replace('+00:00','Z')


def _abruf(zeit, intervalle):
    return {'abgerufen':_iso(zeit),'von':_iso(min(i.von for i in intervalle)),
            'bis':_iso(max(i.bis for i in intervalle))}


def bereite_panda_vor(umgebung, roh, ziele, *, jetzt):
    """Liest und plant; verändert weder Nutzdaten noch State."""
    ablage = umgebung.ablage
    dateien = {f'kurs-{kurs}':ordner/'termine.json' for kurs,ordner in ziele.kurse.items()}
    # Vorhandene allgemeine Dateien gehören zum Lauf; ausgeschlossene Kurse gehören nicht dazu.
    for pfad in (ablage.wurzel/'data').glob('*/allgemein/termine.json'):
        schluessel = f'allgemein-{pfad.parent.parent.name}'
        if re.fullmatch(r'allgemein-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})',schluessel):
            dateien[schluessel] = pfad
    for pfad in (ablage.wurzel/'state'/'termine').glob('allgemein-*.json'):
        if re.fullmatch(r'allgemein-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})',pfad.stem):
            sem = pfad.stem.removeprefix('allgemein-')
            dateien.setdefault(pfad.stem,ablage.wurzel/'data'/sem/'allgemein'/'termine.json')
    bestaende = {s:lese(ablage,s,p) for s,p in dateien.items()}
    bereiche, voll, abrufe, kennzahlen = [], set(), {}, {}
    ics, monate, html, kurs_abdeckung = (), [], [], {}
    warnungen = set()
    try:
        if roh.ics is None:
            raise IcsUngueltig('ICS fehlt')
        ics = bilde_ics(roh.ics,roh.ics_abgerufen,ziele.kurzname)
        voll.add(Teilquelle.PANDA_ICS)
        abrufe['panda-ics'] = (Teilquelle.PANDA_ICS,_abruf(roh.ics_abgerufen,ics_fenster(roh.ics_abgerufen)))
        bereiche.append(Bereich('panda:termine-ics',Zustand.VOLLSTAENDIG))
    except IcsUngueltig:
        warnungen.add(Fehler.ICS_UNGUELTIG)
        bereiche.append(Bereich('panda:termine-ics',Zustand.UNVOLLSTAENDIG,Fehler.ICS_UNGUELTIG))
    kennzahlen[Teilquelle.PANDA_ICS] = len(ics)
    monate_ok = bool(roh.monate)
    gelesen = []
    if roh.monate is not None:
        for monat, daten in sorted(roh.monate.items()):
            try:
                monatsintervalle([monat])  # auch den Monatsschlüssel validieren
                monate.extend(bilde_monat(daten,roh.monate_abgerufen))
                gelesen.append(monat)
            except ValueError:
                monate_ok = False
    if monate_ok:
        # Ein Event kann in mehreren Tagen oder Monaten vorkommen.
        dedupliziert = {}
        for t in monate:
            if t.id in dedupliziert and dedupliziert[t.id] != t:
                monate_ok = False
            dedupliziert[t.id] = t
        monate = list(dedupliziert.values())
    if monate_ok:
        voll.add(Teilquelle.PANDA_MONATSANSICHT)
        abrufe['panda-monatsansicht'] = (Teilquelle.PANDA_MONATSANSICHT,_abruf(roh.monate_abgerufen,monatsintervalle(gelesen)))
        bereiche.append(Bereich('panda:termine-monatsansicht',Zustand.VOLLSTAENDIG))
    else:
        warnungen.add(Fehler.MONATSANSICHT_UNBEKANNT)
        bereiche.append(Bereich('panda:termine-monatsansicht',Zustand.UNVOLLSTAENDIG,Fehler.MONATSANSICHT_UNBEKANNT))
    kennzahlen[Teilquelle.PANDA_MONATSANSICHT] = len({t.id for t in monate})
    for kurs in roh.kurse:
        if kurs.kurs not in ziele.kurse:
            continue
        r = bilde_aktivitaetsdaten(kurs)
        html.extend(r.termine)
        warnungen.update(r.warnungen)
        if r.vollstaendig:
            voll.update({Teilquelle.PANDA_HTML,Teilquelle.PANDA_AUFGABENSEITE})
            alt = bestaende[f'kurs-{kurs.kurs}'].termine
            verschwunden = {t.aktivitaet for t in alt if t.aktivitaet is not None} - kurs.cmids
            kurs_abdeckung[kurs.kurs] = {
                Teilquelle.PANDA_HTML:GANZ,
                Teilquelle.PANDA_AUFGABENSEITE:Aktivitaeten(kurs.aufgabenseiten|frozenset(verschwunden))}
            abrufe[f'panda-html:{kurs.kurs}'] = (Teilquelle.PANDA_HTML,{'abgerufen':_iso(kurs.abgerufen)})
        fehler = next((f for f in r.warnungen if f in (Fehler.ZEITZONE_UNBEKANNT,Fehler.TERMIN_LABEL_UNBEKANNT)),None)
        bereiche.append(Bereich(f'panda:termine-html:{kurs.kurs}',
            Zustand.VOLLSTAENDIG if r.vollstaendig else Zustand.UNVOLLSTAENDIG,fehler))
    for quelle in (Teilquelle.PANDA_HTML,Teilquelle.PANDA_AUFGABENSEITE):
        kennzahlen[quelle] = sum(quelle in t.herkunft for t in html)
    # HTML bleibt roh: Aktuelle und behaltene Events müssen gemeinsam um den Zeit-Treffer konkurrieren.
    verbunden = verbinde(ics,monate,(),())
    warnungen.update(verbunden.warnungen)
    geliefert = {}
    for t in verbunden.termine:
        if t.kurs is not None:
            if t.kurs not in ziele.kurse:
                continue
            schluessel = f'kurs-{t.kurs}'
        else:
            if isinstance(t.zeit,Unbekannt):
                continue  # HTML ohne Zeit ist immer einem Kurs zugeordnet.
            datum = t.zeit.start.date() if isinstance(t.zeit,Zeitpunkt) else t.zeit.start
            sem = semester_von(datum,ziele.grenzen)
            schluessel = f'allgemein-{sem}'
            if schluessel not in dateien:
                dateien[schluessel] = ablage.wurzel/'data'/sem/'allgemein'/'termine.json'
                bestaende[schluessel] = lese(ablage,schluessel,dateien[schluessel])
        geliefert.setdefault(schluessel,[]).append(t)
    plan_dateien = {}
    html_je_datei = {}
    for termin in html:
        html_je_datei.setdefault(f'kurs-{termin.kurs}',[]).append(termin)
    for schluessel,pfad in sorted(dateien.items()):
        abdeckung = {}
        if Teilquelle.PANDA_ICS in voll:
            abdeckung[Teilquelle.PANDA_ICS] = ics_fenster(roh.ics_abgerufen)
        if Teilquelle.PANDA_MONATSANSICHT in voll:
            abdeckung[Teilquelle.PANDA_MONATSANSICHT] = monatsintervalle(gelesen)
        if schluessel.startswith('kurs-'):
            abdeckung.update(kurs_abdeckung.get(int(schluessel.removeprefix('kurs-')),{}))
        plan_dateien[schluessel] = DateiPlan(pfad,bestaende[schluessel],tuple(geliefert.get(schluessel,())),
                                           abdeckung,tuple(html_je_datei.get(schluessel,())))
        if bestaende[schluessel].zustand == 'gesperrt':
            bereiche.append(Bereich(f'panda:termine-bestand:{schluessel}',Zustand.UNVOLLSTAENDIG,
                                    Fehler.TERMINE_BESTAND_UNGUELTIG))
    for fehler in sorted(warnungen):
        umgebung.log.ereignis(stufe='fehler' if fehler in (Fehler.ICS_UNGUELTIG,Fehler.MONATSANSICHT_UNBEKANNT,
            Fehler.ZEITZONE_UNBEKANNT) else 'warnung',quelle='panda',fehler=fehler,
            ort='panda_sync.termine.panda:bereite_panda_vor')
    return PandaPlan(plan_dateien,frozenset(voll),tuple(bereiche),abrufe,kennzahlen)


def _verbinde_behaltene_events(plan, loeschen):
    ziele = {t.id:s for s,d in plan.dateien.items() for t in d.bestand.termine}
    ziele.update({t.id:s for s,d in plan.dateien.items() for t in d.html})
    ziele.update({t.id:s for s,d in plan.dateien.items() for t in d.neu})
    geliefert = [t for d in plan.dateien.values() for t in d.neu]
    behalten = [t for d in plan.dateien.values() for t in fuehre_zusammen(
        d.bestand.termine,d.neu,{h:a for h,a in d.abdeckung.items() if h in loeschen}).termine]
    verbunden = verbinde(geliefert,(),[t for d in plan.dateien.values() for t in d.html],behalten)
    neu = {}
    for termin in verbunden.termine:
        neu.setdefault(ziele[termin.id],[]).append(termin)
    return {s:replace(d,neu=tuple(neu.get(s,()))) for s,d in plan.dateien.items()},verbunden.warnungen


def schreibe_panda(umgebung, plan, state, *, vollstaendig, loeschen=frozenset()):
    """Erst Ersatz in allen Dateien sichern, danach dateiübergreifend bereinigen."""
    if not vollstaendig <= plan.vollstaendig or not loeschen <= vollstaendig:
        raise ValueError('Lösch- oder Vollständigkeitsfreigabe')
    dateien,warnungen = _verbinde_behaltene_events(plan,loeschen)
    for fehler in warnungen:
        umgebung.log.ereignis(stufe='warnung',quelle='panda',fehler=fehler,
                             ort='panda_sync.termine.panda:schreibe_panda')
    bereiche = []
    for bereich in plan.bereiche:
        quelle = { 'panda:termine-ics':Teilquelle.PANDA_ICS,
                   'panda:termine-monatsansicht':Teilquelle.PANDA_MONATSANSICHT }.get(bereich.name)
        if bereich.name.startswith('panda:termine-html:'):
            quelle = Teilquelle.PANDA_HTML
        # H4 kann die Lese-Vollständigkeit nach dem Vorbereiten zurücknehmen.
        if bereich.zustand is Zustand.VOLLSTAENDIG and quelle is not None and quelle not in vollstaendig:
            bereich = replace(bereich,zustand=Zustand.UNVOLLSTAENDIG)
        bereiche.append(bereich)
    besitzer = {t.id:s for s,d in dateien.items() for t in d.neu}
    ereignisse = {t.id:t for d in dateien.values() for t in d.neu if t.id.startswith('panda:event:')}
    phase_eins = {}
    try:
        for schluessel,d in dateien.items():
            if d.bestand.zustand == 'gesperrt':
                continue
            abdeckung = {h:a for h,a in d.abdeckung.items() if h in loeschen}
            abgeloest = frozenset(t.id for t in d.bestand.termine if t.id.startswith('panda:cm:') and any(
                e.aktivitaet == t.aktivitaet and e.typ == t.typ and e.herkunft & loeschen
                for e in d.neu if e.id.startswith('panda:event:')))
            # Global gelieferte IDs bleiben bis zur erfolgreichen Sicherung aller Ersatzziele erhalten.
            geschuetzt = tuple(t for t in d.bestand.termine if t.id in besitzer and besitzer[t.id] != schluessel)
            neu = (*d.neu,*geschuetzt)
            r = fuehre_zusammen(d.bestand.termine,neu,abdeckung,abgeloest)
            schreibe(umgebung.ablage,umgebung.register,schluessel,d.pfad,r.termine)
            phase_eins[schluessel] = r.termine
        # Phase 2 startet ausschließlich nach Erfolg jeder ungesperrten Datei in Phase 1.
        for schluessel,d in dateien.items():
            if schluessel not in phase_eins:
                continue
            abgeloest = frozenset(t.id for t in phase_eins[schluessel] if t.id in ereignisse
                and besitzer[t.id] != schluessel and ereignisse[t.id].herkunft & loeschen
                and dateien[besitzer[t.id]].bestand.zustand != 'gesperrt')
            if abgeloest:
                r = fuehre_zusammen(phase_eins[schluessel],[],{},abgeloest)
                schreibe(umgebung.ablage,umgebung.register,schluessel,d.pfad,r.termine)
    except (OSError,SecretInAusgabe):
        umgebung.log.ereignis(stufe='fehler',quelle='panda',fehler=Fehler.INTERNER_FEHLER,
                             ort='panda_sync.termine.panda:schreibe_panda')
        return [*bereiche,Bereich('panda:termine-schreiben',Zustand.UNVOLLSTAENDIG,Fehler.INTERNER_FEHLER)]
    if not umgebung.ablage.dry_run:
        for key,(teilquelle,abruf) in plan.abrufe.items():
            if teilquelle in vollstaendig:
                state.abrufe[key] = dict(abruf)
    for teilquelle,wert in plan.kennzahlen.items():
        umgebung.log.ereignis(stufe='info',quelle='panda',kennzahl='termine_'+teilquelle.replace('-','_'),wert=wert)
    return bereiche
