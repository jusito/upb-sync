"""SCH9–SCH11, SCH14, SCH17 (SCH-R7, SCH-R9) with real processes (plan scheduler §4, §5.4, §7).

A fake `upb-sync-start` on PATH records arguments, run ID, stdin, open descriptors, the command lines of itself and
its parent and the signals it receives into `FAKE_DIR/<run>.json`, writes the lines of `FAKE_LOGINS` (separated by
`;`) into `SYNC_LOGIN_FD` (D470), then ends with `FAKE_EXIT`, or waits for `FAKE_GO` (a file) or a signal.
"""

import json
import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from helpers.console_lines import console_lines
from helpers.paths import TESTS
from helpers.policy_cases import P7_URL
from helpers.secret_scan import _hit, _variants
from helpers.testserver import Route
from upb_sync_core.storage import lock, state as stored

FAKE = r'''#!{python}
import json, os, signal, sys, time
from pathlib import Path
directory = Path(os.environ["FAKE_DIR"])
run = os.environ.get("SYNC_RUN_ID", "none")
fds = []
for n in os.listdir("/proc/self/fd"):
    try:
        os.readlink("/proc/self/fd/" + n)
    except OSError:
        continue  # the descriptor of the listing itself
    fds.append(int(n))
fds.sort()
record = {{"args": sys.argv[1:], "run": run, "stdin": sys.stdin.read(), "fds": fds, "signals": [],
          "cmdline": Path("/proc/self/cmdline").read_bytes().decode("latin-1"),
          "parent_cmdline": Path(f"/proc/{{os.getppid()}}/cmdline").read_bytes().decode("latin-1"),
          "credentials_unchanged": (os.environ.get("IMT_USER") == os.environ.get("EXPECTED_USER")
                                    and os.environ.get("IMT_PASS") == os.environ.get("EXPECTED_PASS")),
          "env_without_run": sorted(k for k in os.environ if k not in ("SYNC_RUN_ID", "SYNC_LOGIN_FD")),
          "login_fd": os.environ.get("SYNC_LOGIN_FD")}}
def save():
    (directory / (run + ".json")).write_text(json.dumps(record))
def handler(number, frame):
    record["signals"].append(number)
    save()
signal.signal(signal.SIGTERM, handler)
signal.signal(signal.SIGINT, handler)
save()
(directory / (run + ".started")).touch()
for line in filter(None, os.environ.get("FAKE_LOGINS", "").split(";")):
    os.write(int(os.environ["SYNC_LOGIN_FD"]), (line + "\n").encode())
code = os.environ.get("FAKE_EXIT", "0")
if code == "kill":
    os.kill(os.getpid(), signal.SIGKILL)
go = os.environ.get("FAKE_GO")
if go:
    while not record["signals"] and not Path(go).exists():
        time.sleep(0.02)
    if record["signals"]:
        time.sleep(0.5)  # a second signal would arrive now
        save()
        sys.exit(128 + record["signals"][0])
save()
sys.exit(int(code))
'''


