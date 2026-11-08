"""CS19 (plan calendar-sync §3a; D114): no value from the environment appears in any output of any entry point.

Every variable of plan §3b gets an unmistakable synthetic value where it is freely choosable (hosts, paths,
user names, both passwords). Each entry point runs as a subprocess; logs/, state/, data/, stdout
and stderr are scanned for the values raw, Base64, hex and URL-encoded (helpers.secret_scan).
"""

import os
import secrets
import signal
import subprocess
import sys
import time

import pytest

from helpers.paths import SYNC_SCRIPTS, TESTS
from helpers.secret_scan import Scanner, _hit, _variants

TOKEN = secrets.token_hex(5)
VALUES = {
    "IMT_USER": f"synthetic-imt-user-{TOKEN}",
    "IMT_PASS": f'Synthetic"imt$pass\\{TOKEN} #ü',
    "DAV_SERVER": f"https://dav-{TOKEN}.example.org/synthetic-path-{TOKEN}/",
    "DAV_USER": f"synthetic-dav-user-{TOKEN}",
    "DAV_PASSWORD": f"Synthetic'dav=word {TOKEN}",
}
# Only the freely choosable parts count as findings; fixed words such as "https" or "panda" are no value.
FINDINGS = [VALUES["IMT_USER"], VALUES["IMT_PASS"], f"dav-{TOKEN}.example.org", f"synthetic-path-{TOKEN}",
            VALUES["DAV_USER"], VALUES["DAV_PASSWORD"], TOKEN, "kw,non-kw"]  # CT14: the selection as written
ENVIRONMENT = {**VALUES, "SYNC_SOURCE": "panda", "PANDA_COURSE": "",
               "SYNC_SEMESTERS": "2", "SYNC_EXTRA_COURSES": "12,345", "SYNC_FACULTIES": "kw,non-kw",
               "VIDEO_PRESET": "veryslow", "VIDEO_THREADS": "auto",
               "SYNC_UID": "1000", "SYNC_GID": "1000"}
VARIANTS = set().union(*(_variants(v) for v in FINDINGS))


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "root"
    for name in ("data", "logs", "state", "config"):
        (root / name).mkdir(parents=True)
    return root


def _run(root, code, extra=None, *, args=(), stop_after=None):
    env = {**os.environ, **ENVIRONMENT, "SYNC_ROOT": str(root), **(extra or {})}
    command = [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(TESTS)!r}); {code}", *args]
    with Scanner(root, VARIANTS) as scanner:
        process = subprocess.Popen(command, env=env, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if stop_after is not None:
            time.sleep(stop_after)
            process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=120)
    assert not _hit(out, VARIANTS) and not _hit(err, VARIANTS)
    assert scanner.match == []
    return process.returncode, out, err


def test_validate_env_valid_and_invalid(root):
    code, _, err = _run(root, "from upb_sync_util.validate_env import main; sys.exit(main())")
    assert code == 0 and b"OK DAV_SERVER" in err
    code, _, err = _run(root, "from upb_sync_util.validate_env import main; sys.exit(main())",
                        {"DAV_SERVER": VALUES["DAV_SERVER"].replace("https", "http"), "IMT_PASS": ""})
    assert code == 4 and b"ERROR DAV_SERVER" in err and b"ERROR IMT_PASS" in err


