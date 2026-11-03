"""CLI: Hilfe, Aufruffehler, leere Adapter, fehlendes Secret, Ausnahmen, Abbruch, --dry-run."""

import json
import os
import secrets
import subprocess
import sys

import pytest

from panda_sync import cli
from panda_sync.output.errors import ErrorCode
from panda_sync.run import Area, AreaStatus


@pytest.fixture
def root(tmp_path, monkeypatch):
    for name in ("data", "abgaben", "logs", "state", "config"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("PANDA_ROOT", str(tmp_path))
    monkeypatch.setenv("PANDA_ZUGANG_DATEI", "/dev/null")
    return tmp_path


def _log(root):
    (file,) = (root / "logs").iterdir()
    return [json.loads(z) for z in file.read_text(encoding="utf-8").splitlines()]


def _cli(*arguments, env=None):
    return subprocess.run(
        [sys.executable, "-c", "import sys; from panda_sync.cli import main; sys.exit(main())", *arguments],
        capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=60,
    )


def test_help_exit_0():
    result = _cli("--help")
    assert result.returncode == 0
    assert "--quelle {panda,paul,uni-web}" in result.stdout
    assert "--dry-run" in result.stdout


def test_unknown_option_exit_4_without_echo(root):
    secret = secrets.token_hex(8)
    result = _cli(f"--passwort={secret}", env={"PANDA_ROOT": str(root)})
    assert result.returncode == 4
    assert result.stdout == ""
    assert secret not in result.stderr
    assert "ungueltiger_aufruf" in result.stderr


def test_unknown_source_exit_4(root):
    assert cli.main(["--quelle", "moodle"]) == 4


def test_not_implemented_adapter_exit_1(root, capsys, monkeypatch):
    from panda_sync.sources.base import EmptySource
    class Placeholder(EmptySource):
        name="uni-web"
    monkeypatch.setitem(cli.SOURCES,"uni-web",Placeholder)
    assert cli.main(["--quelle", "uni-web"]) == 1
    lines = _log(root)
    assert any(z.get("fehler") == ErrorCode.NOT_IMPLEMENTED for z in lines)
    assert capsys.readouterr().out == ""
    assert (root / "state" / "state.json").exists()


@pytest.mark.parametrize("quelle", [[], ["--quelle", "panda"], ["--quelle", "paul"]])
def test_without_secret_exit_4_before_each_request(root, quelle, monkeypatch):
    def no_net(*a, **kw):
        raise AssertionError("Request trotz fehlendem Secret")

    monkeypatch.setattr("panda_sync.net.transport.Transport.send", no_net)
    assert cli.main(quelle) == 4
    assert any(z.get("fehler") == ErrorCode.CREDENTIALS_MISSING for z in _log(root))
    assert not (root / "state" / "state.json").exists()


def test_with_secret_login_error_exit_1(root, monkeypatch, tmp_path_factory):
    from panda_sync.net.response import NetError

    def timeout(*a, **kw):
        raise NetError("timeout")

    monkeypatch.setattr("panda_sync.net.transport.Transport.send", timeout)
    file = tmp_path_factory.mktemp("secret") / "uni_zugang"
    file.write_text(f"benutzer=nutzer\npasswort={secrets.token_hex(10)}\n", encoding="utf-8")
    monkeypatch.setenv("PANDA_ZUGANG_DATEI", str(file))
    assert cli.main(["--quelle", "panda"]) == 1
    assert any(z.get("fehler") == ErrorCode.LOGIN_FAILED and z.get("quelle") == "panda" for z in _log(root))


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
    assert cli.main(["--quelle", "uni-web"]) == 1
    content = next((root / "logs").iterdir()).read_text(encoding="utf-8")
    assert secret not in content and secret not in capsys.readouterr().err
    assert any(z.get("fehler") == ErrorCode.INTERNAL_ERROR and z["ort"].endswith(":raises") for z in _log(root))


@pytest.mark.parametrize(
    "status, expected", [(AreaStatus.COMPLETE, 0), (AreaStatus.DEFERRED, 2), (AreaStatus.INCOMPLETE, 1)]
)
def test_exit_from_areas(root, monkeypatch, status, expected):
    _set_source(monkeypatch, lambda u: [Area("uni-web", status)])
    assert cli.main(["--quelle", "uni-web"]) == expected


@pytest.mark.parametrize("error", [ErrorCode.LOGIN_FAILED, ErrorCode.PASSWORD_EXPIRED])
def test_abort_exit_1_with_error_code(root, monkeypatch, error):
    def aborts(environment):
        environment.context.abort(error)
        return [Area("uni-web", AreaStatus.COMPLETE)]

    _set_source(monkeypatch, aborts)
    assert cli.main(["--quelle", "uni-web"]) == 1
    assert any(z.get("fehler") == error for z in _log(root))


def test_dry_run_writes_nothing(root, monkeypatch):
    def writes(environment):
        environment.storage.write(environment.storage.root / "data" / "x.txt", b"x")
        return [Area("uni-web", AreaStatus.COMPLETE)]

    _set_source(monkeypatch, writes)
    (root / "state" / ".sperre").write_bytes(b"")  # Ablagesperre vorab angelegt (Plan Medien-zweistufig M17)
    assert cli.main(["--quelle", "uni-web", "--dry-run"]) == 0
    assert list((root / "data").iterdir()) == []
    assert [p.name for p in (root / "state").iterdir()] == [".sperre"]
    assert (root / "state" / ".sperre").read_bytes() == b""


@pytest.mark.parametrize("name", ["data", "abgaben", "logs", "state", "config"])
def test_missing_directory_is_preparation_error_4(root, capsys, name):
    (root / name).rmdir()
    assert cli.main(["--quelle", "uni-web"]) == 4
    error = capsys.readouterr().err
    assert f"schritt=pruefe_{name}" in error and "fehler=verzeichnis_fehlt" in error
    assert "interner_fehler" not in error


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignoriert Dateirechte")
@pytest.mark.parametrize("name", ["data", "abgaben", "logs", "state"])
def test_not_writable_directory_is_preparation_error_4(root, capsys, name):
    (root / name).chmod(0o555)
    try:
        assert cli.main(["--quelle", "uni-web"]) == 4
    finally:
        (root / name).chmod(0o755)
    error = capsys.readouterr().err
    assert f"schritt=pruefe_{name}" in error and "fehler=verzeichnis_nicht_beschreibbar" in error
    assert "interner_fehler" not in error


def test_config_must_only_be_readable(root):
    (root / "config").chmod(0o555)
    try:
        assert cli.main(["--quelle", "uni-web"]) == 1  # Quellenfehler, kein Vorbereitungsfehler
    finally:
        (root / "config").chmod(0o755)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignoriert Dateirechte")
def test_not_readable_config_is_preparation_error_4(root, capsys):
    (root / "config").chmod(0o000)
    try:
        assert cli.main(["--quelle", "uni-web"]) == 4
    finally:
        (root / "config").chmod(0o755)
    assert "schritt=pruefe_config fehler=verzeichnis_nicht_lesbar" in capsys.readouterr().err


@pytest.mark.parametrize("arguments", [
    ["--kurs", "980011"], ["--quelle", "paul", "--kurs", "980011"],
    ["--quelle", "uni-web", "--kurs", "980011"],
    *[["--quelle", "panda", "--kurs", val] for val in ("0", "-1", "1.5", "Titel", "", "+2", "１２")],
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
        def __init__(self, *, kurs):
            assert kurs == 980011
        def sync(self, u):
            return [Area("panda:kursliste", AreaStatus.COMPLETE)]
    monkeypatch.setitem(cli.SOURCES, "panda", Panda)
    assert cli.main(["--quelle", "panda", "--kurs", "980011"]) == 0


@pytest.mark.parametrize('val', ['PrivaterSynthetischerWert', '', '0123456789abcdeF'])
def test_unchecked_run_id_before_each_side_effect(monkeypatch, val):
    monkeypatch.setenv('PANDA_LAUF_ID', val)
    def forbidden(*a, **kw): raise AssertionError('Keine Seiteneffekte')
    monkeypatch.setattr(cli, '_directories_ready', forbidden)
    assert cli.main(['--quelle', 'uni-web']) == 4


def test_explicit_run_id_in_log(root, monkeypatch):
    monkeypatch.setenv('PANDA_LAUF_ID', 'fedcba9876543210')
    _set_source(monkeypatch, lambda u: [Area('uni-web', AreaStatus.COMPLETE)])
    assert cli.main(['--quelle', 'uni-web']) == 0
    assert {z['lauf'] for z in _log(root)} == {'fedcba9876543210'}


def test_operator_env_mode_loads_exact_values(root, monkeypatch, tmp_path):
    file=tmp_path/'operator.env'
    file.write_text('IMT_USER="synthetic-user"\nIMT_PASS="synthetic-$$-pass"\n')
    monkeypatch.setenv('PANDA_ZUGANG_DATEI',str(file))
    monkeypatch.setenv('PANDA_ZUGANG_FORMAT','operator-env')
    class Source:
        name='panda'
        needs_credentials=True
        def sync(self,u):
            assert u.credentials.user=='synthetic-user'
            assert u.credentials.user_password=='synthetic-$-pass'
            return [Area('panda',AreaStatus.COMPLETE)]
    monkeypatch.setitem(cli.SOURCES,'panda',Source)
    assert cli.main(['--quelle','panda'])==0


def test_operator_env_invalid_before_transport(root, monkeypatch, tmp_path):
    file=tmp_path/'operator.env';file.write_text('IMT_USER="synthetic-user"\nIMT_PASS="${HOME}"\n')
    monkeypatch.setenv('PANDA_ZUGANG_DATEI',str(file))
    monkeypatch.setenv('PANDA_ZUGANG_FORMAT','operator-env')
    def forbidden(*a,**kw):raise AssertionError('Request trotz ungültiger Operator-Eingabe')
    monkeypatch.setattr('panda_sync.net.transport.Transport.send',forbidden)
    assert cli.main(['--quelle','panda'])==4


# Ablagesperre je Lauf (Plan Medien-zweistufig §5, M7)

def _tree(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


@pytest.mark.parametrize("dry", [False, True])
def test_occupied_storage_lock_exit_4_after_ten_minutes_before_log_and_request(root, monkeypatch, capsys, dry):
    from panda_sync.storage import lock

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
        assert cli.main(["--quelle", "uni-web", *(["--dry-run"] if dry else [])]) == 4
    finally:
        holder.release()
    assert time_of_day["jetzt"] == 600 and time_of_day["schlaefe"] == 600
    assert _tree(root) == before  # Δ0: kein Log, kein State
    assert "fehler=ablage_gesperrt" in capsys.readouterr().err


def test_sync_waits_only_the_duration_one_takeover(root, monkeypatch):
    from panda_sync.storage import lock

    holder = lock.take(root)
    time_of_day = {"jetzt": 0.0}

    def sleep(s):
        time_of_day["jetzt"] += s
        if time_of_day["jetzt"] >= 3:  # der Dienst gibt nach seinem Commit frei
            holder.release()

    monkeypatch.setattr(lock, "_clock", lambda: time_of_day["jetzt"])
    monkeypatch.setattr(lock, "_sleep", sleep)
    _set_source(monkeypatch, lambda u: [Area("uni-web", AreaStatus.COMPLETE)])
    assert cli.main(["--quelle", "uni-web"]) == 0
    assert time_of_day["jetzt"] == 3


@pytest.mark.parametrize("dry", [False, True])
def test_run_holds_storage_lock_until_end(root, monkeypatch, dry):
    from panda_sync.storage import lock

    held = []

    def check(u):
        with pytest.raises(lock.Blocked):
            lock.take(root, wait_time=0)
        held.append(True)
        return [Area("uni-web", AreaStatus.COMPLETE)]

    _set_source(monkeypatch, check)
    assert cli.main(["--quelle", "uni-web", *(["--dry-run"] if dry else [])]) == 0
    assert held == [True]
    lock.take(root, wait_time=0).release()  # nach dem Lauf frei


# Kodierstand im CLI-Lauf (Plan Medien-zweistufig §7.2, §7.3; M5, M6)

def test_pending_files_per_course_logged(root, monkeypatch):
    class Panda:
        name = "panda"
        needs_credentials = False

        def __init__(self):
            self.confirmed_files = {}
            self.pending_files = {}

        def sync(self, u):
            self.confirmed_files = {980011: {root / "data/a.pdf"}}
            self.pending_files = {980011: {root / "data/v.mp4", root / "data/w.mp4"}}
            return [Area("panda:kursliste", AreaStatus.COMPLETE)]

    monkeypatch.setitem(cli.SOURCES, "panda", Panda)
    assert cli.main(["--quelle", "panda"]) == 0
    (z,) = [z for z in _log(root) if z.get("kennzahl") == "kodierung_ausstehend"]
    assert (z["ids"], z["wert"], z["quelle"]) == ([980011], 2, "panda")


@pytest.mark.parametrize("quelle", ["uni-web", "paul"])
def test_paul_or_uniweb_run_lets_reported_marker_byte_identical(root, monkeypatch, tmp_path_factory, quelle):
    """MZ-R3: nur PANDA-Läufe setzen `kodiermeldungen` (Plan Medien-zweistufig §4.3a)."""
    from panda_sync.storage import state as status
    from panda_sync.storage.storage import Storage
    from panda_sync.output.log import Log
    from panda_sync.secret.register import SecretRegister
    from panda_sync.net.response import NetError

    r = SecretRegister()
    a = Storage(root, r, Log.only_stderr(r, strict=True))
    status.save(a, status.State(kodiermeldungen={"980011": {"epoche": "e" * 32, "nr": 1}}))
    d = status.newer_service_state()
    d["epoche"] = "e" * 32
    d["verworfen"] = [{"nr": 2, "auftrag": "a" * 16, "kurs": 980011, "cmid": None, "fehler": "ffmpeg_fehler",
                       "zeit": "2026-11-03T09:00:00.000000Z"}]
    d["naechste_nr"] = 3
    status.save_service_state(a, d)

    def marker():
        unparsed = json.loads((root / "state/state.json").read_text(encoding="utf-8"))
        return json.dumps(unparsed["kodiermeldungen"], sort_keys=True).encode()

    before = marker()
    # Produktive Quelle; das Netz scheitert, der Lauf endet trotzdem regulär.
    monkeypatch.setattr("panda_sync.net.transport.Transport.send",
                        lambda *a, **kw: (_ for _ in ()).throw(NetError("timeout")))
    credentials = tmp_path_factory.mktemp("secret") / "uni_zugang"
    credentials.write_text(f"benutzer=nutzer\npasswort={secrets.token_hex(10)}\n", encoding="utf-8")
    monkeypatch.setenv("PANDA_ZUGANG_DATEI", str(credentials))
    assert cli.main(["--quelle", quelle]) == 1
    assert marker() == before
    assert any(z.get("schritt") == "lauf_ende" for z in _log(root))
    assert not any(z.get("schritt") in ("kodierung_stand", "kodierung_meldung") for z in _log(root))