@pytest.fixture
def world(tmp_path):
    root, fake, bin_ = tmp_path / "root", tmp_path / "fake", tmp_path / "bin"
    for path in (fake, bin_, *(root / n for n in ("data", "logs", "state", "config"))):
        path.mkdir(parents=True)
    script = bin_ / "upb-sync-start"
    script.write_text(FAKE.format(python=sys.executable))
    script.chmod(0o755)
    env = {**os.environ, "SYNC_ROOT": str(root), "FAKE_DIR": str(fake),
           "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "PYTHONDONTWRITEBYTECODE": "1"}
    return root, fake, env


CODE = "import sys; from upb_sync.scheduler import main; sys.exit(main())"


def start(env, *args, **extra):
    return subprocess.Popen([sys.executable, "-c", CODE, *args], env={**env, **extra}, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)


def call(env, *args, timeout=30, **extra):
    return subprocess.run([sys.executable, "-c", CODE, *args], env={**env, **extra}, capture_output=True, text=True,
                          timeout=timeout)


def records(fake):
    return [json.loads(p.read_text()) for p in sorted(fake.glob("*.json"), key=lambda p: p.stat().st_mtime)]


def wait_for(check, seconds=20):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "time limit"
        time.sleep(0.02)


def recent(root):
    """A state whose last run just ended: the next daily slot lies hours ahead."""
    now = datetime.now(UTC).replace(microsecond=0)
    payload = stored.new_scheduler_state()
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    payload.update(next_seq=2, applied_seq=1, last_run={"seq": 1, "start": stamp, "slot": stamp, "end": stamp,
                                                         "exit_code": 0, "outcome": "ok"})
    (root / "state" / stored.SCHEDULER_FILE).write_text(json.dumps(payload))
    return payload


def planned_after_run(root):
    lines = console_lines(root, "sync")
    ends = [i for i, line in enumerate(lines) if "step=sync_run_end" in line]
    return bool(ends) and any("step=run_planned" in line for line in lines[ends[0]:])


def scheduler_state(root):
    path = root / "state" / stored.SCHEDULER_FILE
    return json.loads(path.read_text()) if path.exists() else None


# SCH9 signals

def test_sigterm_while_waiting_ends_with_0_within_two_seconds(world):
    root, fake, env = world
    recent(root)
    process = start(env)
    wait_for(lambda: any("step=run_planned" in line for line in console_lines(root, "sync")))
    begin = time.monotonic()
    process.send_signal(signal.SIGTERM)
    out, err = process.communicate(timeout=10)
    assert process.returncode == 0 and time.monotonic() - begin < 2 and out == ""
    assert err.splitlines()[-1] == "[upb-sync][INFO] step=scheduler_stop comparison=sigterm"
    assert records(fake) == []


@pytest.mark.parametrize("number, code, name", [(signal.SIGTERM, 143, "sigterm"), (signal.SIGINT, 130, "sigint")])
def test_signal_during_the_child_is_forwarded_once(world, number, code, name):
    root, fake, env = world
    process = start(env, FAKE_GO=str(fake / "never"))
    wait_for(lambda: list(fake.glob("*.started")))
    process.send_signal(number)
    time.sleep(0.1)
    process.send_signal(signal.SIGTERM)  # a second signal is not forwarded
    out, err = process.communicate(timeout=20)
    assert process.returncode == 0
    (child,) = records(fake)
    assert child["signals"] == [number]
    lines = err.splitlines()
    assert any(line.startswith("[upb-sync][INFO] step=sync_run_end ") and f"value={code} comparison=aborted" in line
               for line in lines)
    assert lines[-1] == f"[upb-sync][INFO] step=scheduler_stop comparison={name}"
    st = scheduler_state(root)
    assert st["last_run"]["outcome"] == "aborted" and st["last_run"]["exit_code"] == code
    assert console_lines(root, "sync") == lines  # the console file holds the same lines (D176, D211)


def test_real_sync_as_child_is_aborted_without_a_run_record(world, testserver):
    """The real `upb-sync` (driver of the CLI signal tests) as the child: run_aborted in its run log, no runs entry."""
    from urllib.parse import urlsplit
    root, fake, env = world
    bin_ = Path(env["PATH"].split(os.pathsep)[0])
    driver = TESTS / "helpers/signal_sync.py"
    (bin_ / "upb-sync-start").write_text(f"#!/bin/sh\nexec {sys.executable} {driver} --source uni-web\n")
    u = urlsplit(P7_URL)
    testserver.routes[("GET", u.hostname, u.path)] = Route(200, {"Content-Type": "application/pdf", "ETag": '"v2"'},
                                                         b"x" * 400000, pause_after=65536)
    (root / "data/kurs").mkdir()
    process = start(env, SIGNAL_TEST_PATH=str(TESTS), SIGNAL_TEST_PORT=str(testserver.port))
    assert testserver.paused.wait(30)
    time.sleep(0.2)
    process.send_signal(signal.SIGTERM)
    out, err = process.communicate(timeout=30)
    assert process.returncode == 0
    (log,) = (root / "logs").glob("*.log")
    run_lines = [json.loads(line) for line in log.read_text().splitlines()]
    assert any(z.get("error") == "run_aborted" for z in run_lines)
    assert [z["value"] for z in run_lines if z.get("step") == "run_end"] == [143]
    assert not (root / "state/state.json").exists() or json.loads((root / "state/state.json").read_text())["runs"] == []
    assert "value=143 comparison=aborted" in err
    assert scheduler_state(root)["last_run"]["outcome"] == "aborted"


# SCH10 child process

def test_child_arguments_environment_stdin_and_descriptors(world):
    root, fake, env = world
    process = start(env, FAKE_EXIT="1")
    wait_for(lambda: planned_after_run(root))
    process.send_signal(signal.SIGTERM)
    out, err = process.communicate(timeout=10)
    (child,) = records(fake)
    assert child["args"] == [] and child["stdin"] == ""
    assert child["fds"] == [0, 1, 2, int(child["login_fd"])] and int(child["login_fd"]) > 2  # D470: the login pipe
    assert len(child["run"]) == 16 and int(child["run"], 16) >= 0
    assert child["env_without_run"] == sorted({**env, "FAKE_EXIT": "1"})  # the environment of the scheduler
    assert "step=sync_run_end" in err and "metric=exit_code value=1 comparison=error" in err


def test_child_killed_like_oom_is_run_crashed(world):
    root, fake, env = world
    process = start(env, FAKE_EXIT="kill")
    wait_for(lambda: planned_after_run(root))
    process.send_signal(signal.SIGTERM)
    out, err = process.communicate(timeout=10)
    assert "metric=exit_code value=137 comparison=run_crashed" in err
    st = scheduler_state(root)
    assert st["last_run"]["exit_code"] == -9 and st["streak"]["outcome"] == "run_crashed"
    assert st["login_not_before"] is not None


@pytest.mark.parametrize("logins, lifted", [("attempt panda;accepted panda", True), ("attempt panda", False),
                                            ("attempt panda;accepted panda;attempt paul", False)])
def test_child_killed_after_the_login_lifts_the_block_d470(world, logins, lifted):
    """The lines in the pipe survive the SIGKILL of the child."""
    root, fake, env = world
    process = start(env, FAKE_EXIT="kill", FAKE_LOGINS=logins)
    wait_for(lambda: planned_after_run(root))
    process.send_signal(signal.SIGTERM)
    out, err = process.communicate(timeout=10)
    assert "comparison=run_crashed" in err
    st = scheduler_state(root)
    assert (st["login_not_before"] is None) == lifted
    if not lifted:
        assert plan_hours(st) == 3


def test_manual_run_stopped_by_sigint_after_the_login_leaves_no_block_d470(world):
    root, fake, env = world
    go = fake / "go"
    process = start(env, "--once", FAKE_GO=str(go), FAKE_LOGINS="attempt panda;accepted panda")
    wait_for(lambda: list(fake.glob("*.started")))
    time.sleep(1.2)  # the scheduler reads the pipe while it waits
    left = datetime.fromisoformat(scheduler_state(root)["login_not_before"]) - datetime.now(UTC)
    assert timedelta(hours=2, minutes=59) < left <= timedelta(hours=3)  # the reservation holds while it runs (LB-R1)
    process.send_signal(signal.SIGINT)
    out, err = process.communicate(timeout=10)
    assert process.returncode == 130
    assert scheduler_state(root)["login_not_before"] is None
    assert call(env, "--once", FAKE_EXIT="0").returncode == 0


def plan_hours(st):
    from upb_sync.schedule_plan import from_text
    return (from_text(st["login_not_before"]) - from_text(st["last_run"]["start"])).total_seconds() / 3600


# SCH11 no value leaves

def test_credentials_never_leave_and_reach_the_child_unchanged(world):
    root, fake, env = world
    user, password = "SYN-USER-$x\"y\\z w-1234", "SYN-PASS-$a\"b\\c d-5678"
    process = start(env, IMT_USER=user, IMT_PASS=password, EXPECTED_USER=user, EXPECTED_PASS=password, FAKE_EXIT="3")
    wait_for(lambda: planned_after_run(root))
    process.send_signal(signal.SIGTERM)
    out, err = process.communicate(timeout=10)
    (child,) = records(fake)
    assert child["credentials_unchanged"] is True
    variants = _variants(user) | _variants(password)
    assert not _hit((out + err).encode(), variants)
    assert not _hit((child["cmdline"] + child["parent_cmdline"]).encode(), variants)
    for path in [*(root / "logs").rglob("*"), *(root / "state").rglob("*")]:
        if path.is_file():
            assert not _hit(path.read_bytes(), variants), path


# SCH14 calls

def test_once_runs_one_child_without_arguments_and_returns_its_code(world):
    root, fake, env = world
    result = call(env, "--once", FAKE_EXIT="2")
    assert result.returncode == 2
    (child,) = records(fake)
    assert child["args"] == []
    assert "step=manual_run_start" in result.stderr and "step=manual_run_end" in result.stderr


def test_force_with_arguments_passes_them_without_force(world):
    root, fake, env = world
    result = call(env, "--force", "--source", "panda", "--course", "12", FAKE_EXIT="0")
    assert result.returncode == 0
    assert records(fake)[0]["args"] == ["--source", "panda", "--course", "12"]


@pytest.mark.parametrize("args", [["--help"], ["-h"], ["--source", "uni-web"]])
def test_help_and_uni_web_are_handed_over_without_state(world, args):
    root, fake, env = world
    result = call(env, *args, FAKE_EXIT="0")
    assert result.returncode == 0
    (child,) = records(fake)
    assert child["args"] == args and child["run"] == "none"
    assert scheduler_state(root) is None
    assert not [p for p in (root / "state").iterdir() if p.name.startswith(".sync-")]


@pytest.mark.parametrize("args", [["--once", "--source", "panda"], ["--resume", "x"], ["--force", "--force", "--once"],
                                  ["--force"], ["--once", "--resume"]])
def test_invalid_calls_are_4(world, args):
    root, fake, env = world
    result = call(env, *args)
    assert result.returncode == 4 and records(fake) == []
    assert result.stderr.splitlines()[-1] == "[upb-sync][ERROR] error=invalid_call"


def test_invalid_schedule_is_4_before_every_lock(world):
    root, fake, env = world
    result = call(env, SYNC_SCHEDULE="0 3 * * SUN")
    assert result.returncode == 4
    assert "[upb-sync][ERROR] step=check_schedule error=invalid_call" in result.stderr
    assert "SUN" not in result.stderr
    assert list((root / "state").iterdir()) == []


def test_old_call_while_the_service_runs_is_busy(world):
    root, fake, env = world
    recent(root)
    process = start(env)
    wait_for(lambda: any("step=run_planned" in line for line in console_lines(root, "sync")))
    try:
        result = call(env, timeout=60)
    finally:
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=10)
    assert result.returncode == 4 and "error=scheduler_busy" in result.stderr


