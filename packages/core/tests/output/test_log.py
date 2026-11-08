"""Log: allowlist, secret filter as second line, output targets."""

import io
import json
import logging
import secrets
import sys
import threading
import warnings

import pytest

from upb_sync_core.output import log as logmod
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log, LogFieldInadmissible
from upb_sync_core.secret.register import SecretRegister


@pytest.fixture
def register():
    return SecretRegister()


@pytest.fixture
def stderr():
    return io.StringIO()


def _lines(path):
    return [json.loads(z) for z in path.read_text(encoding="utf-8").splitlines()]


def test_writes_json_lines_with_time_and_run(tmp_path, register, stderr):
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(rule="P4", method="GET", host="panda.uni-paderborn.de", ids=[7], status=200)
    log.close()
    (file,) = tmp_path.iterdir()
    assert file.name.endswith(".log")
    (line,) = _lines(file)
    assert line["rule"] == "P4"
    assert line["ids"] == [7]
    assert line["run"] == log.run
    assert line["time"].endswith("Z")
    assert "P4" in stderr.getvalue()


def test_unknown_field_in_test_is_error(tmp_path, register, stderr):
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    with pytest.raises(LogFieldInadmissible):
        log.event(nachricht="freier Text")


def test_unknown_field_in_operation_discarded(tmp_path, register, stderr):
    log = Log.open_in(tmp_path, register, strict=False, stderr=stderr)
    log.event(rule="P3", nachricht="freier Text")
    log.close()
    lines = _lines(next(tmp_path.iterdir()))
    assert all("nachricht" not in z for z in lines)
    assert any(z.get("error") == ErrorCode.LOG_FIELD_INADMISSIBLE for z in lines)
    assert any(z.get("rule") == "P3" for z in lines)


@pytest.mark.parametrize(
    "fields",
    [
        {"ids": ["7"]},
        {"ids": [True]},
        {"error": "irgendwas_freies"},
        {"location": "freier text"},
        {"host": "evil.example.org"},
        {"rule": "X9"},
        {"status": "200"},
        {"level": "laut"},
        {"time": "2026-01-01T00:00:00Z"},
    ],
)
def test_invalid_values(tmp_path, register, stderr, fields):
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    with pytest.raises(LogFieldInadmissible):
        log.event(**fields)


def test_secret_in_line_is_filtered(tmp_path, register, stderr):
    secret = "step" + secrets.token_hex(6)
    register.remember(secret)
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(step=secret)
    log.close()
    content = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert secret not in content
    assert secret not in stderr.getvalue()
    assert json.loads(content)["error"] == ErrorCode.SECRET_FILTERED



@pytest.mark.parametrize("field,value", [("step", "deleted"), ("comparison", "course"), ("ids", [61860])])
def test_filtered_line_names_the_matching_field_d372(tmp_path, register, stderr, field, value):
    """Field run 2026-11-08: eight `secret_filtered` lines without any hint; the line names the field whose value the
    register matched (a fixed field name, never the value), so the operator can tell which line was dropped."""
    register.remember("deleted" if field == "step" else "course" if field == "comparison" else "61860")
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(step="deleted" if field != "step" else value, source="panda", ids=[61860] if field == "ids" else [1],
              comparison="course", count=3)
    log.close()
    (line,) = _lines(next(tmp_path.iterdir()))
    assert line["error"] == ErrorCode.SECRET_FILTERED and line["comparison"] == field
    assert set(line) == {"time", "run", "level", "error", "comparison"}


def test_filtered_line_omits_a_field_name_the_register_matches_d372(tmp_path, register, stderr):
    register.remember("step")
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(step="step_x")
    log.close()
    (line,) = _lines(next(tmp_path.iterdir()))
    assert line["error"] == ErrorCode.SECRET_FILTERED and "comparison" not in line


@pytest.mark.parametrize("second", ["comparison=step", '"comparison": "step"'])
def test_filtered_line_is_checked_again_with_its_field_name_ff_r1(tmp_path, register, stderr, second):
    """Codex review round 1, FF-R1: the replacement line with `comparison` is checked again in JSON and compact form;
    a hit drops the field instead of writing a second secret."""
    register.remember("deleted")
    register.remember(second)
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(step="deleted")
    log.close()
    content = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    (line,) = _lines(next(tmp_path.iterdir()))
    assert line["error"] == ErrorCode.SECRET_FILTERED and "comparison" not in line
    assert second not in content and second not in stderr.getvalue()


