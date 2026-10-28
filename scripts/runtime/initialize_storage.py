#!/opt/venv/bin/python
"""Nur frische, leere Volume-Wurzeln vorbereiten; Bestandsinhalte nie anfassen."""

import argparse
import os
import re
import stat
import sys
from pathlib import Path

PFADE = tuple(Path('/srv/panda')/name for name in ('data', 'abgaben', 'logs', 'state'))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError


def _id(wert):
    if re.fullmatch(r'[1-9][0-9]*', wert) is None or int(wert) > 4294967294:
        raise ValueError
    return int(wert)


def initialisiere(pfad, uid, gid):
    info = pfad.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError
    if (info.st_uid, info.st_gid) == (uid, gid):
        if stat.S_IMODE(info.st_mode) != 0o750:
            raise ValueError
        return
    if (info.st_uid, info.st_gid) != (0, 0) or any(pfad.iterdir()):
        raise ValueError
    pfad.chmod(0o750)
    os.chown(pfad, uid, gid)


def main(argv=None):
    parser = _Parser(description='Frische Daten-Volumes für die nicht-root Runtime initialisieren.')
    parser.add_argument('--uid', type=_id, required=True)
    parser.add_argument('--gid', type=_id, required=True)
    try:
        a = parser.parse_args(argv)
        if not all(os.path.ismount(p) for p in PFADE):
            raise ValueError
        for pfad in PFADE:
            initialisiere(pfad, a.uid, a.gid)
        return 0
    except (OSError, ValueError):
        print('{"stufe":"fehler","fehler":"verzeichnis_nicht_beschreibbar","schritt":"initialisiere_speicher"}', file=sys.stderr)
        return 4


if __name__ == '__main__':
    raise SystemExit(main())