# SCH17 with real processes: run lock (SCH-R7) and resume (SCH-R9)

def _forced(env, fake, name, code):
    go = fake / f"go-{name}"
    return start(env, "--once", "--force", FAKE_EXIT=str(code), FAKE_GO=str(go)), go


@pytest.mark.parametrize("first, second", [(0, 3), (3, 0)])
def test_service_run_and_forced_manual_run_one_after_the_other(world, first, second):
    root, fake, env = world
    service = start(env, FAKE_EXIT=str(first), FAKE_GO=str(fake / "go-a"))
    wait_for(lambda: len(list(fake.glob("*.started"))) == 1)
    manual, go_b = _forced(env, fake, "b", second)
    wait_for(lambda: "[upb-sync][INFO] step=run_lock_wait" in console_lines(root, "sync"))
    assert len(list(fake.glob("*.started"))) == 1  # B waits for the run lock
    (fake / "go-a").touch()
    wait_for(lambda: len(list(fake.glob("*.started"))) == 2)
    go_b.touch()
    assert manual.wait(20) == second
    service.send_signal(signal.SIGTERM)
    service.communicate(timeout=10)
    st = scheduler_state(root)
    assert st["applied_seq"] == 2 and st["next_seq"] == 3
    assert st["last_run"]["seq"] == 1 and st["last_run"]["exit_code"] == first
    if second == 3:
        assert st["streak"]["outcome"] == "login_refused" and st["login_not_before"] is not None
        assert st["streak"]["first"] <= st["streak"]["last"]
    else:
        assert st["streak"] is None and st["login_not_before"] is None


