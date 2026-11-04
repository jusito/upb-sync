"""Bounded F evidence from the existing typed run log; no network or secret loading."""

import json
import math
import re
from datetime import datetime
from pathlib import Path

from panda_sync.output.errors import ErrorCode
from panda_sync.output.log import CHECKER
from panda_sync.secret.register import SecretRegister
from panda_sync.net.rules import RULES

_SEM = r"(?:WS([0-9]{4})-([0-9]{2})|SS([0-9]{4}))"
# Names are classified only here, never passed through. Fixed pairs pattern -> type (plan
# english-contracts §4.4): every literal has one target.
_PATTERN = {
    'panda': (
        (r'panda', 'quelle'),
        (r'panda:kursliste', 'kursliste'),
        (r'panda:kursauswahl', 'kursauswahl'),
        (r'panda:kodierung', 'kodierung'),
        (r'panda:kurs:([1-9][0-9]*)', 'kurs'),
        (r'panda:bewertungen:([1-9][0-9]*)', 'bewertungen'),
        (r'panda:ankuendigungen:([1-9][0-9]*)', 'ankuendigungen'),
        (r'panda:termine-html:([1-9][0-9]*)', 'termine_html'),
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
_TYPES = {q: frozenset(typ for _, typ in pattern) for q, pattern in _PATTERN.items()}
_COURSE_TYPES = frozenset(('kurs', 'bewertungen', 'ankuendigungen', 'termine_html', 'termine_bestand'))
_STATUSES = frozenset(('vollstaendig', 'unvollstaendig', 'zurueckgestellt'))
_SERVICE = frozenset(('dienst_aktiv', 'dienst_still', 'dienst_fehlt'))
_RULES = frozenset(r.id for r in RULES)

_META = frozenset(('zeit', 'lauf', 'stufe', 'quelle'))
_NET_FIELDS = frozenset(('methode', 'host', 'regel', 'status', 'dauer_ms'))
_SOURCE_RULES = {q: frozenset(r for r in _RULES if r[0] in letters)
                for q,letters in (('panda','PVY'), ('paul','AC'), ('uni-web','W'))}
_METHODS_RULE = {r: frozenset(rule.method for rule in RULES if rule.id == r) for r in _RULES}
_FINAL_DESTINATION_RULES = frozenset(r.id for r in RULES if r.final_destination)
_REQUIRED_RULES = {'panda': frozenset(('P1','P2','P3','P4','P8','P9','P10','P11','P13')),
                  'paul': frozenset(('A1','A2','A3','A4','C1','C2','C3','C4','C5','C7')),
                  'uni-web': frozenset(('W1','W2'))}


def _request_kind(z, quelle):
    """Required fields per network event; regular non-requests stay explicitly visible."""
    step = z.get('schritt')
    if not _NET_FIELDS & z.keys() and step not in ('kette_beendet','ziel_nur_gelesen'):
        return None
    if z.get('quelle') != quelle or 'methode' not in z:
        raise ValueError
    rule = z.get('regel')
    if rule is not None and rule not in _SOURCE_RULES[quelle]:
        raise ValueError
    if step in ('kette_beendet','ziel_nur_gelesen'):
        allowed = _FINAL_DESTINATION_RULES if step == 'kette_beendet' else {'P5'}
        if (z.keys() != _META | {'schritt','methode','regel'} or z['methode'] != 'GET' or
                z['stufe'] != 'info' or rule not in allowed):
            raise ValueError
        return None
    if not z.keys() <= _META | _NET_FIELDS | {'fehler'}:
        raise ValueError
    if 'dauer_ms' in z:
        if (not (_META | {'methode','regel','host','dauer_ms'}) <= z.keys() or
                rule is None or z['methode'] not in _METHODS_RULE[rule] or
                ('status' not in z and z.get('fehler') not in ('netz_timeout','netz_fehler'))):
            raise ValueError
        return 'gesendet'
    if 'fehler' not in z or 'status' in z or z['stufe'] != 'warnung':
        raise ValueError
    return 'abgelehnt'


def log_areas(log, quelle, areas):
    """Reduce existing area names to fixed types and numbers before logging."""
    for area in areas:
        for pattern, typ in _PATTERN.get(quelle, ()):
            match = re.fullmatch(pattern, area.name)
            if match is not None:
                log.event(schritt='bereich_ende', quelle=quelle, kennzahl=typ,
                             vergleich=area.status.value,
                             ids=[int(g) for g in match.groups() if g is not None], fehler=area.error)
                break
        else:
            log.event(stufe='fehler', fehler=ErrorCode.LOG_FIELD_INADMISSIBLE)


def _object(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError
        result[k] = v
    return result


def _line(text):
    z = json.loads(text, object_pairs_hook=_object)
    if not isinstance(z, dict) or not {'zeit', 'lauf', 'stufe'} <= z.keys():
        raise ValueError
    if not isinstance(z['lauf'], str) or re.fullmatch(r'[0-9a-f]{16}', z['lauf']) is None:
        raise ValueError
    if not isinstance(z['zeit'], str) or re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z', z['zeit']) is None:
        raise ValueError
    datetime.fromisoformat(z['zeit'])
    for k, v in z.items():
        if k not in ('zeit', 'lauf') and (k not in CHECKER or not CHECKER[k](v)):
            raise ValueError
    if 'wert' in z and not math.isfinite(z['wert']):
        raise ValueError
    return z


def evaluate(path: Path | None, *, quelle: str, kurs: int | None = None, run: str | None = None, register=None) -> dict:
    """Evaluate one complete single log file; raw data never leaves this function."""
    report = {'quelle': quelle, 'ids': [] if kurs is None else [kurs], 'vollstaendig': False,
               'bereiche': [], 'requests': {}, 'abgelehnt': 0,
               'ffmpeg': {'erfolgreich': 0, 'dauer_ms': []}, 'bestaetigte_dateien': [],
               'ausstehende_dateien': [],
               'ressourcen': {'bodytransfer': 'nicht_gemessen', 'ram_spitze': 'nicht_gemessen'},
               'fehler': []}
    expected_run = run
    valid, start, finish, run = True, None, None, None
    error, seen = set(), set()
    net_completion = None
    states = []
    try:
        if path is None or Path(path).is_symlink():
            raise ValueError
        with open(path, encoding='utf-8') as file:
            for text in file:
                try:
                    z = _line(text)
                    if run is None:
                        run = z['lauf']
                    if z['lauf'] != run or (expected_run is not None and z['lauf'] != expected_run) or finish is not None:
                        raise ValueError
                    if z.get('quelle', quelle) != quelle:
                        raise ValueError
                    if z.get('fehler'):
                        error.add(z['fehler'])
                    if z.get('schritt') == 'lauf_start':
                        if start is not None or z.get('quelle') != quelle or z.get('ids', []) != report['ids']:
                            raise ValueError
                        if z.get('vergleich') not in ('dry_run', 'schreibend'):
                            raise ValueError
                        report['modus'] = z['vergleich']
                        start = z
                    elif start is None:
                        raise ValueError
                    if z.get('schritt') == 'bereich_ende':
                        typ, ids = z.get('kennzahl'), z.get('ids')
                        if typ not in _TYPES[quelle] or z.get('vergleich') not in _STATUSES or ids is None:
                            raise ValueError
                        if quelle == 'panda' and typ in _COURSE_TYPES and ids != [kurs]:
                            raise ValueError
                        identifier = (typ, *ids)
                        if identifier in seen:
                            raise ValueError
                        seen.add(identifier)
                        b = {'typ': typ, 'ids': ids, 'zustand': z['vergleich']}
                        if z.get('fehler'):
                            b['fehler'] = z['fehler']
                        report['bereiche'].append(b)
                    kind = _request_kind(z, quelle) if z.get('schritt') != 'ffmpeg' else None
                    if kind is not None:
                        if net_completion is not None:
                            raise ValueError
                        if kind == 'gesendet':
                            rule = z['regel']
                            report['requests'][rule] = report['requests'].get(rule, 0)+1
                        else:
                            report['abgelehnt'] += 1
                    if z.get('schritt') == 'netz_abschluss':
                        if (net_completion is not None or z.keys() != _META | {'schritt','kennzahl','wert','anzahl'} or
                                z.get('kennzahl') != 'requests' or z['stufe'] != 'info' or type(z.get('wert')) is not int or z['wert'] < 0):
                            raise ValueError
                        net_completion = z
                    if z.get('schritt') == 'ffmpeg':
                        if z.get('kennzahl') != 'exit_code' or z.get('wert') != 0 or 'dauer_ms' not in z:
                            raise ValueError
                        report['ffmpeg']['erfolgreich'] += 1
                        report['ffmpeg']['dauer_ms'].append(z['dauer_ms'])
                    if z.get('kennzahl') in ('bestaetigte_dateien', 'kodierung_ausstehend'):
                        if z.get('ids') != [kurs] or type(z.get('wert')) is not int or z['wert'] < 0:
                            raise ValueError
                        field = 'bestaetigte_dateien' if z['kennzahl'] == 'bestaetigte_dateien' else 'ausstehende_dateien'
                        report[field].append({'ids': [kurs], 'anzahl': z['wert']})
                    if z.get('schritt') == 'kodierung_stand':
                        # Plan Medien-zweistufig §7.3: open jobs, unreported discards, service state.
                        if (z.get('kennzahl') != 'auftraege' or type(z.get('wert')) is not int or z['wert'] < 0
                                or z.get('vergleich') not in _SERVICE or type(z.get('anzahl')) is not int):
                            raise ValueError
                        states.append({'offen': z['wert'], 'verworfen': z['anzahl'], 'dienst': z['vergleich']})
                    if z.get('schritt') == 'lauf_ende':
                        if z.get('kennzahl') != 'exit_code' or type(z.get('wert')) is not int or z['wert'] not in (0,1,2,4):
                            raise ValueError
                        finish = z
                except (ValueError, TypeError, KeyError, OverflowError):
                    valid = False
    except (OSError, UnicodeError, ValueError):
        valid = False
    types = {b['typ'] for b in report['bereiche']}
    expected = {'panda': {'kursliste', 'kurs', 'bewertungen', 'ankuendigungen', 'termine_ics',
                          'termine_monatsansicht', 'termine_html', 'kodierung'},
                'paul': {'pruefungen', 'sitzungen', 'regeln'},
                'uni-web': {'tabelle', 'fristen', 'regeln'}}[quelle]
    if finish is not None:
        report['exit_code'] = finish['wert']
    if start is not None and finish is not None:
        duration = datetime.fromisoformat(finish['zeit'])-datetime.fromisoformat(start['zeit'])
        if duration.total_seconds() >= 0:
            report['wandzeit_ms'] = int(duration.total_seconds()*1000)
        else:
            valid = False
    if run is not None:
        report['lauf'] = run
    if quelle == 'panda':
        if len(states) == 1:
            report['kodierung'] = states[0]
        if len(states) != 1 or len(report['ausstehende_dateien']) != 1:
            error.add(ErrorCode.REPORT_INCOMPLETE.value)
    elif states or report['ausstehende_dateien']:
        error.add(ErrorCode.REPORT_INCOMPLETE.value)
    if not valid or start is None or finish is None or finish.get('anzahl') != len(report['bereiche']) or not expected <= types or (quelle == 'panda' and len(report['bestaetigte_dateien']) != 1):
        error.add(ErrorCode.REPORT_INCOMPLETE.value)
    if (net_completion is None or net_completion['wert'] != sum(report['requests'].values()) or
            net_completion['anzahl'] != report['abgelehnt'] or not _REQUIRED_RULES[quelle] <= report['requests'].keys()):
        error.add(ErrorCode.REPORT_INCOMPLETE.value)
    report['fehler'] = sorted(error)
    report['vollstaendig'] = (ErrorCode.REPORT_INCOMPLETE.value not in error and
        not error & {ErrorCode.SECRET_FILTERED.value, ErrorCode.LOG_FIELD_INADMISSIBLE.value, ErrorCode.LIBRARY_LOG.value} and
        report['abgelehnt'] == 0 and report.get('exit_code') == 0 and
        all(b['zustand'] == 'vollstaendig' for b in report['bereiche']))
    register = register or SecretRegister()
    if register.contains_structure(report):
        return {'vollstaendig': False, 'fehler': [ErrorCode.SECRET_FILTERED.value]}
    return report
