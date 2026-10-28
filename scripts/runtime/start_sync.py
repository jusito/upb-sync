#!/opt/venv/bin/python
"""Compose-Auswahl validieren, dann die unveränderte fachliche CLI übernehmen."""

import os
import re
import sys

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister


def argumente(argv, env):
    speicher = env.get('PANDA_VIDEO_MAX_MIB', '2048')
    if re.fullmatch(r'[1-9][0-9]*', speicher) is None:
        raise ValueError
    int(speicher)
    for name in ('SYNC_UID', 'SYNC_GID'):
        wert = env.get(name, '1000')
        if re.fullmatch(r'[1-9][0-9]*', wert) is None or int(wert) > 4294967294:
            raise ValueError
    if argv:
        return list(argv)
    quelle, kurs = env.get('PANDA_QUELLE', ''), env.get('PANDA_KURS', '')
    trocken = env.get('PANDA_DRY_RUN', 'false')
    if quelle not in ('', 'panda', 'paul', 'uni-web') or trocken not in ('true', 'false'):
        raise ValueError
    if kurs and (quelle != 'panda' or re.fullmatch(r'[1-9][0-9]*', kurs) is None):
        raise ValueError
    return (['--quelle', quelle] if quelle else []) + (['--kurs', kurs] if kurs else []) + (
        ['--dry-run'] if trocken == 'true' else [])


def main(argv=None):
    try:
        args = argumente(sys.argv[1:] if argv is None else argv, os.environ)
    except ValueError:
        Log.nur_stderr(SecretRegister(), streng=False).ereignis(stufe='fehler', fehler=Fehler.UNGUELTIGER_AUFRUF)
        return 4
    try:
        os.execvp('panda-sync', ['panda-sync', *args])
    except OSError:
        Log.nur_stderr(SecretRegister(), streng=False).ereignis(stufe='fehler', fehler=Fehler.INTERNER_FEHLER)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