def test_manual_run_first_then_the_service_waits(world):
    root, fake, env = world
    manual, go_b = _forced(env, fake, "b", 3)
    wait_for(lambda: len(list(fake.glob("*.started"))) == 1)
    service = start(env, FAKE_EXIT="0")
    # B reserved first: its block applies to the service at once (SCH-R6), it plans after the block
    wait_for(lambda: any("comparison=login_backoff" in line for line in console_lines(root, "sync")))
    go_b.touch()
    assert manual.wait(20) == 3
    service.send_signal(signal.SIGTERM)
    service.communicate(timeout=10)
    assert len(records(fake)) == 1  # the service never ran within the block of B


def test_signal_while_waiting_for_the_run_lock_changes_nothing(world):
    root, fake, env = world
    service = start(env, FAKE_GO=str(fake / "go-a"))
    wait_for(lambda: len(list(fake.glob("*.started"))) == 1)
    before = scheduler_state(root)
    manual, _ = _forced(env, fake, "b", 0)
    wait_for(lambda: "[upb-sync][INFO] step=run_lock_wait" in console_lines(root, "sync"))
    manual.send_signal(signal.SIGTERM)
    assert manual.wait(10) == 143
    assert scheduler_state(root) == before
    (fake / "go-a").touch()
    service.send_signal(signal.SIGTERM)
    service.communicate(timeout=10)


