#!/opt/venv/bin/python
"""Image-Einstieg: ein CLI-Quelllauf oder reine Auswertung eines vorhandenen Logs."""

import argparse
import json
import os
import re
import signal
import subprocess
from pathlib import Path

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.pilotbericht import auswerten
from panda_sync.ausgabe.log import neue_lauf_id


class _AufrufFehler(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _AufrufFehler


def _kurs(wert):
    if re.fullmatch(r'[1-9][0-9]*', wert) is None:
        raise _AufrufFehler
    return int(wert)


def _parser():
    parser = _Parser(prog='panda-live-check', allow_abbrev=False,
        description='Genau ein Quelllauf mit sicherem JSON-Bericht; Liveberechtigung separat erforderlich.')
    parser.add_argument('--quelle', required=True, choices=('panda', 'paul', 'uni-web'))
    parser.add_argument('--kurs', type=_kurs, help='positive Kurs-ID; für PANDA erforderlich, sonst unzulässig')
    parser.add_argument('--dry-run', action='store_true', help='lesender Netzlauf ohne Bestandsänderung')
    parser.add_argument('--bericht', type=Path, help='nur dieses vorhandene JSONL-Log auswerten, kein Netz/Secret')
    return parser


def _logs(wurzel):
    verzeichnis = wurzel/'logs'
    if verzeichnis.is_symlink() or not verzeichnis.is_dir():
        return set()
    return {p for p in verzeichnis.iterdir() if p.is_file() and not p.is_symlink() and
            re.fullmatch(r'[0-9]{8}T[0-9]{6}Z(?:-[0-9]+)?\.log', p.name)}


def _quelllauf(argumente, wurzel, lauf):
    befehl = ['panda-start', '--quelle', argumente.quelle]
    if argumente.kurs is not None:
        befehl.extend(['--kurs', str(argumente.kurs)])
    if argumente.dry_run:
        befehl.append('--dry-run')
    # Handler stehen vor dem Start: auch ein Signal während Popen bleibt beim eigenen Kind.
    empfangen, prozess = [], None
    def weiterleiten(nummer, frame):
        empfangen.append(nummer)
        if prozess is not None:
            prozess.send_signal(nummer)
    alte = {s: signal.signal(s, weiterleiten) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        if empfangen:
            return 128+empfangen[0]
        # Externe Ausgabe ist kein Belegkanal: niemals mitschneiden oder weiterreichen.
        with subprocess.Popen(befehl, cwd=wurzel, env={**os.environ, 'PANDA_LAUF_ID': lauf},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as prozess:
            if empfangen:
                prozess.send_signal(empfangen[0])
            code = prozess.wait()
    finally:
        for s, handler in alte.items():
            signal.signal(s, handler)
    if empfangen:
        return 128+empfangen[0]
    return code if code >= 0 else 128-code


def main(argv=None):
    try:
        a = _parser().parse_args(argv)
        if (a.quelle == 'panda') != (a.kurs is not None) or (a.bericht is not None and a.dry_run):
            raise _AufrufFehler
    except (_AufrufFehler, ValueError):
        print(json.dumps({'vollstaendig': False, 'fehler': [Fehler.UNGUELTIGER_AUFRUF.value]}))
        return 4
    except SystemExit as ende:
        return ende.code
    try:
        if a.bericht is not None:
            bericht = auswerten(a.bericht, quelle=a.quelle, kurs=a.kurs)
            code = 0 if bericht['vollstaendig'] else 1
        else:
            wurzel = Path(os.environ.get("PANDA_ROOT", ".")).absolute()
            vorher = _logs(wurzel)
            lauf = neue_lauf_id()
            code = _quelllauf(a, wurzel, lauf)
            try:
                neu = _logs(wurzel)-vorher
            except OSError:
                # Fehlender Nachweis darf den bereits erhaltenen Fehler-/Signalstatus nicht ersetzen.
                neu = set()
            bericht = auswerten(next(iter(neu)) if len(neu)==1 else None, quelle=a.quelle, kurs=a.kurs, lauf=lauf)
            if bericht.get('exit_code') != code:
                bericht['vollstaendig'] = False
                bericht['fehler'] = sorted(set(bericht['fehler']) | {Fehler.BERICHT_UNVOLLSTAENDIG.value})
            # Fehler-/Signalstatus des Quelllaufs bleibt erhalten. Fehlender Beleg kann Erfolg nicht bestätigen.
            if code == 0 and not bericht['vollstaendig']:
                code = 1
        print(json.dumps(bericht, ensure_ascii=True, allow_nan=False))
        return code
    except Exception:
        print(json.dumps({'vollstaendig': False, 'fehler': [Fehler.INTERNER_FEHLER.value]}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
