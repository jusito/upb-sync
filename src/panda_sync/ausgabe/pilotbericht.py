"""Begrenzter F-Beleg aus dem vorhandenen typisierten Lauf-Log; keine Netz-/Secretladung."""

import json
import math
import re
from datetime import datetime
from pathlib import Path

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import PRUEFER
from panda_sync.geheim.register import SecretRegister
from panda_sync.netz.regeln import REGELN

_SEM = r"(?:WS([0-9]{4})-([0-9]{2})|SS([0-9]{4}))"
# Namen werden ausschließlich hier klassifiziert, niemals durchgereicht.
_MUSTER = {
    'panda': (
        (r'panda', 'quelle'),
        (r'panda:kursliste', 'kursliste'),
        (r'panda:kursauswahl', 'kursauswahl'),
        (r'panda:kodierung', 'kodierung'),
        *((r'panda:'+n+r':([1-9][0-9]*)', n.replace('-', '_'))
          for n in ('kurs', 'bewertungen', 'ankuendigungen', 'termine-html')),
        (r'panda:termine-ics', 'termine_ics'),
        (r'panda:termine-monatsansicht', 'termine_monatsansicht'),
        (r'panda:termine-schreiben', 'termine_schreiben'),
        (r'panda:termine-bestand:kurs-([1-9][0-9]*)', 'termine_bestand'),
        (r'panda:termine-bestand:allgemein-'+_SEM, 'termine_bestand_allgemein'),
    ),
    **{q: (
        (re.escape(q), 'quelle'),
        (re.escape(q)+':login', 'login'),
        (re.escape(q)+':schreiben', 'schreiben'),
        (re.escape(q)+':termine-bestand:(?:allgemein|stundenplan)-'+_SEM, 'termine_bestand_allgemein'),
        (r'regeln', 'regeln'),
        (r'regeln:'+_SEM, 'regeln'),
        *(([(r'paul:pruefungen:'+_SEM, 'pruefungen'),
             (r'paul:sitzungen:([0-9]{4})-(0[1-9]|1[0-2])', 'sitzungen')]) if q=='paul' else
          [(r'uni-web:tabelle', 'tabelle'), (r'uni-web:fristen', 'fristen')]),
    ) for q in ('paul', 'uni-web')},
}
_TYPEN = {q: frozenset(typ for _, typ in muster) for q, muster in _MUSTER.items()}
_KURS_TYPEN = frozenset(('kurs', 'bewertungen', 'ankuendigungen', 'termine_html', 'termine_bestand'))
_ZUSTAENDE = frozenset(('vollstaendig', 'unvollstaendig', 'zurueckgestellt'))
_DIENST = frozenset(('dienst_aktiv', 'dienst_still', 'dienst_fehlt'))
_REGELN = frozenset(r.id for r in REGELN)

_META = frozenset(('zeit', 'lauf', 'stufe', 'quelle'))
_NETZFELDER = frozenset(('methode', 'host', 'regel', 'status', 'dauer_ms'))
_QUELLREGELN = {q: frozenset(r for r in _REGELN if r[0] in buchstaben)
                for q,buchstaben in (('panda','PVY'), ('paul','AC'), ('uni-web','W'))}
_METHODEN_REGEL = {r: frozenset(regel.methode for regel in REGELN if regel.id == r) for r in _REGELN}
_ENDZIEL_REGELN = frozenset(r.id for r in REGELN if r.endziel)
_PFLICHTREGELN = {'panda': frozenset(('P1','P2','P3','P4','P8','P9','P10','P11','P13')),
                  'paul': frozenset(('A1','A2','A3','A4','C1','C2','C3','C4','C5','C7')),
                  'uni-web': frozenset(('W1','W2'))}


def _request_art(z, quelle):
    """Pflichtfelder je Netzereignis; reguläre Nicht-Requests bleiben ausdrücklich sichtbar."""
    schritt = z.get('schritt')
    if not _NETZFELDER & z.keys() and schritt not in ('kette_beendet','ziel_nur_gelesen'):
        return None
    if z.get('quelle') != quelle or 'methode' not in z:
        raise ValueError
    regel = z.get('regel')
    if regel is not None and regel not in _QUELLREGELN[quelle]:
        raise ValueError
    if schritt in ('kette_beendet','ziel_nur_gelesen'):
        erlaubt = _ENDZIEL_REGELN if schritt == 'kette_beendet' else {'P5'}
        if (z.keys() != _META | {'schritt','methode','regel'} or z['methode'] != 'GET' or
                z['stufe'] != 'info' or regel not in erlaubt):
            raise ValueError
        return None
    if not z.keys() <= _META | _NETZFELDER | {'fehler'}:
        raise ValueError
    if 'dauer_ms' in z:
        if (not (_META | {'methode','regel','host','dauer_ms'}) <= z.keys() or
                regel is None or z['methode'] not in _METHODEN_REGEL[regel] or
                ('status' not in z and z.get('fehler') not in ('netz_timeout','netz_fehler'))):
            raise ValueError
        return 'gesendet'
    if 'fehler' not in z or 'status' in z or z['stufe'] != 'warnung':
        raise ValueError
    return 'abgelehnt'