def test_a_hit_in_the_shared_prefix_names_no_field_ff_r2(tmp_path, register, stderr):
    """FF-R2: `[upb-sync][INFO]` belongs to no field; a hit only there gives no `comparison` (before: `time`)."""
    register.remember("INFO")
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(step="plain_step")
    log.close()
    (line,) = _lines(next(tmp_path.iterdir()))
    assert line["error"] == ErrorCode.SECRET_FILTERED and "comparison" not in line

def test_library_logging_is_tamed(tmp_path, register, stderr):
    secret = secrets.token_hex(10)
    register.remember(secret)
    foreign = io.StringIO()
    foreign_handler = logging.StreamHandler(foreign)
    for name in ("httpx", "httpcore", ""):
        logging.getLogger(name).addHandler(foreign_handler)
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    try:
        logmod.tame_libraries(log)
        logging.getLogger("httpx").warning("token=%s", secret)
        logging.getLogger("httpcore.connection").error("fehler " + secret)
    finally:
        logmod.untame_libraries()
        log.close()
    assert foreign.getvalue() == ""
    content = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert secret not in content
    lines = _lines(next(tmp_path.iterdir()))
    assert {z["location"] for z in lines} == {"httpx:log", "httpcore:log"}  # first segment only (OC-R4)
    assert all(z["error"] == ErrorCode.LIBRARY_LOG for z in lines)


def test_error_channels_log_only_class_and_location(tmp_path, register, stderr):
    secret = secrets.token_hex(10)
    register.remember(secret)
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    old = (sys.excepthook, threading.excepthook, warnings.showwarning)
    try:
        logmod.install_error_channels(log)
        try:
            raise ValueError(secret)
        except ValueError:
            sys.excepthook(*sys.exc_info())
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            warnings.showwarning = logmod._show_warning  # catch_warnings resets
            warnings.warn(secret, UserWarning)
    finally:
        sys.excepthook, threading.excepthook, warnings.showwarning = old
        log.close()
    content = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert secret not in content
    lines = _lines(next(tmp_path.iterdir()))
    assert lines[0]["error"] == ErrorCode.INTERNAL_ERROR
    assert lines[0]["location"] == "other:exception"  # a test module is no own source (OC-R4)
    assert lines[1]["error"] == ErrorCode.PYTHON_WARNING
    assert lines[1]["location"] == "builtins:UserWarning"


def test_contract_names_ec7(tmp_path, register, stderr):
    """Plan english-contracts EC7: field names, levels, compact line, strict mode, fallbacks."""
    from upb_sync_core.output.errors import OTHER_EXCEPTION

    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(level="error", error=ErrorCode.INVALID_CALL)
    log.event(level="warning", step="check_env", comparison="sync_source")
    log.event(step="net_completion", source="panda", metric="requests", value=1, count=0, rule="P1",
              method="GET", duration_ms=3, location="m:f")
    with pytest.raises(LogFieldInadmissible):
        log.event(fehler="invalid_call")
    log.close()
    lines = _lines(next(tmp_path.iterdir()))
    allowed = {"time", "run", "level", "source", "step", "rule", "method", "host", "ids", "status", "duration_ms",
               "bytes", "error", "location", "metric", "value", "comparison", "count"}
    assert all(set(z) <= allowed for z in lines)
    assert [z["level"] for z in lines] == ["error", "warning", "info"]
    assert stderr.getvalue().splitlines()[0] == "[upb-sync][ERROR] error=invalid_call"
    assert OTHER_EXCEPTION == "other:exception"  # the fallback since plan operator-config §6.3 (was unknown:unknown)
    with pytest.raises(LogFieldInadmissible) as info:
        Log.only_stderr(register, strict=True, stderr=io.StringIO()).event(unbekannt=1)
    assert info.value.args == ("unknown",)
    service = Log.open_in(tmp_path / "s", register, strict=True, stderr=io.StringIO(), prefix="encoding-")
    service.close()
    assert next((tmp_path / "s").iterdir()).name.startswith("encoding-")


# Plan ops-diagnostics OD10: new allowlist fields, all values from fixed lists or patterns.

SHA1 = "0123456789abcdef0123456789abcdef01234567"