def test_start_adapter_and_sync_against_the_mock_then_the_report(root, testserver):
    """upb-sync-start → upb-sync with `SYNC_CREDENTIALS_FORMAT=env` against the local server; then the live check
    evaluates that log (--report)."""
    code = ("import importlib.util; from helpers.testserver import RedirectingTransport; "
            "from upb_sync_core.net import transport; from upb_sync import cli; import os; "
            f"spec = importlib.util.spec_from_file_location('start_sync', {str(SYNC_SCRIPTS / 'start_sync.py')!r}); "
            "start = importlib.util.module_from_spec(spec); spec.loader.exec_module(start); "
            "original = transport.Transport.__init__; port = int(os.environ['TESTSERVER_PORT']); "
            "transport.Transport.__init__ = lambda self, base=None: original(self, RedirectingTransport(port)); "
            "sys.exit(cli.main(start.arguments([], os.environ)))")
    returncode, _, _ = _run(root, code, {"SYNC_CREDENTIALS_FORMAT": "env", "TESTSERVER_PORT": str(testserver.port)})
    assert returncode == 1
    assert any(r.host == "panda.uni-paderborn.de" for r in testserver.requests)  # the run reached the login
    (log,) = (root / "logs").glob("*.log")
    report = (f"import importlib.util; spec = importlib.util.spec_from_file_location('live_check', "
              f"{str(SYNC_SCRIPTS / 'live_check.py')!r}); m = importlib.util.module_from_spec(spec); "
              "spec.loader.exec_module(m); sys.exit(m.main())")
    returncode, out, _ = _run(root, report, args=("--source", "panda", "--course", "980011", "--report", str(log)))
    assert returncode == 1 and out


def test_encoding_service_until_sigterm(root):
    code, _, _ = _run(root, "from upb_sync_encode_videos.encoding_service import main; sys.exit(main([]))",
                      stop_after=2)
    assert code == 0
    assert [p.name.startswith("encoding-") for p in (root / "logs").glob("*.log")] == [True]


def test_initialize_storage(root):
    code, _, err = _run(root, "from upb_sync_util.initialize_storage import main; sys.exit(main())",
                        args=("--uid", "1000", "--gid", "1000"))
    assert code == 4 and err


def test_calendar_service_against_the_dav_mock(root):
    """The calendar service with every value of the environment set (D114); only DAV_* concern it."""
    from helpers.dav_mock import DavMock
    mock = DavMock(user=VALUES["DAV_USER"], secret=VALUES["DAV_PASSWORD"])
    server = mock.serve()
    (root / "state" / "state.json").write_text('{"version": 2, "runs": []}', encoding="utf-8")
    code = ("from helpers.testserver import RedirectingTransport; from upb_sync_calendar_sync import service; "
            "import os; sys.exit(service.main([], transport=RedirectingTransport(int(os.environ['MOCK_PORT']))))")
    try:
        returncode, _, _ = _run(root, code, {"MOCK_PORT": str(server.port)}, stop_after=3)
    finally:
        server.stop()
    assert returncode == 0
    assert any(r.method == "MKCALENDAR" for r in mock.requests)  # the service reached the mock


def test_scheduler_with_the_real_start_adapter_sch11(root, testserver, tmp_path):
    """SCH11 (plan scheduler §4.8): the scheduler starts upb-sync-start → upb-sync against the local server and plans
    the next slot; no value in any output, log, console file or state (also sync-scheduler.json)."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "upb-sync-start").write_text(
        f"#!{sys.executable}\nimport importlib.util, os, sys\nsys.path.insert(0, {str(TESTS)!r})\n"
        "from helpers.testserver import RedirectingTransport\nfrom upb_sync_core.net import transport\n"
        "original = transport.Transport.__init__\nport = int(os.environ['TESTSERVER_PORT'])\n"
        "transport.Transport.__init__ = lambda self, base=None: original(self, RedirectingTransport(port))\n"
        f"spec = importlib.util.spec_from_file_location('start_sync', {str(SYNC_SCRIPTS / 'start_sync.py')!r})\n"
        "start = importlib.util.module_from_spec(spec); spec.loader.exec_module(start)\n"
        "from upb_sync import cli\nsys.exit(cli.main(start.arguments([], os.environ)))\n")
    (bin_ / "upb-sync-start").chmod(0o755)
    returncode, _, err = _run(root, "from upb_sync.scheduler import main; sys.exit(main())",
                              {"SYNC_CREDENTIALS_FORMAT": "env", "TESTSERVER_PORT": str(testserver.port),
                               "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}, stop_after=8)
    assert returncode == 0
    assert b"step=sync_run_end" in err and b"step=scheduler_stop" in err
    assert any(r.host == "panda.uni-paderborn.de" for r in testserver.requests)  # the child reached the login
    assert (root / "state" / "sync-scheduler.json").exists()
