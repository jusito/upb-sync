"""PAUL-UTF-16LE und geprüfte CampusNetZeit auf dem gemeinsamen ICS-Grundleser."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.termine.ics import IcsUngueltig, lese as grundleser


class PaulIcsFehler(IcsUngueltig):
    def __init__(self,fehler):
        super().__init__(fehler.value);self.fehler=fehler


@dataclass(frozen=True)
class SitzungRoh:
    uid: str
    titel: str
    beginn: datetime
    ende: datetime
    ort: str | None


def _zone(zone):
    try:
        if any(e.name not in {'TZID','LAST-MODIFIED','TZURL'} for e in zone.eigenschaften):raise ValueError('Zeitzoneneigenschaft')
        if zone.eins('TZID').wert!='CampusNetZeit' or len(zone.komponenten)!=2:raise ValueError('TZID')
        if {k.name for k in zone.komponenten}!={'STANDARD','DAYLIGHT'}:raise ValueError('Übergänge')
        for k in zone.komponenten:
            monat,stunde,von,bis=(10,3,'+0200','+0100') if k.name=='STANDARD' else (3,2,'+0100','+0200')
            if k.komponenten:raise ValueError('Kinder')
            # Nur die beobachtete RRULE bestimmt Übergänge; RDATE/EXDATE/EXRULE
            # und unbekannte Eigenschaften werden nicht still übergangen.
            erlaubt={'DTSTART','RRULE','TZOFFSETFROM','TZOFFSETTO','TZNAME','COMMENT'}
            if any(e.name not in erlaubt for e in k.eigenschaften):raise ValueError('Übergangseigenschaft')
            if any(k.eins(n).parameter for n in ('DTSTART','TZOFFSETFROM','TZOFFSETTO')):raise ValueError('Übergangsparameter')
            regel=k.eins('RRULE');teile=regel.wert.split(';');rr=dict(x.split('=') for x in teile)
            if len(rr)!=len(teile) or rr!={'FREQ':'YEARLY','BYDAY':'-1SU','BYMONTH':str(monat)} or regel.parameter:raise ValueError('RRULE')
            start=datetime.strptime(k.eins('DTSTART').wert,'%Y%m%dT%H%M%S')
            if (start.month,start.hour,start.minute,start.second)!=(monat,stunde,0,0) or start.weekday()!=6 or (start+timedelta(days=7)).month==monat:raise ValueError('Übergangsdatum')
            if k.eins('TZOFFSETFROM').wert!=von or k.eins('TZOFFSETTO').wert!=bis:raise ValueError('Offset')
    except (ValueError,TypeError,KeyError):
        raise PaulIcsFehler(Fehler.ICS_ZEITZONE) from None


def _zeit(e):
    if e.parameter!={'TZID':'CampusNetZeit'} or not re.fullmatch(r'[0-9]{8}T[0-9]{6}',e.wert):raise ValueError('Ereigniszeit')
    return datetime.strptime(e.wert,'%Y%m%dT%H%M%S')


def lese(daten):
    try:
        text=daten.decode('utf-16-le').removeprefix('\ufeff')
        kalender=grundleser(text.encode('utf-8'))
        zonen=[k for k in kalender.komponenten if k.name=='VTIMEZONE']
        if len(zonen)!=1:raise PaulIcsFehler(Fehler.ICS_ZEITZONE)
        _zone(zonen[0]);result=[];uids=set()
        for k in kalender.komponenten:
            if k.name=='VTIMEZONE':continue
            if k.name!='VEVENT' or k.komponenten:raise ValueError('Ereignis')
            uid=k.eins('UID').wert
            if not uid.strip() or ':' in uid or uid in uids:raise ValueError('UID')
            uids.add(uid);beginn=_zeit(k.eins('DTSTART'));ende=_zeit(k.eins('DTEND'))
            if ende<beginn:raise ValueError('Zeitfolge')
            titel=k.eins('SUMMARY').text;ort=k.eins('LOCATION',pflicht=False)
            if not titel.strip():raise ValueError('Titel')
            result.append(SitzungRoh(uid,titel,beginn,ende,ort.text if ort and ort.text.strip() else None))
        return tuple(result)
    except PaulIcsFehler:raise
    except (UnicodeError,ValueError,AttributeError,TypeError):
        raise PaulIcsFehler(Fehler.ICS_UNGUELTIG) from None