@pytest.mark.parametrize("fields", [
    {"version": "0.1.0", "commit": SHA1}, {"version": "unknown", "commit": "unknown"},
    {"version": "1.0+local!2-rc", "commit": "ab" * 32},
    {"video_preset": "veryslow", "video_threads": "auto"}, {"video_preset": "medium", "video_threads": "1"},
    *({"file_class": c} for c in ("pdf", "html", "text", "office", "image", "video", "audio", "archive", "code",
                                  "none", "other")),
])
def test_new_fields_admitted(tmp_path, register, stderr, fields):
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(step="service_start", **fields)
    log.close()
    (line,) = _lines(next(tmp_path.iterdir()))
    assert {k: line[k] for k in fields} == fields


INVALID_NEW = [
    {"commit": SHA1.upper()}, {"commit": SHA1[:39]}, {"commit": SHA1 + "a"}, {"commit": "refs/heads/main"},
    {"commit": 1}, {"version": "0.1 beta"}, {"version": ""}, {"version": "v" * 41}, {"file_class": "exe"},
    {"file_class": "PDF"}, {"video_preset": "slow"}, {"video_threads": 1}, {"video_threads": "2"},
]


@pytest.mark.parametrize("fields", INVALID_NEW)
def test_new_fields_rejected_strict(tmp_path, register, stderr, fields):
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    with pytest.raises(LogFieldInadmissible):
        log.event(step="service_start", **fields)


@pytest.mark.parametrize("fields", INVALID_NEW)
def test_new_fields_discarded_in_operation(tmp_path, register, stderr, fields):
    log = Log.open_in(tmp_path, register, strict=False, stderr=stderr)
    log.event(step="service_start", **fields)
    log.close()
    first, second = _lines(next(tmp_path.iterdir()))
    assert not set(fields) & first.keys() and first["step"] == "service_start"
    assert second["error"] == "log_field_inadmissible"


def test_quiz_submission_values_fit_the_allowlist():
    """Plan quiz-submissions §6 (QS13): the new step, comparison and metric values pass the field checker."""
    from upb_sync_core.output.log import CHECKER

    for value in ("attempt_open", "review_not_allowed", "redirect", "attempts_skipped", "attempts_none",
                  "attempts_unknown"):
        assert CHECKER["comparison"](value), value
    for value in ("quiz_review", "my_submission_cleanup"):
        assert CHECKER["step"](value), value
    assert CHECKER["metric"]("reviews_written")


def test_user_decisions_values_fit_the_allowlist():
    """Plan user-decisions UD13 (D155, D156, D159): the new step, comparison and metric values pass the field
    checker."""
    from upb_sync_core.output.log import CHECKER

    for value in ("review_unchanged", "not_regular", "state_full"):
        assert CHECKER["comparison"](value), value
    for value in ("review_files", "temp_cleanup", "encoding_work_foreign"):
        assert CHECKER["step"](value), value
    assert CHECKER["metric"]("reviews_unchanged")



# OC15 part (plan operator-config §6.3; D176, OC-R1): guards from the first line of every entry point.

@pytest.fixture
def guarded(capsys):
    """install_guards, and afterwards every channel and the root logger as before."""
    root = logging.getLogger()
    old = (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning, logging.lastResort,
           list(root.handlers), root.level)
    logmod.install_guards()
    yield capsys
    (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning, logging.lastResort,
     handlers, level) = old
    for h in list(root.handlers):
        root.removeHandler(h)
    for h in handlers:
        root.addHandler(h)
    root.setLevel(level)


def _err(capsys):
    captured = capsys.readouterr()
    assert captured.out == ""
    return captured.err.splitlines()


def test_guards_write_only_fixed_lines(guarded):
    import httpx
    secret = "SYNTHETIC-" + secrets.token_hex(10)
    try:
        raise ValueError(secret)
    except ValueError:
        sys.excepthook(*sys.exc_info())
    try:
        raise RuntimeError(secret)
    except RuntimeError as exc:
        threading.excepthook(threading.ExceptHookArgs((RuntimeError, exc, exc.__traceback__, None)))
        request = httpx.Request("GET", f"https://panda.uni-paderborn.de/x?sesskey={secret}")
        sys.unraisablehook(type("Args", (), {"exc_type": RuntimeError, "exc_value": exc,
                                             "exc_traceback": exc.__traceback__, "err_msg": secret,
                                             "object": request})())
    warnings.showwarning(f"warnung {secret}", UserWarning, f"/tmp/{secret}.py", 1)
    lines = _err(guarded)
    assert lines == ["[upb-sync][ERROR] error=internal_error location=other:exception"] * 3 + [
        "[upb-sync][WARN] error=python_warning location=builtins:UserWarning"]


