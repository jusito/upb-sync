#!/opt/venv/bin/python
"""Validate the Compose selection, then hand over to the unchanged domain CLI."""

import os
import sys

from upb_sync_core import env_checks
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister


def arguments(argv, env):
    """The same checks as `validate-env` (plan calendar-sync §3b) as a second line; ValueError without value."""
    if env_checks.failures(env, ('VIDEO_MAX_MIB', 'SYNC_UID', 'SYNC_GID')):
        raise ValueError
    if argv:
        return list(argv)
    if env_checks.failures(env, ('SYNC_SOURCE', 'PANDA_COURSE', 'SYNC_DRY_RUN')):
        raise ValueError
    source, course = env.get('SYNC_SOURCE', ''), env.get('PANDA_COURSE', '')
    return (['--source', source] if source else []) + (['--course', course] if course else []) + (
        ['--dry-run'] if env.get('SYNC_DRY_RUN', 'false') == 'true' else [])


# Old variable names from before the English contracts: recognized, never used (plan english-contracts
# §4.2, D77). A forgotten PANDA_QUELLE would otherwise turn a pilot into a run over all sources.
RENAMED_ENV = ('PANDA_QUELLE', 'PANDA_KURS')


def renamed_environment(env):
    return [name for name in RENAMED_ENV if env.get(name)]


def main(argv=None):
    renamed = renamed_environment(os.environ)
    if renamed:
        message = Log.only_stderr(SecretRegister(), strict=False)
        for name in renamed:
            message.event(level='error', step='check_env', error=ErrorCode.ENV_RENAMED, comparison=name.lower())
        return 4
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
