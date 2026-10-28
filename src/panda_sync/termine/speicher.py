"""Maßgeblicher State-Bestand und identische, wiederherstellbare Nutzdatei."""

import json
import re
from dataclasses import dataclass, replace

from panda_sync.ausgabe import links
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.termine.modell import Termin, von_json, zu_json


@dataclass(frozen=True)
class Bestand:
    zustand: str
    termine: tuple[Termin, ...] = ()


def state_pfad(ablage, schluessel):
    if not isinstance(schluessel,str) or not re.fullmatch(
            r'(?:kurs-[1-9][0-9]{0,17}|(?:allgemein|stundenplan)-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4}))',schluessel):
        raise ValueError('Terminschlüssel')
    return ablage.wurzel/'state'/'termine'/f'{schluessel}.json'


def lese(ablage, schluessel, pfad):
    state = state_pfad(ablage,schluessel)
    try:
        # Derselbe Pfadschutz wie beim Schreiben, auch für maßgebliche Lesedaten.
        ablage._teile(state,('state',))
        ablage._teile(pfad,('data',))
        quelle = state if state.exists() else pfad
        if not quelle.exists():
            return Bestand('fehlt')
        with open(quelle,encoding='utf-8') as datei:
            termine = von_json(json.load(datei))
        return Bestand('gueltig',termine)
    except (ValueError,TypeError,OSError,UnicodeError):
        ablage._log.ereignis(stufe='fehler',fehler=Fehler.TERMINE_BESTAND_UNGUELTIG,
                            ort='panda_sync.termine.speicher:lese')
        return Bestand('gesperrt')


def schreibe(ablage, register, schluessel, pfad, termine):
    sauber = []
    for termin in termine:
        daten = {f:links.ersetze_links(getattr(termin,f),register)
                 for f in ('titel','ort','geltungsbereich') if getattr(termin,f) is not None}
        if termin.url is not None:
            daten['url'] = links.kanonisch(termin.url,register)
        if termin.zeit.rohtext is not None:
            daten['zeit'] = replace(termin.zeit,rohtext=links.ersetze_links(termin.zeit.rohtext,register))
        sauber.append(replace(termin,**daten))
    daten = zu_json(sauber)
    roh = json.dumps(daten,ensure_ascii=False,indent=1,sort_keys=True).encode('utf-8')
    if ablage._register.enthaelt_struktur(daten) or ablage._register.enthaelt(roh):
        ablage._secret_gefunden()
    # State zuerst: selbst bei nachfolgendem Fehler bleibt die nächste Wiederherstellung möglich.
    for ziel in (state_pfad(ablage,schluessel),pfad):
        teile = ablage._teile(ziel,('state','data'))
        ablage._pruefe_namen(*teile)
        if not ziel.exists() or ziel.read_bytes() != roh:
            ablage.schreibe_json(ziel,daten)
