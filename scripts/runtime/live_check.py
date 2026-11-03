#!/opt/venv/bin/python
"""Image-Einstieg: ein CLI-Quelllauf oder reine Auswertung eines vorhandenen Logs."""

import argparse
import json
import os
import re
import signal
import subprocess
from pathlib import Path

from panda_sync.output.errors import ErrorCode
from panda_sync.output.pilot_report import evaluate
from panda_sync.output.log import new_run_id


class _CallError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _CallError


def _course(val):
    if re.fullmatch(r'[1-9][0-9]*', val) is None:
        raise _CallError
    return int(val)


def _parser():
    parser = _Parser(prog='panda-live-check', allow_abbrev=False,
        description='Genau ein Quelllauf mit sicherem JSON-Bericht; Liveberechtigung separat erforderlich.')
    parser.add_argument('--quelle', required=True, choices=('panda', 'paul', 'uni-web'))
    parser.add_argument('--kurs', type=_course, help='positive Kurs-ID; für PANDA erforderlich, sonst unzulässig')
    parser.add_argument('--dry-run', action='store_true', help='lesender Netzlauf ohne Bestandsänderung')
    parser.add_argument('--bericht', type=Path, help='nur dieses vorhandene JSONL-Log auswerten, kein Netz/Secret')
    return parser


def _logs(root):
    directory = root/'logs'
    if directory.is_symlink() or not directory.is_dir():
        return set()
    return {p for p in directory.iterdir() if p.is_file() and not p.is_symlink() and
            re.fullmatch(r'[0-9]{8}T[0-9]{6}Z(?:-[0-9]+)?\.log', p.name)}


def _source_run(arguments, root, run):
    command = ['panda-start', '--quelle', arguments.quelle]
    if arguments.kurs is not None:
        command.extend(['--kurs', str(arguments.kurs)])
    if arguments.dry_run:
        command.append('--dry-run')
    # Handler stehen vor dem Start: auch ein Signal während Popen bleibt beim eigenen Kind.
    received, process = [], None
    def forward(number, frame):
        received.append(number)
        if process is not None:
            process.send_signal(number)
    old_items = {s: signal.signal(s, forward) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        if received:
            return 128+received[0]
        # Externe Ausgabe ist kein Belegkanal: niemals mitschneiden oder weiterreichen.
        with subprocess.Popen(command, cwd=root, env={**os.environ, 'PANDA_LAUF_ID': run},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            if received:
                process.send_signal(received[0])
            code = process.wait()
    finally:
        for s, handler in old_items.items():
            signal.signal(s, handler)
    if received:
        return 128+received[0]
    return code if code >= 0 else 128-code


def main(argv=None):
    try:
        a = _parser().parse_args(argv)
        if (a.quelle == 'panda') != (a.kurs is not None) or (a.bericht is not None and a.dry_run):
            raise _CallError
    except (_CallError, ValueError):
        print(json.dumps({'vollstaendig': False, 'fehler': [ErrorCode.INVALID_CALL.value]}))
        return 4
    except SystemExit as finish:
        return finish.code
    try:
        if a.bericht is not None:
            report = evaluate(a.bericht, quelle=a.quelle, kurs=a.kurs)
            code = 0 if report['vollstaendig'] else 1
        else:
            root = Path(os.environ.get("PANDA_ROOT", ".")).absolute()
            before = _logs(root)
            run = new_run_id()
            code = _source_run(a, root, run)
            try:
                new = _logs(root)-before
            except OSError:
                # Fehlender Nachweis darf den bereits erhaltenen Fehler-/Signalstatus nicht ersetzen.
                new = set()
            report = evaluate(next(iter(new)) if len(new)==1 else None, quelle=a.quelle, kurs=a.kurs, run=run)
            if report.get('exit_code') != code:
                report['vollstaendig'] = False
                report['fehler'] = sorted(set(report['fehler']) | {ErrorCode.REPORT_INCOMPLETE.value})
            # Fehler-/Signalstatus des Quelllaufs bleibt erhalten. Fehlender Beleg kann Erfolg nicht bestätigen.
            if code == 0 and not report['vollstaendig']:
                code = 1
        print(json.dumps(report, ensure_ascii=True, allow_nan=False))
        return code
    except Exception:
        print(json.dumps({'vollstaendig': False, 'fehler': [ErrorCode.INTERNAL_ERROR.value]}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