def protokolliere_bereiche(log, quelle, bereiche):
    """Vorhandene Bereichsnamen vor dem Loggen auf feste Typen und Zahlen reduzieren."""
    for bereich in bereiche:
        for muster, typ in _MUSTER.get(quelle, ()):
            treffer = re.fullmatch(muster, bereich.name)
            if treffer is not None:
                log.ereignis(schritt='bereich_ende', quelle=quelle, kennzahl=typ,
                             vergleich=bereich.zustand.value,
                             ids=[int(g) for g in treffer.groups() if g is not None], fehler=bereich.fehler)
                break
        else:
            log.ereignis(stufe='fehler', fehler=Fehler.LOG_FELD_UNZULAESSIG)


def _objekt(paare):
    ergebnis = {}
    for k, v in paare:
        if k in ergebnis:
            raise ValueError
        ergebnis[k] = v
    return ergebnis


def _zeile(text):
    z = json.loads(text, object_pairs_hook=_objekt)
    if not isinstance(z, dict) or not {'zeit', 'lauf', 'stufe'} <= z.keys():
        raise ValueError
    if not isinstance(z['lauf'], str) or re.fullmatch(r'[0-9a-f]{16}', z['lauf']) is None:
        raise ValueError
    if not isinstance(z['zeit'], str) or re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z', z['zeit']) is None:
        raise ValueError
    datetime.fromisoformat(z['zeit'])
    for k, v in z.items():
        if k not in ('zeit', 'lauf') and (k not in PRUEFER or not PRUEFER[k](v)):
            raise ValueError
    if 'wert' in z and not math.isfinite(z['wert']):
        raise ValueError
    return z


