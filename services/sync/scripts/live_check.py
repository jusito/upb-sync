#!/opt/venv/bin/python
"""Image entry point: one CLI source run or a pure evaluation of an existing log."""

import argparse
import json
import os
import re
import signal
import subprocess
from pathlib import Path

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.pilot_report import evaluate
from upb_sync_core.output.log import new_run_id


class _CallError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _CallError


def _course(val):
    if re.fullmatch(r'[1-9][0-9]*', val) is None:
        raise _CallError
    return int(val)


EPILOG = """\
Environment:
  SYNC_ROOT  root with logs/, which the source run writes (default: .)
  The source run (upb-sync-start) gets a fresh SYNC_RUN_ID; the report evaluates only its log.

Exit codes:
  0      source run and report complete
  1      error, or the report is incomplete
  4      invalid call, or the source run could not start
  other  exit code of the source run; 128 + signal number after SIGINT or SIGTERM
"""


def _parser():
    parser = _Parser(prog='upb-sync-live-check', allow_abbrev=False, epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description='Exactly one source run with a safe JSON report; live permission is needed separately.')
    parser.add_argument('--source', required=True, choices=('panda', 'paul', 'uni-web'))
    parser.add_argument('--course', type=_course, help='positive course ID; required for PANDA, not allowed otherwise')
    parser.add_argument('--dry-run', action='store_true', help='reading network run without changing the inventory')
    parser.add_argument('--report', type=Path, help='evaluate this existing JSONL log only, no network or secret')
    return parser


def _logs(root):
    directory = root/'logs'
    if directory.is_symlink() or not directory.is_dir():
        return set()
    return {p for p in directory.iterdir() if p.is_file() and not p.is_symlink() and
            re.fullmatch(r'[0-9]{8}T[0-9]{6}Z(?:-[0-9]+)?\.log', p.name)}


def _source_run(arguments, root, run):
    command = ['upb-sync-start', '--source', arguments.source]
    if arguments.course is not None:
        command.extend(['--course', str(arguments.course)])
    if arguments.dry_run:
        command.append('--dry-run')
    # Handlers are installed before the start: even a signal during Popen stays with our own child.
    received, process = [], None
    def forward(number, frame):
        received.append(number)
        if process is not None:
            process.send_signal(number)
    old_items = {s: signal.signal(s, forward) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        if received:
            return 128+received[0]
        # External output is not an evidence channel: never capture or pass it on.
        with subprocess.Popen(command, cwd=root, env={**os.environ, 'SYNC_RUN_ID': run},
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
        if (a.source == 'panda') != (a.course is not None) or (a.report is not None and a.dry_run):
            raise _CallError
    except (_CallError, ValueError):
        print(json.dumps({'complete': False, 'errors': [ErrorCode.INVALID_CALL.value]}))
        return 4
    except SystemExit as finish:
        return finish.code
    try:
        if a.report is not None:
            report = evaluate(a.report, source=a.source, course=a.course)
            code = 0 if report['complete'] else 1
        else:
            root = Path(os.environ.get("SYNC_ROOT", ".")).absolute()
            before = _logs(root)
            run = new_run_id()
            code = _source_run(a, root, run)
            try:
                new = _logs(root)-before
            except OSError:
                # Missing evidence must not replace an error/signal status already received.
                new = set()
            report = evaluate(next(iter(new)) if len(new)==1 else None, source=a.source, course=a.course, run=run)
            if report.get('exit_code') != code:
                report['complete'] = False
                report['errors'] = sorted(set(report['errors']) | {ErrorCode.REPORT_INCOMPLETE.value})
            # The error/signal status of the source run is kept. Missing evidence cannot confirm success.
            if code == 0 and not report['complete']:
                code = 1
        print(json.dumps(report, ensure_ascii=True, allow_nan=False))
        return code
    except Exception:
        print(json.dumps({'complete': False, 'errors': [ErrorCode.INTERNAL_ERROR.value]}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
