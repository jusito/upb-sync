"""CS2, CS8, CS12 (plan calendar-sync §3b, §8, §10) with the real process: disabled mode, a second instance,
SIGTERM during a PUT and while waiting for the storage lock. The CalDAV mock runs behind a local HTTP server;
the child sends through `RedirectingTransport` to it."""

import json
import os
import signal
import subprocess
import sys
import threading
import time

import pytest

from calendar_fixtures import World, event_json
from helpers.dav_mock import ORIGIN
from helpers.paths import TESTS
from upb_sync_core.storage import lock

CODE = (f"import os, sys; sys.path.insert(0, {str(TESTS)!r}); from helpers.testserver import RedirectingTransport; "
        "from upb_sync_calendar_sync import service; "
        "port = os.environ.get('MOCK_PORT'); "
        "sys.exit(service.main([], transport=RedirectingTransport(int(port)) if port else None))")
DAV = {"DAV_SERVER": ORIGIN + "/", "DAV_USER": "upb-sync", "DAV_PASSWORD": "synthetic-dav-pass"}


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    w.close()  # the in-process log of the builder is not needed here: only the child writes logs/
    for path in (tmp_path / "logs").glob("*.log"):
        path.unlink()
    w.set_inventory("course-72243", [event_json(f"panda:event:{i}", f"T{i}", day=i) for i in range(1, 6)])
    server = w.mock.serve()
    w.port = server.port
    yield w
    server.stop()


def start(root, env, port=None):
    environment = {**os.environ, "SYNC_ROOT": str(root), **env}
    if port is not None:
        environment["MOCK_PORT"] = str(port)
    return subprocess.Popen([sys.executable, "-c", CODE], env=environment, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)


def service_logs(root):
    return sorted(p for p in (root / "logs").glob("*.log") if p.name.startswith("calendar-"))


def lines(path):
    return [json.loads(z) for z in path.read_text(encoding="utf-8").splitlines()]


def wait_for(condition, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    raise AssertionError("condition not reached")


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_disabled_runs_idle_until_the_signal_then_exit_0(tmp_path, number):
    for name in ("logs", "state"):
        (tmp_path / name).mkdir()
    process = start(tmp_path, {"DAV_SERVER": "", "DAV_USER": "", "DAV_PASSWORD": ""})
    time.sleep(5)
    assert process.poll() is None  # does not end by itself (restart: unless-stopped would loop)
    process.send_signal(number)
    out, err = process.communicate(timeout=10)
    assert process.returncode == 0 and out == ""
    assert err.splitlines() == ["[upb-sync][INFO] step=calendar_disabled"]
    # OC14 (plan operator-config §6.2): no run log, the console file with the same line
    from helpers.console_lines import console_lines
    assert [p.name for p in (tmp_path / "logs").iterdir()] == ["calendar-sync"]
    assert console_lines(tmp_path, "calendar-sync") == err.splitlines()


def test_only_dav_user_exit_4_before_the_log(tmp_path):
    for name in ("logs", "state"):
        (tmp_path / name).mkdir()
    process = start(tmp_path, {"DAV_USER": "upb-sync"})
    out, err = process.communicate(timeout=20)
    assert process.returncode == 4 and "calendar_disabled" not in err and list((tmp_path / "logs").glob("*.log")) == []


def test_round_then_sigterm_exit_0_with_service_end(world):
    process = start(world.root, DAV, world.port)
    wait_for(lambda: len(world.mock.writes()) == 7)  # MKCALENDAR of calendar and task list, five PUTs
    wait_for(lambda: any(z.get("step") == "reconcile_end" for p in service_logs(world.root) for z in lines(p)))
    process.send_signal(signal.SIGTERM)
    out, err = process.communicate(timeout=20)
    assert process.returncode == 0
    (log,) = service_logs(world.root)
    steps = [z.get("step") for z in lines(log)]
    assert steps[0] == "service_start" and steps[-1] == "service_end" and "calendar_created" in steps
    assert len(world.mock.names()) == 5


def test_sigterm_during_a_put_no_further_request_valid_state_exit_0(world):
    in_put = threading.Event()
    release = threading.Event()

    def slow(seen):
        if seen.method == "PUT" and not in_put.is_set():
            in_put.set()
            release.wait(10)
    world.mock.before_request = slow
    process = start(world.root, DAV, world.port)
    assert in_put.wait(20)
    count = len(world.mock.requests)
    process.send_signal(signal.SIGTERM)
    time.sleep(0.5)
    release.set()
    out, err = process.communicate(timeout=20)
    assert process.returncode == 0 and len(world.mock.requests) == count  # the running PUT ends, no further one
    state = json.loads((world.root / "state" / "calendar-sync.json").read_text())
    assert len(state["items"]) == 1 and state["last_round"]["status"] == "incomplete"
    (log,) = service_logs(world.root)
    assert lines(log)[-1]["step"] == "service_end"


def test_sigterm_while_waiting_for_the_storage_lock(world):
    held = lock.take(world.root, lock.STORAGE)
    try:
        process = start(world.root, DAV, world.port)
        wait_for(lambda: any(z.get("step") == "service_start" for p in service_logs(world.root) for z in lines(p)))
        time.sleep(1)
        process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=20)
    finally:
        held.release()
    assert process.returncode == 0 and world.mock.requests == []
    (log,) = service_logs(world.root)
    assert lines(log)[-1]["step"] == "service_end"


def test_second_instance_waits_with_service_waiting(world):
    first = start(world.root, DAV, world.port)
    wait_for(lambda: len(world.mock.writes()) == 7)
    second = start(world.root, DAV, world.port)
    wait_for(lambda: len(service_logs(world.root)) == 2 and any(
        z.get("step") == "service_waiting" for p in service_logs(world.root) for z in lines(p)))
    count = len(world.mock.requests)
    time.sleep(1)
    second.send_signal(signal.SIGTERM)
    first.send_signal(signal.SIGTERM)
    for process in (first, second):
        process.communicate(timeout=20)
        assert process.returncode == 0
    assert len(world.mock.requests) == count  # the waiting instance sent nothing
