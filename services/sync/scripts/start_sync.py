#!/opt/venv/bin/python
"""Validate the Compose selection, then hand over to the unchanged domain CLI."""

import os
import sys

from upb_sync_core import env_checks
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output import console
from upb_sync_core.output.log import Log, install_guards
from upb_sync_core.secret.register import SecretRegister


def arguments(argv, env):
    """The same checks as `validate-env` (plan calendar-sync §3b) as a second line; ValueError without value."""
    if env_checks.failures(env, ('SYNC_UID', 'SYNC_GID', 'SYNC_SEMESTERS', 'SYNC_EXTRA_COURSES', 'SYNC_FACULTIES')):
        raise ValueError
    if argv:
        return list(argv)
    if env_checks.failures(env, ('SYNC_SOURCE', 'PANDA_COURSE')):
        raise ValueError
    source, course = env.get('SYNC_SOURCE', ''), env.get('PANDA_COURSE', '')
    return (['--source', source] if source else []) + (['--course', course] if course else [])


def main(argv=None):
    install_guards()  # plan operator-config §6.3: every channel checked from the first line (D176)
    console.install("sync")  # plan operator-config §6.2: the checked lines also in logs/sync/
    try:
        args = arguments(sys.argv[1:] if argv is None else argv, os.environ)
    except ValueError:
        Log.only_stderr(SecretRegister(), strict=False).event(level='error', error=ErrorCode.INVALID_CALL)
        return 4
    try:
        os.execvp('upb-sync', ['upb-sync', *args])
    except OSError:
        Log.only_stderr(SecretRegister(), strict=False).event(level='error', error=ErrorCode.INTERNAL_ERROR)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
