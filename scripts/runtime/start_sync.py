#!/opt/venv/bin/python
"""Validate the Compose selection, then hand over to the unchanged domain CLI."""

import os
import re
import sys

from panda_sync.output.errors import ErrorCode
from panda_sync.output.log import Log
from panda_sync.secret.register import SecretRegister


def arguments(argv, env):
    store = env.get('PANDA_VIDEO_MAX_MIB', '2048')
    if re.fullmatch(r'[1-9][0-9]*', store) is None:
        raise ValueError
    int(store)
    for name in ('SYNC_UID', 'SYNC_GID'):
        val = env.get(name, '1000')
        if re.fullmatch(r'[1-9][0-9]*', val) is None or int(val) > 4294967294:
            raise ValueError
    if argv:
        return list(argv)
    quelle, kurs = env.get('PANDA_QUELLE', ''), env.get('PANDA_KURS', '')
    dry = env.get('PANDA_DRY_RUN', 'false')
    if quelle not in ('', 'panda', 'paul', 'uni-web') or dry not in ('true', 'false'):
        raise ValueError
    if kurs and (quelle != 'panda' or re.fullmatch(r'[1-9][0-9]*', kurs) is None):
        raise ValueError
    return (['--quelle', quelle] if quelle else []) + (['--kurs', kurs] if kurs else []) + (
        ['--dry-run'] if dry == 'true' else [])


def main(argv=None):
    try:
        args = arguments(sys.argv[1:] if argv is None else argv, os.environ)
    except ValueError:
        Log.only_stderr(SecretRegister(), strict=False).event(stufe='fehler', fehler=ErrorCode.INVALID_CALL)
        return 4
    try:
        os.execvp('panda-sync', ['panda-sync', *args])
    except OSError:
        Log.only_stderr(SecretRegister(), strict=False).event(stufe='fehler', fehler=ErrorCode.INTERNAL_ERROR)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
