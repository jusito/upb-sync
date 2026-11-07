#!/opt/venv/bin/python
"""Prepare only fresh, empty volume roots; never touch existing contents."""

import argparse
import os
import re
import stat
import sys
from pathlib import Path

from upb_sync_core.output.log import install_guards

DESCRIPTION = 'Initialize fresh, empty data volumes for the non-root runtime.'
EPILOG = '''\
Environment:
  none; the volume roots data, logs and state below /srv/upb-sync are fixed.

Exit codes:
  0  every root is prepared or already belongs to the runtime with mode 0750
  4  invalid call, a root is not a mount point, not empty, or has a foreign owner or mode
'''
PATHS = tuple(Path('/srv/upb-sync')/name for name in ('data', 'logs', 'state'))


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
    install_guards()  # plan operator-config §6.3 (D176); no console file (§6.2)
    parser = _Parser(description=DESCRIPTION, epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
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
        print('{"level":"error","error":"directory_not_writable","step":"initialize_storage"}', file=sys.stderr)
        return 4


if __name__ == '__main__':
    raise SystemExit(main())
