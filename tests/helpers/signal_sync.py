"""The real `upb-sync` CLI as a subprocess against the local test server (plan ops-diagnostics OD17).

Run as a script with the project interpreter. Every source of the CLI is replaced by one source that loads
the P7 test file through the productive client, redirected to 127.0.0.1:<SIGNAL_TEST_PORT>; any other
connection fails. Optional test points, each announced by a file under SYNC_ROOT:
SIGNAL_TEST_MARK_WAIT=1 writes `waiting` before each wait for the storage lock;
SIGNAL_TEST_HOLD_RECORD=1 writes `recording` inside `record_run` and continues once `go` exists;
SIGNAL_TEST_HOLD_DELETION=1 writes `deleting` at the start of the deletion phase, continues once `go` exists and writes
`deletion_done` after it (plan deletion DEL20); SIGNAL_TEST_MARK_DELETION=1 writes `deletion_called` when it starts.
"""

import os
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, os.environ["SIGNAL_TEST_PATH"])  # tests/, for the helpers

from helpers.policy_cases import P7_URL, base  # noqa: E402
from helpers.testserver import RedirectingTransport  # noqa: E402
from upb_sync import cli  # noqa: E402
from upb_sync.media import Kind, MediaLink, process  # noqa: E402
from upb_sync_core.net.transport import Transport  # noqa: E402
from upb_sync_core.run import Area, AreaStatus  # noqa: E402
from upb_sync_core.storage import lock, state  # noqa: E402

ROOT = Path(os.environ["SYNC_ROOT"])
_connect = socket.socket.connect


def _local_only(self, address):
    if isinstance(address, tuple) and address and address[0] != "127.0.0.1":
        raise RuntimeError("network block: 127.0.0.1 only")
    return _connect(self, address)


socket.socket.connect = _local_only


def _source(name):
    class P7Source:
        needs_credentials = False

        def __init__(self, *, course=None, semesters=1, extra=frozenset()):
            self.name = name

        def sync(self, environment):
            base(environment.context)
            r = process([MediaLink(Kind.FILE, P7_URL, 1, environment.storage.root / "data/kurs")], environment)
            return [Area(name, AreaStatus.COMPLETE if r.complete else AreaStatus.INCOMPLETE)]

    return P7Source


cli.SOURCES = {name: _source(name) for name in cli.SOURCES}
cli.Transport = lambda: Transport(RedirectingTransport(int(os.environ["SIGNAL_TEST_PORT"])))

if os.environ.get("SIGNAL_TEST_MARK_WAIT"):
    _sleep = lock._sleep

    def _marked(seconds):
        (ROOT / "waiting").touch()
        _sleep(seconds)

    lock._sleep = _marked

if os.environ.get("SIGNAL_TEST_HOLD_RECORD"):
    _record = state.record_run

    def _held(*args, **kwargs):
        (ROOT / "recording").touch()
        while not (ROOT / "go").exists():
            time.sleep(0.01)
        return _record(*args, **kwargs)

    state.record_run = _held

if os.environ.get("SIGNAL_TEST_HOLD_DELETION") or os.environ.get("SIGNAL_TEST_MARK_DELETION"):
    _deletion = cli.deletion.run

    def _phase(*args, **kwargs):
        (ROOT / "deletion_called").touch()
        if os.environ.get("SIGNAL_TEST_HOLD_DELETION"):
            (ROOT / "deleting").touch()
            while not (ROOT / "go").exists():
                time.sleep(0.01)
        result = _deletion(*args, **kwargs)
        (ROOT / "deletion_done").touch()
        return result

    cli.deletion.run = _phase

sys.exit(cli.main())
