"""CLI: help, call errors, empty adapters, missing secret, exceptions, abort."""

from helpers.credentials_file import credentials_text
from helpers.help_words import GERMAN_HELP_WORDS
import re
import json
import os
import secrets
import subprocess
import sys

import pytest

from upb_sync import cli
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import Area, AreaStatus


@pytest.fixture
def root(tmp_path, monkeypatch):
    for name in ("data", "logs", "state", "config"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("SYNC_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNC_CREDENTIALS_FILE", "/dev/null")
    return tmp_path


def _log(root):
    (file,) = (root / "logs").glob("*.log")
    return [json.loads(z) for z in file.read_text(encoding="utf-8").splitlines()]


def _cli(*arguments, env=None):
    return subprocess.run(
        [sys.executable, "-c", "import sys; from upb_sync.cli import main; sys.exit(main())", *arguments],
        capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=60,
    )


def test_help_exit_0():
    result = _cli("--help")
    assert result.returncode == 0
    assert "--source {panda,paul,uni-web}" in result.stdout
    assert "--dry-run" not in result.stdout


def test_unknown_option_exit_4_without_echo(root):
    secret = secrets.token_hex(8)
    result = _cli(f"--passwort={secret}", env={"SYNC_ROOT": str(root)})
    assert result.returncode == 4
    assert result.stdout == ""
    assert secret not in result.stderr
    assert "invalid_call" in result.stderr


def test_unknown_source_exit_4(root):
    assert cli.main(["--source", "moodle"]) == 4


def test_not_implemented_adapter_exit_1(root, capsys, monkeypatch):
    from upb_sync.sources.base import EmptySource
    class Placeholder(EmptySource):
        name="uni-web"
    monkeypatch.setitem(cli.SOURCES,"uni-web",Placeholder)
    assert cli.main(["--source", "uni-web"]) == 1
    lines = _log(root)
    assert any(z.get("error") == ErrorCode.NOT_IMPLEMENTED for z in lines)
    assert capsys.readouterr().out == ""
    assert (root / "state" / "state.json").exists()


@pytest.mark.parametrize("source", [[], ["--source", "panda"], ["--source", "paul"]])
def test_without_secret_exit_4_before_each_request(root, source, monkeypatch):
    def no_net(*a, **kw):
        raise AssertionError("Request trotz fehlendem Secret")

    monkeypatch.setattr("upb_sync_core.net.transport.Transport.send", no_net)
    assert cli.main(source) == 4
    assert any(z.get("error") == ErrorCode.CREDENTIALS_MISSING for z in _log(root))
    assert not (root / "state" / "state.json").exists()


def test_with_secret_login_error_exit_1(root, monkeypatch, tmp_path_factory):
    from upb_sync_core.net.response import NetError

    def timeout(*a, **kw):
        raise NetError("timeout")

    monkeypatch.setattr("upb_sync_core.net.transport.Transport.send", timeout)
    file = tmp_path_factory.mktemp("secret") / "uni_credentials"
    file.write_text(credentials_text("nutzer", secrets.token_hex(10)), encoding="utf-8")
    monkeypatch.setenv("SYNC_CREDENTIALS_FILE", str(file))
    assert cli.main(["--source", "panda"]) == 1
    assert any(z.get("error") == ErrorCode.LOGIN_FAILED and z.get("source") == "panda" for z in _log(root))


class _Source:
    name = "uni-web"
    needs_credentials = False

    def __init__(self, behavior):
        self._behavior = behavior

    def sync(self, environment):
        return self._behavior(environment)


def _set_source(monkeypatch, behavior):
    monkeypatch.setitem(cli.SOURCES, "uni-web", lambda: _Source(behavior))


def test_exception_exit_1_only_class_and_location(root, monkeypatch, capsys):
    secret = secrets.token_hex(10)

    def raises(environment):
        raise ValueError(secret)

    _set_source(monkeypatch, raises)
    assert cli.main(["--source", "uni-web"]) == 1
    content = next((root / "logs").glob("*.log")).read_text(encoding="utf-8")
    assert secret not in content and secret not in capsys.readouterr().err
    # a test function is no own source: only the fixed location leaves (plan operator-config §6.3, OC-R4)
    assert any(z.get("error") == ErrorCode.INTERNAL_ERROR and z.get("location") == "other:exception" for z in _log(root))


@pytest.mark.parametrize(
    "status, expected", [(AreaStatus.COMPLETE, 0), (AreaStatus.DEFERRED, 2), (AreaStatus.INCOMPLETE, 1)]
)
def test_exit_from_areas(root, monkeypatch, status, expected):
    _set_source(monkeypatch, lambda u: [Area("uni-web", status)])
    assert cli.main(["--source", "uni-web"]) == expected


@pytest.mark.parametrize("error, expected", [(ErrorCode.LOGIN_FAILED, 1), (ErrorCode.PASSWORD_EXPIRED, 3),
                                             (ErrorCode.LOGIN_REFUSED, 3)])
def test_abort_exit_with_error_code(root, monkeypatch, error, expected):
    """D35; plan scheduler §5.2 (SCH12, D194): a refused login or an expired password ends with 3."""
    def aborts(environment):
        environment.context.abort(error)
        return [Area("uni-web", AreaStatus.COMPLETE)]

    _set_source(monkeypatch, aborts)
    assert cli.main(["--source", "uni-web"]) == expected
    assert any(z.get("error") == error for z in _log(root))
    state = json.loads((root / "state" / "state.json").read_text())
    assert state["runs"][-1]["exit_code"] == expected
    assert [z["value"] for z in _log(root) if z.get("step") == "run_end"] == [expected]


def test_help_names_exit_3_sch12():
    assert "3  login refused" in cli.EPILOG


@pytest.mark.parametrize("name", ["data", "logs", "state", "config"])
def test_missing_directory_is_preparation_error_4(root, capsys, name):
    (root / name).rmdir()
    assert cli.main(["--source", "uni-web"]) == 4
    error = capsys.readouterr().err
    assert f"step=check_{name}" in error and "error=directory_missing" in error
    assert "internal_error" not in error


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignoriert Dateirechte")
@pytest.mark.parametrize("name", ["data", "logs", "state"])
def test_not_writable_directory_is_preparation_error_4(root, capsys, name):
    (root / name).chmod(0o555)
    try:
        assert cli.main(["--source", "uni-web"]) == 4
    finally:
        (root / name).chmod(0o755)
    error = capsys.readouterr().err
    assert f"step=check_{name}" in error and "error=directory_not_writable" in error
    assert "internal_error" not in error


def test_config_must_only_be_readable(root):
    (root / "config").chmod(0o555)
    try:
        assert cli.main(["--source", "uni-web"]) == 1  # source error, not a preparation error
    finally:
        (root / "config").chmod(0o755)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignoriert Dateirechte")
def test_not_readable_config_is_preparation_error_4(root, capsys):
    (root / "config").chmod(0o000)
    try:
        assert cli.main(["--source", "uni-web"]) == 4
    finally:
        (root / "config").chmod(0o755)
    assert "step=check_config error=directory_not_readable" in capsys.readouterr().err


@pytest.mark.parametrize("arguments", [
    ["--course", "980011"], ["--source", "paul", "--course", "980011"],
    ["--source", "uni-web", "--course", "980011"],
    *[["--source", "panda", "--course", val] for val in ("0", "-1", "1.5", "Titel", "", "+2", "１２")],
])
def test_course_invalid_before_secret_directories_and_net(monkeypatch, arguments):
    def forbidden(*a, **kw):
        raise AssertionError("Aufruffehler muss vor Seiteneffekten enden")
    monkeypatch.setattr(cli, "_directories_ready", forbidden)
    monkeypatch.setattr(cli, "load_credentials", forbidden)
    monkeypatch.setattr(cli.Transport, "send", forbidden)
    assert cli.main(arguments) == 4


def test_course_is_passed_explicitly_to_panda(root, monkeypatch):
    class Panda:
        name = "panda"
        needs_credentials = False
        def __init__(self, *, course):
            assert course == 980011
        def sync(self, u):
            return [Area("panda:course-list", AreaStatus.COMPLETE)]
    monkeypatch.setitem(cli.SOURCES, "panda", Panda)
    assert cli.main(["--source", "panda", "--course", "980011"]) == 0


@pytest.mark.parametrize('val', ['PrivaterSynthetischerWert', '', '0123456789abcdeF'])
def test_unchecked_run_id_before_each_side_effect(monkeypatch, val):
    monkeypatch.setenv('SYNC_RUN_ID', val)
    def forbidden(*a, **kw): raise AssertionError('Keine Seiteneffekte')
    monkeypatch.setattr(cli, '_directories_ready', forbidden)
    assert cli.main(['--source', 'uni-web']) == 4


def test_explicit_run_id_in_log(root, monkeypatch):
    monkeypatch.setenv('SYNC_RUN_ID', 'fedcba9876543210')
    _set_source(monkeypatch, lambda u: [Area('uni-web', AreaStatus.COMPLETE)])
    assert cli.main(['--source', 'uni-web']) == 0
    assert {z['run'] for z in _log(root)} == {'fedcba9876543210'}


def test_env_mode_loads_exact_values_and_removes_them_cs17(root, monkeypatch):
    """Plan calendar-sync §3a (CS17, D114): Compose resolved the .env; the CLI reads the values as they arrive."""
    monkeypatch.setenv('IMT_USER','synthetic-user')
    monkeypatch.setenv('IMT_PASS','synthetic-$-"pass\\ #\'=ü')
    monkeypatch.setenv('SYNC_CREDENTIALS_FORMAT','env')
    class Source:
        name='panda'
        needs_credentials=True
        def __init__(self,**window):
            pass
        def sync(self,u):
            assert u.credentials.user=='synthetic-user'
            assert u.credentials.user_password=='synthetic-$-"pass\\ #\'=ü'
            assert 'IMT_USER' not in os.environ and 'IMT_PASS' not in os.environ
            return [Area('panda',AreaStatus.COMPLETE)]
    monkeypatch.setitem(cli.SOURCES,'panda',Source)
    assert cli.main(['--source','panda'])==0


@pytest.mark.parametrize('format, password', [('env', 'synthetic\npass'), ('env', ''), ('operator-env', 'synthetic-pass')])
def test_env_invalid_or_old_format_before_transport_cs17(root, monkeypatch, format, password):
    monkeypatch.setenv('IMT_USER','synthetic-user')
    monkeypatch.setenv('IMT_PASS',password)
    monkeypatch.setenv('SYNC_CREDENTIALS_FORMAT',format)
    def forbidden(*a,**kw):raise AssertionError('Request trotz ungültiger Operator-Eingabe')
    monkeypatch.setattr('upb_sync_core.net.transport.Transport.send',forbidden)
    assert cli.main(['--source','panda'])==4


# storage lock per run (plan Medien-zweistufig §5, M7)

def _tree(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


def test_occupied_storage_lock_exit_4_after_ten_minutes_before_log_and_request(root, monkeypatch, capsys):
    from upb_sync_core.storage import lock

    time_of_day = {"jetzt": 0.0, "schlaefe": 0}

    def sleep(s):
        time_of_day["jetzt"] += s
        time_of_day["schlaefe"] += 1

    monkeypatch.setattr(lock, "_clock", lambda: time_of_day["jetzt"])
    monkeypatch.setattr(lock, "_sleep", sleep)

    def forbidden(*a, **kw):
        raise AssertionError("Seiteneffekt trotz belegter Ablagesperre")

    monkeypatch.setattr(cli, "load_credentials", forbidden)
    monkeypatch.setattr(cli.Transport, "send", forbidden)
    _set_source(monkeypatch, forbidden)
    holder = lock.take(root)
    before = _tree(root)
    try:
        assert cli.main(["--source", "uni-web"]) == 4
    finally:
        holder.release()
    assert time_of_day["jetzt"] == 600 and time_of_day["schlaefe"] == 600
    assert _tree(root) == before  # Δ0: no log, no state
    assert "error=storage_blocked" in capsys.readouterr().err


def test_sync_waits_only_the_duration_one_takeover(root, monkeypatch):
    from upb_sync_core.storage import lock

    holder = lock.take(root)
    time_of_day = {"jetzt": 0.0}

    def sleep(s):
        time_of_day["jetzt"] += s
        if time_of_day["jetzt"] >= 3:  # the service releases after its commit
            holder.release()

    monkeypatch.setattr(lock, "_clock", lambda: time_of_day["jetzt"])
    monkeypatch.setattr(lock, "_sleep", sleep)
    _set_source(monkeypatch, lambda u: [Area("uni-web", AreaStatus.COMPLETE)])
    assert cli.main(["--source", "uni-web"]) == 0
    assert time_of_day["jetzt"] == 3


def test_run_holds_storage_lock_until_end(root, monkeypatch):
    from upb_sync_core.storage import lock

    held = []

    def check(u):
        with pytest.raises(lock.Blocked):
            lock.take(root, wait_time=0)
        held.append(True)
        return [Area("uni-web", AreaStatus.COMPLETE)]

    _set_source(monkeypatch, check)
    assert cli.main(["--source", "uni-web"]) == 0
    assert held == [True]
    lock.take(root, wait_time=0).release()  # released after the run


# encoding state in the CLI run (plan Medien-zweistufig §7.2, §7.3; M5, M6)

def test_pending_files_per_course_logged(root, monkeypatch):
    class Panda:
        name = "panda"
        needs_credentials = False

        def __init__(self, **window):
            self.confirmed_files = {}
            self.pending_files = {}

        def sync(self, u):
            self.confirmed_files = {980011: {root / "data/a.pdf"}}
            self.pending_files = {980011: {root / "data/v.mp4", root / "data/w.mp4"}}
            return [Area("panda:course-list", AreaStatus.COMPLETE)]

    monkeypatch.setitem(cli.SOURCES, "panda", Panda)
    assert cli.main(["--source", "panda"]) == 0
    (z,) = [z for z in _log(root) if z.get("metric") == "encoding_pending"]
    assert (z["ids"], z["value"], z["source"]) == ([980011], 2, "panda")


@pytest.mark.parametrize("source", ["uni-web", "paul"])
def test_paul_or_uniweb_run_lets_reported_marker_byte_identical(root, monkeypatch, tmp_path_factory, source):
    """MZ-R3: only PANDA runs set `kodiermeldungen` (plan Medien-zweistufig §4.3a)."""
    from upb_sync_core.storage import state as status
    from upb_sync_core.storage.storage import Storage
    from upb_sync_core.output.log import Log
    from upb_sync_core.secret.register import SecretRegister
    from upb_sync_core.net.response import NetError

    r = SecretRegister()
    a = Storage(root, r, Log.only_stderr(r, strict=True))
    status.save(a, status.State(encoding_reports={"980011": {"epoch": "e" * 32, "number": 1}}))
    d = status.newer_service_state()
    d["epoch"] = "e" * 32
    d["discarded"] = [{"number": 2, "job": "a" * 16, "course": 980011, "cmid": None, "error": "ffmpeg_error",
                       "time": "2026-11-03T09:00:00.000000Z"}]
    d["next_number"] = 3
    status.save_service_state(a, d)

    def marker():
        unparsed = json.loads((root / "state/state.json").read_text(encoding="utf-8"))
        return json.dumps(unparsed["encoding_reports"], sort_keys=True).encode()

    before = marker()
    # Productive source; the network fails, the run still ends regularly.
    monkeypatch.setattr("upb_sync_core.net.transport.Transport.send",
                        lambda *a, **kw: (_ for _ in ()).throw(NetError("timeout")))
    credentials = tmp_path_factory.mktemp("secret") / "uni_credentials"
    credentials.write_text(credentials_text("nutzer", secrets.token_hex(10)), encoding="utf-8")
    monkeypatch.setenv("SYNC_CREDENTIALS_FILE", str(credentials))
    assert cli.main(["--source", source]) == 1
    assert marker() == before
    assert any(z.get("step") == "run_end" for z in _log(root))
    assert not any(z.get("step") in ("encoding_state", "encoding_report") for z in _log(root))


def test_help_is_english_ec6():
    """Plan english-contracts EC6 (D80)."""
    result = _cli("--help")
    assert result.returncode == 0
    assert "SYNC_RUN_ID" in result.stdout and "SYNC_CREDENTIALS_FILE" in result.stdout
    assert "--course COURSE" in result.stdout
    assert not [w for w in GERMAN_HELP_WORDS if re.search(rf"\b{w}\b", result.stdout)]


@pytest.mark.parametrize("args", [["--quelle", "paul"], ["--kurs", "1"], ["--source", "panda", "--kurs", "1"]])
def test_old_options_are_invalid_calls_ec6(root, capsys, args):
    assert cli.main(args) == 4
    assert "error=invalid_call" in capsys.readouterr().err
    assert not list((root / "logs").glob("*.log"))


def test_run_start_names_version_and_commit_od9(root, monkeypatch, tmp_path_factory):
    """Plan ops-diagnostics OD9 (D65): version and commit of the image at the start."""
    from upb_sync_core import build_info

    commit_file = tmp_path_factory.mktemp("image") / "build-commit"
    commit_file.write_text("0123456789abcdef0123456789abcdef01234567\n")
    monkeypatch.setattr(build_info, "COMMIT_FILE", commit_file)
    _set_source(monkeypatch, lambda u: [Area("uni-web", AreaStatus.COMPLETE)])
    assert cli.main(["--source", "uni-web"]) == 0
    start = _log(root)[0]
    assert start["step"] == "run_start"
    assert (start["version"], start["commit"]) == (build_info.version(), "0123456789abcdef0123456789abcdef01234567")
    assert build_info.version() != "unknown"


def test_run_start_without_image_commit_is_unknown_od9(root, monkeypatch, tmp_path):
    from upb_sync_core import build_info

    monkeypatch.setattr(build_info, "COMMIT_FILE", tmp_path / "missing")
    _set_source(monkeypatch, lambda u: [Area("uni-web", AreaStatus.COMPLETE)])
    assert cli.main(["--source", "uni-web"]) == 0
    assert _log(root)[0]["commit"] == "unknown"


# Code review round 1 (OD-R3): signals at the edges of main and _with_lock.

def test_signal_right_after_installing_the_handler_ends_with_143(root, monkeypatch, capsys):
    """OD-R3 (a): a signal before main's try may not escape as an uncaught RunAborted."""
    import signal

    real = signal.signal
    fired = []

    def install(number, handler):
        old = real(number, handler)
        if handler is cli._abort and not fired:
            fired.append(number)
            handler(signal.SIGTERM, None)  # the signal arrives directly after the first install
        return old

    monkeypatch.setattr(signal, "signal", install)
    assert cli.main(["--source", "uni-web"]) == 143
    assert capsys.readouterr().err.splitlines() == ["[upb-sync][WARN] error=run_aborted comparison=sigterm"]
    assert list((root / "logs").glob("*.log")) == []


def test_signal_while_logging_an_internal_error_is_ignored(root, monkeypatch):
    """OD-R3 (b): the run is already ending; the internal_error line stays the last word, exit 1."""
    import os
    import signal

    def broken():
        raise ValueError("synthetic")

    def location(exception):
        os.kill(os.getpid(), signal.SIGTERM)
        return "upb_sync.cli:_run"

    monkeypatch.setattr(cli, "Context", broken)
    monkeypatch.setattr(cli, "location_of", location)
    assert cli.main(["--source", "uni-web"]) == 1
    lines = _log(root)
    assert lines[-1]["error"] == "internal_error" and not any(z.get("error") == "run_aborted" for z in lines)


def test_signal_during_the_final_cleanup_keeps_the_exit_code(root, monkeypatch):
    """OD-R3 (b): a signal in the finally of _with_lock keeps the computed code (here 4, credentials missing)."""
    import os
    import signal

    untame = cli.untame_libraries

    def cleanup():
        os.kill(os.getpid(), signal.SIGTERM)
        untame()

    monkeypatch.setattr(cli, "untame_libraries", cleanup)
    assert cli.main(["--source", "panda"]) == 4
    assert any(z.get("error") == "credentials_missing" for z in _log(root))


def test_new_environment_names_for_root_run_id_and_credentials(root, monkeypatch, tmp_path):
    """Plan repo-layout RL12 (D133): SYNC_ROOT, SYNC_RUN_ID, SYNC_CREDENTIALS_FILE and SYNC_CREDENTIALS_FORMAT."""
    monkeypatch.setenv('SYNC_RUN_ID', 'fedcba9876543210')
    monkeypatch.setenv('IMT_USER', 'synthetic-user')
    monkeypatch.setenv('IMT_PASS', 'synthetic-pass')
    monkeypatch.setenv('SYNC_CREDENTIALS_FORMAT', 'env')

    class Source:
        name = 'panda'
        needs_credentials = True

        def __init__(self, **window):
            pass

        def sync(self, u):
            assert u.credentials.user == 'synthetic-user'
            return [Area('panda', AreaStatus.COMPLETE)]
    monkeypatch.setitem(cli.SOURCES, 'panda', Source)
    assert cli.main(['--source', 'panda']) == 0
    assert {z['run'] for z in _log(root)} == {'fedcba9876543210'}


def test_old_environment_names_change_nothing(tmp_path, monkeypatch):
    """Plan repo-layout RL12 (D133): an old name is ignored; the default of the new name applies."""
    elsewhere = tmp_path / 'elsewhere'
    for name in ("data", "submissions", "logs", "state", "config"):
        (tmp_path / name).mkdir()
        (elsewhere / name).mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('SYNC_CREDENTIALS_FILE', '/dev/null')
    monkeypatch.setenv('PANDA_ROOT', str(elsewhere))  # rl8: old-env-name
    monkeypatch.setenv('PANDA_RUN_ID', 'not-checked-any-more')  # rl8: old-env-name
    _set_source(monkeypatch, lambda u: [Area('uni-web', AreaStatus.COMPLETE)])
    assert cli.main(['--source', 'uni-web']) == 0
    assert list((tmp_path / 'logs').glob("*.log")) and not list((elsewhere / 'logs').glob("*.log"))


@pytest.fixture
def old_mount(tmp_path, monkeypatch):
    """Plan repo-layout §9.3 (RL13): the checked path points into tmp_path; a test creates it or not."""
    from upb_sync_core import run

    path = tmp_path / "old-mount"
    monkeypatch.setattr(run, "OLD_MOUNT_PATH", path)
    return path


def test_old_mount_path_stops_before_lock_log_and_requests(root, monkeypatch, capsys, old_mount):
    old_mount.mkdir()
    def forbidden(*a, **kw): raise AssertionError('no lock, log or request with an old mount path')
    monkeypatch.setattr(cli, '_directories_ready', forbidden)
    monkeypatch.setattr(cli.lock, 'take', forbidden)
    monkeypatch.setattr('upb_sync_core.net.transport.Transport.send', forbidden)
    assert cli.main(['--source', 'uni-web']) == 4
    err = capsys.readouterr().err
    assert err.splitlines() == ['[upb-sync][ERROR] error=old_mount_path'] and str(old_mount) not in err
    assert not list((root / 'logs').glob("*.log"))


def test_help_stays_available_with_old_mount_path(old_mount):
    old_mount.mkdir()
    assert cli.main(['--help']) == 0


def test_without_old_mount_path_the_run_starts(root, monkeypatch, old_mount):
    _set_source(monkeypatch, lambda u: [Area('uni-web', AreaStatus.COMPLETE)])
    assert cli.main(['--source', 'uni-web']) == 0


# Plan readability §8.1 (RD14): migration before credentials and requests (without a dry run, D158)

def _tree(root):
    import hashlib
    return {p.relative_to(root).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None)
            for p in sorted(root.rglob("*")) if not p.relative_to(root).as_posix().startswith(("logs", "state/.storage.lock"))}


def test_writing_run_migrates_before_credentials(root, monkeypatch):
    from helpers.legacy_storage import build
    build(root)
    monkeypatch.setenv("SYNC_CREDENTIALS_FILE", str(root / "fehlt"))
    assert cli.main(["--source", "panda"]) == 4
    lines = _log(root)
    steps = [z.get("step") or z.get("error") for z in lines]
    assert steps.index("migration_end") < steps.index("credentials_missing")
    assert json.loads((root / "state/state.json").read_text())["version"] == 2
    assert not any(z.get("method") for z in lines)


def test_unknown_state_version_exit_4(root):
    (root / "state/state.json").write_text('{"version": 7}')
    assert cli.main(["--source", "uni-web"]) == 4
    assert any(z.get("error") == "migration_failed" for z in _log(root))


# Review round 7, N7: a leftover placement journal is recovered before credentials, login and source selection

def _killed_placement(root):
    """state.json names `Kurs`, the folder was renamed to `Kurs neu` before a hard kill; the journal remained."""
    from upb_sync_core.output.log import Log
    from upb_sync_core.secret.register import SecretRegister
    from upb_sync_core.storage import state as status
    from upb_sync_core.storage.storage import Storage
    storage = Storage(root, SecretRegister(), Log.only_stderr(SecretRegister(), strict=False))
    s = status.State()
    s.manifest["courses"]["980011"] = {"path": "data/WS2026-27/Kurs", "semester": "WS2026-27", "shortname": "K",
                                       "fullname": "Kurs", "url": "https://panda.uni-paderborn.de/course/view.php?id=980011"}
    (root / "data/WS2026-27/Kurs").mkdir(parents=True)
    status.save(storage, s)
    ino = os.lstat(root / "data/WS2026-27/Kurs").st_ino
    (root / "state/placement.json").write_text(json.dumps({"version": 1, "course": 980011, "entries": [
        {"kind": "courses", "key": "980011", "path": "data/WS2026-27/Kurs", "ino": ino}]}))
    os.rename(root / "data/WS2026-27/Kurs", root / "data/WS2026-27/Kurs neu")


@pytest.mark.parametrize("source", ["panda", "paul"])
def test_placement_recovered_before_credentials_and_sources(root, monkeypatch, source):
    _killed_placement(root)
    monkeypatch.setenv("SYNC_CREDENTIALS_FILE", str(root / "fehlt"))
    if source == "paul":
        monkeypatch.setitem(cli.SOURCES, "paul", lambda: type("Q", (), {"name": "paul", "needs_credentials": False,
                                                                         "sync": lambda self, u: []})())
    cli.main(["--source", source])
    assert not (root / "state/placement.json").exists()
    state = json.loads((root / "state/state.json").read_text())
    assert state["manifest"]["courses"]["980011"]["path"] == "data/WS2026-27/Kurs neu"
    assert any(z.get("step") == "placement_recovered" for z in _log(root))


def test_placement_recovery_failure_is_reported(root):
    (root / "state/placement.json").mkdir()
    (root / "state/placement.json/x").write_text("")
    assert cli.main(["--source", "panda"]) == 4
    lines = _log(root)
    assert any(z.get("error") == "storage_write_error" and z.get("step") == "placement_recovery" for z in lines)
    assert not any(z.get("error") == "internal_error" for z in lines)


# Plan calendar-sync §7 (CS7, D117): the run records its scope; full only without source and course selection.

@pytest.mark.parametrize('arguments, scope', [
    ([], 'full'), (['--source', 'uni-web'], 'partial'), (['--source', 'panda'], 'partial'),
    (['--source', 'panda', '--course', '980011'], 'partial'),
])
def test_run_records_its_scope_cs7(root, monkeypatch, arguments, scope):
    class Stub(_Source):
        def __init__(self, course=None, **window):
            super().__init__(lambda u: [Area(self.name, AreaStatus.COMPLETE)])

    class Panda(Stub):
        name = 'panda'

    monkeypatch.setattr(cli, 'SOURCES', {'panda': Panda, 'uni-web': Stub})
    assert cli.main(arguments) == 0
    path = root / 'state' / 'state.json'
    runs = json.loads(path.read_text(encoding='utf-8'))['runs'] if path.exists() else []
    assert [r['scope'] for r in runs] == ([scope] if scope else [])


# No submissions/ (plan user-decisions §3, D154; UD9)

def test_writable_roots_without_submissions_ud9():
    assert cli.WRITABLE == ("data", "logs", "state")
    assert "submissions" not in cli.EPILOG


@pytest.mark.parametrize("present", [False, True])
def test_root_with_or_without_submissions_runs_alike_ud9(root, monkeypatch, present):
    """A root without submissions/ is no error; one with a leftover submissions/ (files, a read-only folder, a
    symlink) runs the same and the tree there stays byte-identical with its mtimes, never touched."""
    import shutil
    shutil.rmtree(root / "submissions", ignore_errors=True)
    if present:
        old = root / "submissions" / "WS2026-27" / "Kurs" / "Aufgabe"
        old.mkdir(parents=True)
        (old / "Loesung.pdf").write_bytes(b"Kopie")
        (old.parent / "gesperrt").mkdir()
        (old.parent / "gesperrt").chmod(0o555)
        (old / "link").symlink_to(root / "data")
    before = {p: (p.lstat().st_mtime_ns, None if p.is_dir() or p.is_symlink() else p.read_bytes())
              for p in (root / "submissions").rglob("*")} if present else {}

    def writes(environment):
        environment.storage.write(environment.storage.root / "data" / "x.txt", b"x")
        return [Area("uni-web", AreaStatus.COMPLETE)]

    _set_source(monkeypatch, writes)
    try:
        assert cli.main(["--source", "uni-web"]) == 0
        after = {p: (p.lstat().st_mtime_ns, None if p.is_dir() or p.is_symlink() else p.read_bytes())
                 for p in (root / "submissions").rglob("*")} if present else {}
        assert after == before
        assert not any(z.get("error") for z in _log(root))
    finally:
        if present:
            (root / "submissions" / "WS2026-27" / "Kurs" / "gesperrt").chmod(0o755)


@pytest.mark.parametrize("kind", ["dir", "file", "symlink"])
def test_old_submission_root_name_is_ignored_ud14(root, monkeypatch, kind):
    """D157: an entry with the old submission root name under the root no longer stops the run; it stays untouched."""
    old = root / "abg" "aben"
    if kind == "dir":
        old.mkdir()
        (old / "x.pdf").write_bytes(b"x")
    elif kind == "file":
        old.write_text("x")
    else:
        old.symlink_to(root / "data")
    _set_source(monkeypatch, lambda u: [Area("uni-web", AreaStatus.COMPLETE)])
    assert cli.main(["--source", "uni-web"]) == 0
    assert os.path.lexists(old) and (kind != "dir" or (old / "x.pdf").read_bytes() == b"x")
    assert not hasattr(cli, "OLD_SUBMISSIONS") and not any(z.get("error") for z in _log(root))


# No dry run (plan user-decisions §6a, D158; UD17)

def test_dry_run_option_is_an_invalid_call_ud17(root, capsys):
    assert cli.main(["--source", "uni-web", "--dry-run"]) == 4
    assert "error=invalid_call" in capsys.readouterr().err
    assert "--dry-run" not in cli._parser().format_help()


def test_run_start_has_no_comparison_and_storage_no_dry_run_ud17(root, monkeypatch):
    from upb_sync_core.storage.storage import Storage
    _set_source(monkeypatch, lambda u: [Area("uni-web", AreaStatus.COMPLETE)])
    assert cli.main(["--source", "uni-web"]) == 0
    start = next(z for z in _log(root) if z.get("step") == "run_start")
    assert "comparison" not in start
    import inspect
    assert "dry_run" not in inspect.signature(Storage).parameters and not hasattr(Storage, "planned")
    from upb_sync.sources.base import Environment
    assert "dry_run" not in Environment.__dataclass_fields__


def test_sync_removes_journaled_temp_leftovers_under_the_lock_at_start_ud20(root, monkeypatch):
    """D159 (7): every run deletes journaled `.tmp-<8 hex>` below data/ under the storage lock, before the sources; a
    look-alike without an entry stays."""
    from upb_sync_core.storage import lock as lock_module
    leftover = root / "data" / "Kurs" / ".tmp-0123abcd"
    leftover.parent.mkdir()
    leftover.write_bytes(b"halb")
    journal = root / "state" / "temp-journal"
    journal.mkdir()
    (journal / "0123456789abcdef").write_text("data/Kurs/.tmp-0123abcd\n")
    look_alike = root / "data" / "Kurs" / ".tmp-fedcba98"  # the user's own file: no journal entry (UD-R1)
    look_alike.write_bytes(b"Nutzerdatei")
    seen = []

    def check(u):
        seen.append(leftover.exists())
        return [Area("uni-web", AreaStatus.COMPLETE)]

    original = lock_module.take
    held = []
    monkeypatch.setattr(lock_module, "take", lambda *a, **kw: held.append(1) or original(*a, **kw))
    _set_source(monkeypatch, check)
    assert cli.main(["--source", "uni-web"]) == 0
    assert seen == [False] and held and not leftover.exists() and not list(journal.iterdir())
    assert look_alike.read_bytes() == b"Nutzerdatei"
    assert not (root / "state" / "temp-quarantine").exists()
    (line,) = [z for z in _log(root) if z.get("step") == "temp_cleanup"]
    assert line["count"] == 1


def _parts(root, state=None):
    folder = root / "state" / "parts"
    folder.mkdir()
    for key in ("0123456789abcdef", "fedcba9876543210"):
        (folder / f"{key}.part").write_bytes(b"roh")
    if state is not None:
        (root / "state" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    return folder


def test_sync_removes_unreferenced_parts_under_the_lock_at_start_kb2(root, monkeypatch):
    """Plan known-bugs: a raw file that no state entry references (a kill in the encoding service between its state
    commit and the unlink) goes at the start of every run under the storage lock, before the sources; a referenced
    one stays."""
    from upb_sync_core.storage import lock as lock_module
    from upb_sync_core.storage.state import VERSION
    folder = _parts(root, {"version": VERSION, "parts": {"fedcba9876543210": {"length": 3, "complete": True}}})
    seen = []

    def check(u):
        seen.append(sorted(p.name for p in folder.iterdir()))
        return [Area("uni-web", AreaStatus.COMPLETE)]

    original = lock_module.take
    held = []
    monkeypatch.setattr(lock_module, "take", lambda *a, **kw: held.append(1) or original(*a, **kw))
    _set_source(monkeypatch, check)
    assert cli.main(["--source", "uni-web"]) == 0
    assert seen == [["fedcba9876543210.part"]] and held
    (line,) = [z for z in _log(root) if z.get("step") == "part_cleanup"]
    assert line["count"] == 1


def test_blocked_sync_keeps_a_part_in_writing_kb2(root, monkeypatch):
    """The running sync writes a raw file before its state entry exists; a second sync waits for the storage lock
    and ends without touching it."""
    from upb_sync_core.storage import lock
    time_of_day = {"jetzt": 0.0}

    def sleep(s):
        time_of_day["jetzt"] += s

    monkeypatch.setattr(lock, "_clock", lambda: time_of_day["jetzt"])
    monkeypatch.setattr(lock, "_sleep", sleep)
    holder = lock.take(root)
    folder = _parts(root)
    try:
        assert cli.main(["--source", "uni-web"]) == 4
    finally:
        holder.release()
    assert sorted(p.name for p in folder.iterdir()) == ["0123456789abcdef.part", "fedcba9876543210.part"]


def test_unreadable_state_removes_no_part_kb2(root, monkeypatch):
    """Without a readable state.json nothing counts as unreferenced."""
    from upb_sync_core.storage.state import VERSION
    folder = _parts(root, {"version": VERSION, "parts": {"fedcba9876543210": {"unknown": 1}}})
    _set_source(monkeypatch, lambda u: [Area("uni-web", AreaStatus.COMPLETE)])
    cli.main(["--source", "uni-web"])
    assert sorted(p.name for p in folder.iterdir()) == ["0123456789abcdef.part", "fedcba9876543210.part"]


# OC3 (plan operator-config §3.1; D170, D171): upb-sync reads the semester window and the extra courses itself.

@pytest.mark.parametrize("env", [{"SYNC_SEMESTERS": "0"}, {"SYNC_SEMESTERS": "100"}, {"SYNC_SEMESTERS": ""},
                                 {"SYNC_EXTRA_COURSES": "synthetic-invalid-secret"}, {"SYNC_EXTRA_COURSES": "7,7"},
                                 {"SYNC_FACULTIES": "synthetic-invalid-secret"}, {"SYNC_FACULTIES": "kw, non-kw"},
                                 {"SYNC_VIDEOS": "synthetic-invalid-secret"}, {"SYNC_VIDEOS": "ON"}])
@pytest.mark.parametrize("arguments", [[], ["--source", "panda"], ["--source", "panda", "--course", "980011"]])
def test_invalid_window_exit_4_before_log_and_request_oc3(root, monkeypatch, capsys, env, arguments):
    def forbidden(*a, **kw):
        raise AssertionError("an invalid call must end before side effects")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(cli, "_directories_ready", forbidden)
    monkeypatch.setattr(cli, "load_credentials", forbidden)
    monkeypatch.setattr(cli.Transport, "send", forbidden)
    assert cli.main(arguments) == 4
    err = capsys.readouterr().err
    assert "error=invalid_call" in err and "synthetic-invalid-secret" not in err
    assert list((root / "logs").glob("*.log")) == []


@pytest.mark.parametrize("arguments", [[], ["--source", "panda"]])
def test_valid_window_arrives_at_the_panda_adapter_oc3(root, monkeypatch, arguments):
    seen = []

    class Panda:
        name = "panda"
        needs_credentials = False

        def __init__(self, **options):
            seen.append(options)

        def sync(self, u):
            return [Area("panda:course-list", AreaStatus.COMPLETE)]
    monkeypatch.setitem(cli.SOURCES, "panda", Panda)
    for name in ("paul", "uni-web"):
        monkeypatch.setitem(cli.SOURCES, name, type(name, (), {
            "name": name, "needs_credentials": False, "sync": lambda self, u, name=name: [Area(name, AreaStatus.COMPLETE)]}))
    monkeypatch.setenv("SYNC_SEMESTERS", "3")
    monkeypatch.setenv("SYNC_EXTRA_COURSES", "12,345")
    assert cli.main(arguments) == 0
    assert seen == [{"semesters": 3, "extra": frozenset({12, 345})}]


def test_window_defaults_without_variables_oc3(root, monkeypatch):
    seen = []

    class Panda:
        name = "panda"
        needs_credentials = False

        def __init__(self, **options):
            seen.append(options)

        def sync(self, u):
            return [Area("panda:course-list", AreaStatus.COMPLETE)]
    monkeypatch.setitem(cli.SOURCES, "panda", Panda)
    monkeypatch.delenv("SYNC_SEMESTERS", raising=False)
    monkeypatch.delenv("SYNC_EXTRA_COURSES", raising=False)
    assert cli.main(["--source", "panda"]) == 0
    assert cli.main(["--source", "panda", "--course", "980011"]) == 0
    assert seen == [{"semesters": 1, "extra": frozenset()}, {"course": 980011}]  # the pilot ignores the window


@pytest.mark.parametrize("value, expected", [(None, {"non-kw"}), ("", {"non-kw"}), ("kw", {"kw"}),
                                             ("kw,non-kw", {"kw", "non-kw"})])
def test_faculties_arrive_in_the_environment_of_every_source_ct14(root, monkeypatch, value, expected):
    """CT14 (plan calendar-tweaks §5.1; D342, D349): upb-sync reads SYNC_FACULTIES itself; PAUL and Uni-Web both plan
    rule events, so every source gets the selection in its environment."""
    seen = []
    for name in ("panda", "paul", "uni-web"):
        monkeypatch.setitem(cli.SOURCES, name, type(name, (), {
            "name": name, "needs_credentials": False, "__init__": lambda self, **options: None,
            "sync": lambda self, u, name=name: seen.append(u.faculties) or [Area(name, AreaStatus.COMPLETE)]}))
    if value is None:
        monkeypatch.delenv("SYNC_FACULTIES", raising=False)
    else:
        monkeypatch.setenv("SYNC_FACULTIES", value)
    assert cli.main(["--source", "uni-web"]) == 0
    assert seen == [frozenset(expected)]


@pytest.mark.parametrize("value, expected", [(None, True), ("", True), ("on", True), ("off", False)])
def test_videos_switch_arrives_in_the_environment_of_every_source_eo_f(root, monkeypatch, value, expected):
    """Plan env-options §F (D590): upb-sync reads SYNC_VIDEOS itself; every source gets it in its environment."""
    seen = []
    for name in ("panda", "paul", "uni-web"):
        monkeypatch.setitem(cli.SOURCES, name, type(name, (), {
            "name": name, "needs_credentials": False, "__init__": lambda self, **options: None,
            "sync": lambda self, u, name=name: seen.append(u.videos) or [Area(name, AreaStatus.COMPLETE)]}))
    if value is None:
        monkeypatch.delenv("SYNC_VIDEOS", raising=False)
    else:
        monkeypatch.setenv("SYNC_VIDEOS", value)
    assert cli.main(["--source", "uni-web"]) == 0
    assert seen == [expected]


def test_help_names_the_window_variables_oc3():
    result = _cli("--help")
    assert result.returncode == 0
    assert "SYNC_SEMESTERS" in result.stdout and "SYNC_EXTRA_COURSES" in result.stdout
    assert "SYNC_FACULTIES" in result.stdout  # CT14
    assert "SYNC_VIDEOS" in result.stdout  # plan env-options §F


def test_window_variables_keep_the_full_scope_oc5(root, monkeypatch):
    """OC5 (plan operator-config §3.3, D117): a run without source and course stays `full` with any window."""
    class Stub(_Source):
        def __init__(self, course=None, **window):
            super().__init__(lambda u: [Area(self.name, AreaStatus.COMPLETE)])

    class Panda(Stub):
        name = 'panda'

    monkeypatch.setattr(cli, 'SOURCES', {'panda': Panda, 'uni-web': Stub})
    monkeypatch.setenv('SYNC_SEMESTERS', '2')
    monkeypatch.setenv('SYNC_EXTRA_COURSES', '12')
    assert cli.main([]) == 0
    runs = json.loads((root / 'state' / 'state.json').read_text(encoding='utf-8'))['runs']
    assert runs[-1]['scope'] == 'full'


# OC14 (plan operator-config §6.2): the console file holds exactly the checked stderr lines.

@pytest.mark.parametrize("arguments, env", [
    (["--synthetic-option"], {}),  # an invalid call before any log
    (["--source", "uni-web"], {"SYNC_RUN_ID": "invalid"}),
    (["--source", "uni-web"], {"missing": "state"}),  # directory error before the log
])
def test_console_file_equals_stderr_before_the_log_oc14(tmp_path, arguments, env):
    from helpers.console_lines import console_lines
    root = tmp_path
    for name in ("data", "logs", "state", "config"):
        if env.get("missing") != name:
            (root / name).mkdir()
    result = _cli(*arguments, env={"SYNC_ROOT": str(root), **{k: v for k, v in env.items() if k != "missing"}})
    assert result.returncode == 4 and result.stderr
    assert console_lines(root, "sync") == result.stderr.splitlines()


def test_console_file_equals_stderr_of_a_run_oc14(root, monkeypatch, capsys):
    from helpers.console_lines import console_lines
    _set_source(monkeypatch, lambda u: [Area("uni-web", AreaStatus.COMPLETE)])
    assert cli.main(["--source", "uni-web"]) == 0
    err = capsys.readouterr().err.splitlines()
    assert any("step=run_end" in line for line in err)
    assert console_lines(root, "sync") == err


# H4 (plan deletion §4.3, D285; DEL13)

@pytest.mark.parametrize("failed, sent, hit", [(2, 10, False), (3, 20, True), (3, 40, False)])
def test_request_failure_rate_marks_every_area_of_the_source_incomplete_del13(root, monkeypatch, failed, sent, hit):
    def behavior(environment):
        for n in range(sent):
            environment.context.record_request("uni-web", failed=n < failed)
        return [Area("uni-web:table", AreaStatus.COMPLETE), Area("uni-web:deadlines", AreaStatus.COMPLETE)]

    _set_source(monkeypatch, behavior)
    assert cli.main(["--source", "uni-web"]) == (1 if hit else 0)
    lines = _log(root)
    rate = [z for z in lines if z.get("error") == "request_failure_rate" and "step" not in z]
    if not hit:
        assert not rate
        return
    assert rate == [{**rate[0], "level": "error", "source": "uni-web", "metric": "failed_requests", "value": failed,
                     "count": sent}]
    ends = [z for z in lines if z.get("step") == "area_end"]
    assert len(ends) == 2 and all((z["comparison"], z["error"]) == ("incomplete", "request_failure_rate") for z in ends)