def auswerten(pfad: Path | None, *, quelle: str, kurs: int | None = None, lauf: str | None = None, register=None) -> dict:
    """Eine vollständige einzelne Logdatei auswerten; Rohdaten verlassen diese Funktion nie."""
    bericht = {'quelle': quelle, 'ids': [] if kurs is None else [kurs], 'vollstaendig': False,
               'bereiche': [], 'requests': {}, 'abgelehnt': 0,
               'ffmpeg': {'erfolgreich': 0, 'dauer_ms': []}, 'bestaetigte_dateien': [],
               'ausstehende_dateien': [],
               'ressourcen': {'bodytransfer': 'nicht_gemessen', 'ram_spitze': 'nicht_gemessen'},
               'fehler': []}
    erwartet_lauf = lauf
    gueltig, start, ende, lauf = True, None, None, None
    fehler, gesehen = set(), set()
    netz_abschluss = None
    staende = []
    try:
        if pfad is None or Path(pfad).is_symlink():
            raise ValueError
        with open(pfad, encoding='utf-8') as datei:
            for text in datei:
                try:
                    z = _zeile(text)
                    if lauf is None:
                        lauf = z['lauf']
                    if z['lauf'] != lauf or (erwartet_lauf is not None and z['lauf'] != erwartet_lauf) or ende is not None:
                        raise ValueError
                    if z.get('quelle', quelle) != quelle:
                        raise ValueError
                    if z.get('fehler'):
                        fehler.add(z['fehler'])
                    if z.get('schritt') == 'lauf_start':
                        if start is not None or z.get('quelle') != quelle or z.get('ids', []) != bericht['ids']:
                            raise ValueError
                        if z.get('vergleich') not in ('dry_run', 'schreibend'):
                            raise ValueError
                        bericht['modus'] = z['vergleich']
                        start = z
                    elif start is None:
                        raise ValueError
                    if z.get('schritt') == 'bereich_ende':
                        typ, ids = z.get('kennzahl'), z.get('ids')
                        if typ not in _TYPEN[quelle] or z.get('vergleich') not in _ZUSTAENDE or ids is None:
                            raise ValueError
                        if quelle == 'panda' and typ in _KURS_TYPEN and ids != [kurs]:
                            raise ValueError
                        kennung = (typ, *ids)
                        if kennung in gesehen:
                            raise ValueError
                        gesehen.add(kennung)
                        b = {'typ': typ, 'ids': ids, 'zustand': z['vergleich']}
                        if z.get('fehler'):
                            b['fehler'] = z['fehler']
                        bericht['bereiche'].append(b)
                    art = _request_art(z, quelle) if z.get('schritt') != 'ffmpeg' else None
                    if art is not None:
                        if netz_abschluss is not None:
                            raise ValueError
                        if art == 'gesendet':
                            regel = z['regel']
                            bericht['requests'][regel] = bericht['requests'].get(regel, 0)+1
                        else:
                            bericht['abgelehnt'] += 1
                    if z.get('schritt') == 'netz_abschluss':
                        if (netz_abschluss is not None or z.keys() != _META | {'schritt','kennzahl','wert','anzahl'} or
                                z.get('kennzahl') != 'requests' or z['stufe'] != 'info' or type(z.get('wert')) is not int or z['wert'] < 0):
                            raise ValueError
                        netz_abschluss = z
                    if z.get('schritt') == 'ffmpeg':
                        if z.get('kennzahl') != 'exit_code' or z.get('wert') != 0 or 'dauer_ms' not in z:
                            raise ValueError
                        bericht['ffmpeg']['erfolgreich'] += 1
                        bericht['ffmpeg']['dauer_ms'].append(z['dauer_ms'])
                    if z.get('kennzahl') in ('bestaetigte_dateien', 'kodierung_ausstehend'):
                        if z.get('ids') != [kurs] or type(z.get('wert')) is not int or z['wert'] < 0:
                            raise ValueError
                        feld = 'bestaetigte_dateien' if z['kennzahl'] == 'bestaetigte_dateien' else 'ausstehende_dateien'
                        bericht[feld].append({'ids': [kurs], 'anzahl': z['wert']})
                    if z.get('schritt') == 'kodierung_stand':
                        # Plan Medien-zweistufig §7.3: offene Aufträge, ungemeldete Verwerfungen, Dienstzustand.
                        if (z.get('kennzahl') != 'auftraege' or type(z.get('wert')) is not int or z['wert'] < 0
                                or z.get('vergleich') not in _DIENST or type(z.get('anzahl')) is not int):
                            raise ValueError
                        staende.append({'offen': z['wert'], 'verworfen': z['anzahl'], 'dienst': z['vergleich']})
                    if z.get('schritt') == 'lauf_ende':
                        if z.get('kennzahl') != 'exit_code' or type(z.get('wert')) is not int or z['wert'] not in (0,1,2,4):
                            raise ValueError
                        ende = z
                except (ValueError, TypeError, KeyError, OverflowError):
                    gueltig = False
    except (OSError, UnicodeError, ValueError):
        gueltig = False
    typen = {b['typ'] for b in bericht['bereiche']}
    erwartet = {'panda': {'kursliste', 'kurs', 'bewertungen', 'ankuendigungen', 'termine_ics',
                          'termine_monatsansicht', 'termine_html', 'kodierung'},
                'paul': {'pruefungen', 'sitzungen', 'regeln'},
                'uni-web': {'tabelle', 'fristen', 'regeln'}}[quelle]
    if ende is not None:
        bericht['exit_code'] = ende['wert']
    if start is not None and ende is not None:
        dauer = datetime.fromisoformat(ende['zeit'])-datetime.fromisoformat(start['zeit'])
        if dauer.total_seconds() >= 0:
            bericht['wandzeit_ms'] = int(dauer.total_seconds()*1000)
        else:
            gueltig = False
    if lauf is not None:
        bericht['lauf'] = lauf
    if quelle == 'panda':
        if len(staende) == 1:
            bericht['kodierung'] = staende[0]
        if len(staende) != 1 or len(bericht['ausstehende_dateien']) != 1:
            fehler.add(Fehler.BERICHT_UNVOLLSTAENDIG.value)
    elif staende or bericht['ausstehende_dateien']:
        fehler.add(Fehler.BERICHT_UNVOLLSTAENDIG.value)
    if not gueltig or start is None or ende is None or ende.get('anzahl') != len(bericht['bereiche']) or not erwartet <= typen or (quelle == 'panda' and len(bericht['bestaetigte_dateien']) != 1):
        fehler.add(Fehler.BERICHT_UNVOLLSTAENDIG.value)
    if (netz_abschluss is None or netz_abschluss['wert'] != sum(bericht['requests'].values()) or
            netz_abschluss['anzahl'] != bericht['abgelehnt'] or not _PFLICHTREGELN[quelle] <= bericht['requests'].keys()):
        fehler.add(Fehler.BERICHT_UNVOLLSTAENDIG.value)
    bericht['fehler'] = sorted(fehler)
    bericht['vollstaendig'] = (Fehler.BERICHT_UNVOLLSTAENDIG.value not in fehler and
        not fehler & {Fehler.SECRET_GEFILTERT.value, Fehler.LOG_FELD_UNZULAESSIG.value, Fehler.BIBLIOTHEK_LOG.value} and
        bericht['abgelehnt'] == 0 and bericht.get('exit_code') == 0 and
        all(b['zustand'] == 'vollstaendig' for b in bericht['bereiche']))
    register = register or SecretRegister()
    if register.enthaelt_struktur(bericht):
        return {'vollstaendig': False, 'fehler': [Fehler.SECRET_GEFILTERT.value]}
    return bericht
