"""OC15 (plan operator-config §6, D175, D176, OC-R1, OC-R4): no channel of Python writes a secret, from the first line.

Each case runs an entry point as a subprocess (`helpers.guard_cases`) that leaks a synthetic secret through exceptions
(main thread, threads, unraisable, interpreter exit), warnings (also ResourceWarning and a warning class named after
the secret) and logging (before, in and after the run, at exit; logger names with the secret; forged and injected
module names). stdout, stderr and every file below the root are scanned raw, Base64, hex and URL-encoded.
"""

import os
import re
import secrets
import subprocess
import sys

import pytest

from helpers.paths import TESTS
from helpers.secret_scan import Scanner, _hit, _variants

LINE = re.compile(r"\[upb-sync\]\[(INFO|WARN|ERROR)\] [a-z_]+=\S+( [a-z_]+=\S+)*")


def _run(tmp_path, case):
    secret = "SYNTHETIC-" + secrets.token_hex(12)
    root = tmp_path / "root"
    for name in ("data", "logs", "state", "config"):
        (root / name).mkdir(parents=True)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    env = {**os.environ, "SYNC_ROOT": str(root), "GUARD_SECRET": secret, "GUARD_CASE": case,
           "GUARD_TMP": str(scratch), "SYNC_CREDENTIALS_FILE": "/dev/null"}
    variants = _variants(secret) | _variants(secret.replace("-", "_"))
    command = [sys.executable, "-c",
               f"import sys; sys.path.insert(0, {str(TESTS)!r}); from helpers.guard_cases import main; sys.exit(main())"]
    with Scanner(root, variants) as scanner:
        result = subprocess.run(command, env=env, cwd=root, capture_output=True, timeout=120)
    return result, variants, scanner.match


@pytest.mark.parametrize("case", ["start-before-log", "cli-before-log"])
def test_exception_before_any_log(tmp_path, case):
    result, variants, files = _run(tmp_path, case)
    assert not _hit(result.stdout, variants) and not _hit(result.stderr, variants) and files == []
    lines = result.stderr.decode().splitlines()
    assert lines == ["[upb-sync][ERROR] error=internal_error location=other:exception"], lines
    assert result.returncode == 1


def test_every_channel_before_in_and_after_the_run_and_at_exit(tmp_path):
    result, variants, files = _run(tmp_path, "run")
    stderr = result.stderr.decode()
    assert not _hit(result.stdout, variants) and not _hit(result.stderr, variants) and files == [], stderr[-3000:]
    lines = stderr.splitlines()
    assert lines and all(LINE.fullmatch(line) for line in lines), [l for l in lines if not LINE.fullmatch(l)]
    joined = "\n".join(lines)
    for expected in ("error=library_log location=root:log", "error=library_log location=httpx:log",
                     "error=library_log location=other:log", "error=python_warning location=builtins:UserWarning",
                     "error=python_warning location=other:warning",
                     "error=python_warning location=builtins:ResourceWarning",
                     "error=internal_error location=upb_sync_core:exception",
                     "error=internal_error location=other:exception"):
        assert expected in joined, expected
    assert "SYNTHETIC_MODULE_SECRET" not in joined and "SYNTHETIC_EXCEPTION_SECRET" not in joined
    # before the run, at exit and after it: the same lines; the end exception goes through the guard
    assert lines[-1].startswith("[upb-sync][") and result.returncode == 1
    from helpers.console_lines import console_lines
    assert console_lines(tmp_path / "root", "sync") == lines  # OC15: the console file holds the same checked lines


def test_without_guards_logging_leaks_reproduction_oc_r1(tmp_path):
    """Codex review round 1, OC-R1: replacing the channels alone leaves `logging` → this is the finding the guards fix."""
    result, variants, _ = _run(tmp_path, "without-guards")
    assert _hit(result.stderr, variants)


def _script(name):
    import importlib.util
    from helpers.paths import SYNC_SCRIPTS
    spec = importlib.util.spec_from_file_location(name, SYNC_SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _First(Exception):
    pass


@pytest.mark.parametrize("entry", ["upb_sync.cli", "upb_sync.scheduler", "start_sync", "live_check", "upb_sync_encode_videos.encoding_service",
                                   "upb_sync_calendar_sync.service", "upb_sync_util.validate_env",
                                   "upb_sync_util.initialize_storage"])
def test_every_entry_point_installs_the_guards_first(monkeypatch, entry):
    """Plan operator-config §6.2, §6.3: the guards before anything else (arguments, environment, files)."""
    import importlib
    module = _script(entry) if "." not in entry else importlib.import_module(entry)

    def first(*args, **kwargs):
        raise _First
    monkeypatch.setattr(module, "install_guards", first)
    with pytest.raises(_First):
        module.main(["--synthetic-invalid-argument"])


# Codex review round 2, OCR-R5: a run channel whose log write fails must not let Python print the exception.

FAILING_LOG = """
import os, sys, threading, types, warnings
from pathlib import Path
from upb_sync_core.output import log as logmod
from upb_sync_core.secret.register import SecretRegister
secret = os.environ["GUARD_SECRET"]
logmod.install_guards()
log = logmod.Log.open_in(Path(os.environ["GUARD_TMP"]), SecretRegister(), strict=False)
class Broken:
    def write(self, text):
        raise OSError(28, "No space left on device")
    def flush(self):
        pass
    def close(self):
        pass
log._file = Broken()
logmod.install_error_channels(log)
case = os.environ["GUARD_CASE"]
if case == "thread":
    def fail():
        raise ValueError(f"thread {secret}")
    t = threading.Thread(target=fail); t.start(); t.join()
elif case == "unraisable":
    class Leaky:
        def __del__(self):
            raise ValueError(f"del {secret}")
    Leaky()
elif case == "warning":
    warnings.simplefilter("always")
    warnings.showwarning = logmod._show_warning
    warnings.warn(f"warn {secret}")
raise RuntimeError(f"main {secret}")
"""


@pytest.mark.parametrize("case", ["main", "thread", "unraisable", "warning"])
def test_run_channels_with_a_failing_log_never_print_the_exception_ocr_r5(tmp_path, case):
    secret = "SYNTHETIC-" + secrets.token_hex(12)
    env = {**os.environ, "GUARD_SECRET": secret, "GUARD_CASE": case, "GUARD_TMP": str(tmp_path),
           "SYNC_ROOT": str(tmp_path)}
    result = subprocess.run([sys.executable, "-c", FAILING_LOG], env=env, capture_output=True, timeout=60)
    variants = _variants(secret)
    assert not _hit(result.stdout, variants) and not _hit(result.stderr, variants), result.stderr.decode()[-2000:]
    lines = result.stderr.decode().splitlines()
    assert lines and all(LINE.fullmatch(line) for line in lines), lines
    assert "Traceback" not in result.stderr.decode() and "Error in sys.excepthook" not in result.stderr.decode()
    assert lines[-1] == "[upb-sync][ERROR] error=internal_error location=other:exception"
    assert len(lines) == (1 if case == "main" else 2)
