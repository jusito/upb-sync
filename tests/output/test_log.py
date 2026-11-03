"""Log: Positivliste, Secret-Filter als zweite Linie, Ausgabeziele."""

import io
import json
import logging
import secrets
import sys
import threading
import warnings

import pytest

from panda_sync.output import log as logmod
from panda_sync.output.errors import ErrorCode
from panda_sync.output.log import Log, LogFieldInadmissible
from panda_sync.secret.register import SecretRegister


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
    log.event(regel="P4", methode="GET", host="panda.uni-paderborn.de", ids=[7], status=200)
    log.close()
    (file,) = tmp_path.iterdir()
    assert file.name.endswith(".log")
    (line,) = _lines(file)
    assert line["regel"] == "P4"
    assert line["ids"] == [7]
    assert line["lauf"] == log.run
    assert line["zeit"].endswith("Z")
    assert "P4" in stderr.getvalue()


def test_unknown_field_in_test_is_error(tmp_path, register, stderr):
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    with pytest.raises(LogFieldInadmissible):
        log.event(nachricht="freier Text")


def test_unknown_field_in_operation_discarded(tmp_path, register, stderr):
    log = Log.open_in(tmp_path, register, strict=False, stderr=stderr)
    log.event(regel="P3", nachricht="freier Text")
    log.close()
    lines = _lines(next(tmp_path.iterdir()))
    assert all("nachricht" not in z for z in lines)
    assert any(z.get("fehler") == ErrorCode.LOG_FIELD_INADMISSIBLE for z in lines)
    assert any(z.get("regel") == "P3" for z in lines)


@pytest.mark.parametrize(
    "fields",
    [
        {"ids": ["7"]},
        {"ids": [True]},
        {"fehler": "irgendwas_freies"},
        {"ort": "freier text"},
        {"host": "evil.example.org"},
        {"regel": "X9"},
        {"status": "200"},
        {"stufe": "laut"},
        {"zeit": "2026-01-01T00:00:00Z"},
    ],
)
def test_invalid_values(tmp_path, register, stderr, fields):
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    with pytest.raises(LogFieldInadmissible):
        log.event(**fields)


def test_secret_in_line_is_filtered(tmp_path, register, stderr):
    secret = "schritt" + secrets.token_hex(6)
    register.remember(secret)
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log.event(schritt=secret)
    log.close()
    content = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert secret not in content
    assert secret not in stderr.getvalue()
    assert json.loads(content)["fehler"] == ErrorCode.SECRET_FILTERED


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
    assert {z["ort"] for z in lines} == {"httpx:log", "httpcore.connection:log"}
    assert all(z["fehler"] == ErrorCode.LIBRARY_LOG for z in lines)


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
            warnings.showwarning = logmod._show_warning  # catch_warnings setzt zurück
            warnings.warn(secret, UserWarning)
    finally:
        sys.excepthook, threading.excepthook, warnings.showwarning = old
        log.close()
    content = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert secret not in content
    lines = _lines(next(tmp_path.iterdir()))
    assert lines[0]["fehler"] == ErrorCode.INTERNAL_ERROR
    assert lines[0]["ort"].endswith(":test_error_channels_log_only_class_and_location")
    assert lines[1]["fehler"] == ErrorCode.PYTHON_WARNING
    assert lines[1]["ort"] == "builtins:UserWarning"