def test_guards_take_logging_without_a_handler_and_last_resort(guarded):
    secret = "SYNTHETIC-" + secrets.token_hex(10)
    root = logging.getLogger()
    logmod.install_guards()  # again: pytest adds its capture handlers after the fixture
    assert logging.lastResort is None and [type(h) for h in root.handlers] == [logmod._GuardHandler]
    logging.warning("root %s", secret)
    logging.getLogger("httpx").error("token " + secret)
    logging.getLogger(f"httpx.{secret}").warning("x")
    logging.getLogger(secret).warning("x")
    try:
        raise ValueError(secret)
    except ValueError:
        logging.getLogger("yt_dlp").exception("y %s", secret)
    assert [type(h) for h in root.handlers] == [logmod._GuardHandler]  # basicConfig did not add a handler
    assert _err(guarded) == [
        "[upb-sync][WARN] error=library_log location=root:log",
        "[upb-sync][ERROR] error=library_log location=httpx:log",
        "[upb-sync][WARN] error=library_log location=httpx:log",
        "[upb-sync][WARN] error=library_log location=other:log",
        "[upb-sync][ERROR] error=library_log location=yt_dlp:log"]


def test_tame_and_untame_keep_the_guard(guarded, tmp_path, register, stderr):
    root = logging.getLogger()
    logmod.install_guards()
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    try:
        logmod.tame_libraries(log)
        assert [type(h) for h in root.handlers] == [logmod._DiscardingHandler]
        logging.getLogger("httpx").warning("im Lauf")
    finally:
        logmod.untame_libraries()
        log.close()
    assert [type(h) for h in root.handlers] == [logmod._GuardHandler] and logging.lastResort is None
    logging.getLogger("httpx").warning("nach dem Lauf")
    assert _err(guarded) == ["[upb-sync][WARN] error=library_log location=httpx:log"]
    assert [z["location"] for z in _lines(next(tmp_path.iterdir()))] == ["httpx:log"]


def test_run_channels_return_to_the_guards(guarded, tmp_path, register, stderr):
    guards = (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning)
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    old = (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning)
    logmod.install_error_channels(log)
    assert sys.unraisablehook is logmod._unraisablehook
    (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning) = old
    log.close()
    assert (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning) == guards


def test_lines_of_the_deletion_phase_are_strictly_valid_del23(tmp_path):
    """Plan deletion §8 (D292): every new line passes the strict allowlist; no path is a field."""
    import io as _io
    from upb_sync_core.output.log import Log as _Log
    from upb_sync_core.secret.register import SecretRegister as _Register

    log = _Log.open_in(tmp_path, _Register(), strict=True, stderr=_io.StringIO())
    log.event(step="deleted", source="panda", ids=[980011], comparison="file", count=3)
    log.event(step="deleted", ids=[], comparison="semester", count=1)
    log.event(level="warning", step="deletion_deferred", error="deletion_deferred", source="panda", ids=[980011],
              comparison="h2", metric="panda_ics_events", value=3, count=5)
    log.event(step="deletion_confirmed", source="panda", ids=[980011], comparison="mass", count=5)
    log.event(step="deletion_skipped", ids=[980011], comparison="foreign_content", count=1)
    log.event(level="error", step="delete", error="os_error", ids=[980011])
    log.event(level="error", source="panda", error="request_failure_rate", metric="failed_requests", value=3,
              count=20)
    log.close()
    lines = next(tmp_path.iterdir()).read_text().splitlines()
    assert len(lines) == 7 and "data/" not in "".join(lines)


# SCH16 (plan scheduler §4.7): `at`, an UTC instant in seconds, after `count`.

@pytest.mark.parametrize("value", ["2026-11-09T02:00:00Z", "1999-12-31T23:59:59Z"])
def test_at_admitted(tmp_path, register, stderr, value):
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(step="run_planned", comparison="slot", count=1, at=value)
    log.close()
    (line,) = _lines(next(tmp_path.iterdir()))
    assert line["at"] == value
    assert stderr.getvalue().strip() == f"[upb-sync][INFO] step=run_planned comparison=slot count=1 at={value}"


@pytest.mark.parametrize("value", ["2026-11-09T02:00:00.000000Z", "2026-11-09 02:00:00Z", "2026-11-09T02:00:00",
                                   "2026-11-09T02:00:00+00:00", 1, None.__class__.__name__, "x"])
def test_at_rejected_strict(tmp_path, register, stderr, value):
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    with pytest.raises(LogFieldInadmissible):
        log.event(step="run_planned", at=value)