def test_kill_of_the_service_with_the_run_lock_frees_it(world):
    root, fake, env = world
    service = start(env, FAKE_GO=str(fake / "go-a"))
    wait_for(lambda: len(list(fake.glob("*.started"))) == 1)
    service.kill()
    service.wait(10)
    result = call(env, "--once", "--force", FAKE_EXIT="0")
    assert result.returncode == 0
    st = scheduler_state(root)
    assert st["last_run"]["end"] is None  # A stays unknown
    assert st["login_not_before"] is None  # B ended with 0
    (fake / "go-a").touch()


def test_resume_with_a_manual_run_holding_the_run_lock_sch_r9(world):
    root, fake, env = world
    manual, go_b = _forced(env, fake, "b", 0)
    wait_for(lambda: len(list(fake.glob("*.started"))) == 1)
    before = (root / "state" / stored.SCHEDULER_FILE).read_bytes()
    result = call(env, "--resume")
    assert result.returncode == 4 and "error=scheduler_busy comparison=run_active" in result.stderr
    assert (root / "state" / stored.SCHEDULER_FILE).read_bytes() == before
    go_b.touch()
    assert manual.wait(20) == 0
    st = scheduler_state(root)
    assert st["applied_seq"] == 1 < st["next_seq"]


def test_resume_after_a_killed_manual_run(world):
    root, fake, env = world
    manual, go_b = _forced(env, fake, "b", 0)
    wait_for(lambda: len(list(fake.glob("*.started"))) == 1)
    manual.kill()
    manual.wait(10)
    go_b.touch()
    assert call(env, "--resume").returncode == 0
    assert scheduler_state(root) is None
    assert call(env, "--once", FAKE_EXIT="0").returncode == 0
    assert scheduler_state(root)["next_seq"] == 2
