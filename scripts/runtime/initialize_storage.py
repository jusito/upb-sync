#!/opt/venv/bin/python
"""Nur frische, leere Volume-Wurzeln vorbereiten; Bestandsinhalte nie anfassen."""

import argparse
import os
import re
import stat
import sys
from pathlib import Path

PATHS = tuple(Path('/srv/panda')/name for name in ('data', 'abgaben', 'logs', 'state'))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError


def _id(val):
    if re.fullmatch(r'[1-9][0-9]*', val) is None or int(val) > 4294967294:
        raise ValueError
    return int(val)


def initialize(path, uid, gid):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError
    if (info.st_uid, info.st_gid) == (uid, gid):
        if stat.S_IMODE(info.st_mode) != 0o750:
            raise ValueError
        return
    if (info.st_uid, info.st_gid) != (0, 0) or any(path.iterdir()):
        raise ValueError
    path.chmod(0o750)
    os.chown(path, uid, gid)


def main(argv=None):
    parser = _Parser(description='Frische Daten-Volumes für die nicht-root Runtime initialisieren.')
    parser.add_argument('--uid', type=_id, required=True)
    parser.add_argument('--gid', type=_id, required=True)
    try:
        a = parser.parse_args(argv)
        if not all(os.path.ismount(p) for p in PATHS):
            raise ValueError
        for path in PATHS:
            initialize(path, a.uid, a.gid)
        return 0
    except (OSError, ValueError):
        print('{"stufe":"fehler","fehler":"verzeichnis_nicht_beschreibbar","schritt":"initialisiere_speicher"}', file=sys.stderr)
        return 4


if __name__ == '__main__':
    raise SystemExit(main())
