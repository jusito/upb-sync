#!/opt/venv/bin/python
"""Validate the Compose selection, then hand over to the unchanged domain CLI."""

import os
import re
import sys

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister


def arguments(argv, env):
    store = env.get('VIDEO_MAX_MIB', '2048')
    if re.fullmatch(r'[1-9][0-9]*', store) is None:
        raise ValueError
    int(store)
    for name in ('SYNC_UID', 'SYNC_GID'):
        val = env.get(name, '1000')
        if re.fullmatch(r'[1-9][0-9]*', val) is None or int(val) > 4294967294:
            raise ValueError
    if argv:
        return list(argv)
    source, course = env.get('SYNC_SOURCE', ''), env.get('PANDA_COURSE', '')
    dry = env.get('SYNC_DRY_RUN', 'false')
    if source not in ('', 'panda', 'paul', 'uni-web') or dry not in ('true', 'false'):
        raise ValueError
    if course and (source != 'panda' or re.fullmatch(r'[1-9][0-9]*', course) is None):
        raise ValueError
    return (['--source', source] if source else []) + (['--course', course] if course else []) + (
        ['--dry-run'] if dry == 'true' else [])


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
