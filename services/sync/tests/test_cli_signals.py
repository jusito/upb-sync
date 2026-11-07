"""OD17: a sync stopped by SIGTERM or SIGINT ends with a logged exit code (D72, plan ops-diagnostics §4.6).

Every test starts the real CLI as a subprocess (`helpers/signal_sync.py`) against the local test server.
"""

import json
import os
import signal
import subprocess
import sys
import time
from urllib.parse import urlsplit

import pytest

from helpers.policy_cases import P7_URL
from helpers.testserver import Route
from helpers.paths import SYNC_SCRIPTS, TESTS
from upb_sync_core.storage import lock

DRIVER = TESTS / "helpers/signal_sync.py"
BODY = b"neue fassung " * 20000
OLD = b"alte fassung"
NAMES = {signal.SIGTERM: "sigterm", signal.SIGINT: "sigint"}


@pytest.fixture
def root(tmp_path):
    for name in ("data", "logs", "state", "config"):
        (tmp_path / name).mkdir()
    (tmp_path / "data/kurs").mkdir()
    (tmp_path / "data/kurs/Blatt 1.pdf").write_bytes(OLD)
    return tmp_path


def _route(testserver, *, slow):
    u = urlsplit(P7_URL)
    testserver.routes[("GET", u.hostname, u.path)] = Route(
        200, {"Content-Type": "application/pdf", "ETag": '"v2"'}, BODY, pause_after=65536 if slow else None)


def _env(root, testserver, **extra):
    return {**os.environ, "SYNC_ROOT": str(root), "SIGNAL_TEST_PATH": str(TESTS),
            "SIGNAL_TEST_PORT": str(testserver.port), "PYTHONDONTWRITEBYTECODE": "1", **extra}


def _start(command, root, testserver, **extra):
    return subprocess.Popen(command, cwd=root, env=_env(root, testserver, **extra),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def _sync(*args):
    return [sys.executable, str(DRIVER), "--source", "uni-web", *args]


def _wait_for(check, seconds=20):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "Zeitlimit"
        time.sleep(0.01)


def _log(root):
    (file,) = (root / "logs").glob("*.log")
    return [json.loads(z) for z in file.read_text(encoding="utf-8").splitlines()]


def _runs(root):
    path = root / "state/state.json"
    return json.loads(path.read_text())["runs"] if path.exists() else None


def _assert_clean(root):
    assert not [p for d in ("data", "state") for p in (root / d).rglob(".tmp-*")]
    assert (root / "data/kurs/Blatt 1.pdf").read_bytes() == OLD
    if (root / "state/state.json").exists():
        json.loads((root / "state/state.json").read_text())


def _aborted(root, number):
    lines = _log(root)
    assert [z["step"] for z in lines if z.get("step") == "run_end"] == ["run_end"]
    aborted, end = lines[-2], lines[-1]
    assert (aborted["level"], aborted["error"], aborted["comparison"]) == ("warning", "run_aborted", NAMES[number])
    assert (end["step"], end["metric"], end["value"]) == ("run_end", "exit_code", 128 + number)
    assert sum(z.get("error") == "run_aborted" for z in lines) == 1


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_signal_during_a_slow_p7_body(root, testserver, number):
    _route(testserver, slow=True)
    process = _start(_sync(), root, testserver)
    assert testserver.paused.wait(20)
    time.sleep(0.2)  # the client is blocked in the body
    process.send_signal(number)
    out, err = process.communicate(timeout=20)
    assert process.returncode == 128 + number and out == ""
    _aborted(root, number)
    assert f"error=run_aborted comparison={NAMES[number]}" in err
    _assert_clean(root)
    assert not _runs(root)  # no run recorded
    # The lock is free: a second sync starts at once and loads the file.
    _route(testserver, slow=False)
    begin = time.monotonic()
    again = subprocess.run(_sync(), cwd=root, env=_env(root, testserver), capture_output=True, text=True,
                           timeout=60)
    assert again.returncode == 0 and time.monotonic() - begin < 30
    assert (root / "data/kurs/Blatt 1.pdf").read_bytes() == BODY
    assert [r["exit_code"] for r in _runs(root)] == [0]


def test_second_signal_while_ending_is_ignored(root, testserver):
    _route(testserver, slow=True)
    process = _start(_sync(), root, testserver)
    assert testserver.paused.wait(20)
    time.sleep(0.2)
    process.send_signal(signal.SIGTERM)
    time.sleep(0.05)
    process.send_signal(signal.SIGINT)
    process.communicate(timeout=20)
    assert process.returncode == 143
    _aborted(root, signal.SIGTERM)
    _assert_clean(root)


def test_signal_while_waiting_for_the_storage_lock(root, testserver):
    _route(testserver, slow=False)
    held = lock.take(root)
    try:
        process = _start(_sync(), root, testserver, SIGNAL_TEST_MARK_WAIT="1")
        _wait_for((root / "waiting").exists)
        process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=20)
    finally:
        held.release()
    assert process.returncode == 143 and out == ""
    assert err.splitlines() == ["[upb-sync][WARN] error=run_aborted comparison=sigterm"]
    assert len(testserver.requests) == 0
    # OC14 (plan operator-config §6.2): no run log, but the console file with the same line
    from helpers.console_lines import console_lines
    assert [p.name for p in (root / "logs").iterdir()] == ["sync"] and console_lines(root, "sync") == err.splitlines()


def test_signal_in_the_end_section_keeps_the_regular_end(root, testserver):
    _route(testserver, slow=False)
    process = _start(_sync(), root, testserver, SIGNAL_TEST_HOLD_RECORD="1")
    _wait_for((root / "recording").exists)
    process.send_signal(signal.SIGTERM)
    time.sleep(0.2)
    (root / "go").touch()
    process.communicate(timeout=20)
    assert process.returncode == 0
    lines = _log(root)
    assert [z for z in lines if z.get("step") == "run_end"] == [lines[-1]] and lines[-1]["value"] == 0
    assert not any(z.get("error") == "run_aborted" for z in lines)
    assert [r["exit_code"] for r in _runs(root)] == [0]


# DEL20 (plan deletion §3.1, D280): a signal before the deletion phase ends the run without deleting; from its
# start on, signals are ignored like in the end section.

def test_signal_before_the_deletion_phase_ends_without_deleting_del20(root, testserver):
    _route(testserver, slow=True)
    process = _start([sys.executable, str(DRIVER)], root, testserver, SIGNAL_TEST_MARK_DELETION="1")
    assert testserver.paused.wait(20)
    time.sleep(0.2)
    process.send_signal(signal.SIGTERM)
    process.communicate(timeout=20)
    assert process.returncode == 143
    _aborted(root, signal.SIGTERM)
    assert not (root / "deletion_called").exists() and not _runs(root)


def test_signal_during_the_deletion_phase_is_ignored_del20(root, testserver):
    _route(testserver, slow=False)
    process = _start([sys.executable, str(DRIVER)], root, testserver, SIGNAL_TEST_HOLD_DELETION="1")
    _wait_for((root / "deleting").exists)
    process.send_signal(signal.SIGTERM)
    time.sleep(0.2)
    (root / "go").touch()
    process.communicate(timeout=20)
    assert process.returncode == 0 and (root / "deletion_done").exists()
    lines = _log(root)
    assert lines[-1]["step"] == "run_end" and lines[-1]["value"] == 0
    assert not any(z.get("error") == "run_aborted" for z in lines)
    assert [(r["exit_code"], r["scope"]) for r in _runs(root)] == [(0, "full")]


def _bin(tmp_path_factory):
    """`upb-sync-start` and `upb-sync` on PATH, as in the image; `upb-sync` is the test driver."""
    directory = tmp_path_factory.mktemp("bin")
    for name, script in (("upb-sync-start", SYNC_SCRIPTS / "start_sync.py"), ("upb-sync", DRIVER)):
        (directory / name).write_text(f"#!{sys.executable}\nimport runpy\nrunpy.run_path({str(script)!r}, "
                                      "run_name='__main__')\n")
        (directory / name).chmod(0o755)
    return {"PATH": f"{directory}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}"}


def test_upb_sync_start_ends_with_the_same_code(root, testserver, tmp_path_factory):
    _route(testserver, slow=True)
    process = _start(["upb-sync-start", "--source", "uni-web"], root, testserver, **_bin(tmp_path_factory))
    assert testserver.paused.wait(20)
    time.sleep(0.2)
    process.send_signal(signal.SIGTERM)
    process.communicate(timeout=20)
    assert process.returncode == 143
    _aborted(root, signal.SIGTERM)


def test_live_check_reports_the_aborted_run_incomplete(root, testserver, tmp_path_factory):
    _route(testserver, slow=True)
    command = [sys.executable, str(SYNC_SCRIPTS / "live_check.py"), "--source", "panda", "--course", "980011"]
    process = _start(command, root, testserver, **_bin(tmp_path_factory))
    assert testserver.paused.wait(20)
    time.sleep(0.2)
    process.send_signal(signal.SIGTERM)
    out, _ = process.communicate(timeout=20)
    assert process.returncode == 143
    report = json.loads(out)
    assert report["complete"] is False and report["exit_code"] == 143 and "run_aborted" in report["errors"]
