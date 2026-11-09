"""D470: login notes of the child to the scheduler over the pipe in `SYNC_LOGIN_FD` (plan login-backoff §Entwurf)."""

import os

import pytest

from upb_sync import login_report
from upb_sync.login_report import Logins, report


@pytest.fixture
def pipe(monkeypatch):
    read, write = os.pipe()
    monkeypatch.setenv(login_report.VARIABLE, str(write))
    yield read
    os.close(read)
    os.close(write)


def _available(fd: int) -> bytes:
    os.set_blocking(fd, False)
    try:
        return os.read(fd, 4096)
    except BlockingIOError:
        return b""


def test_report_writes_one_line_per_event(pipe):
    report("attempt", "panda")
    report("accepted", "panda")
    assert _available(pipe) == b"attempt panda\naccepted panda\n"


@pytest.mark.parametrize("value", [None, "", "x", "1", "2", "-5", "٣", "99999"])
def test_report_without_a_usable_variable_writes_nothing(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(login_report.VARIABLE, raising=False)
    else:
        monkeypatch.setenv(login_report.VARIABLE, value)
    report("attempt", "panda")  # no exception, nothing on stdout or stderr


def test_report_into_a_file_instead_of_a_pipe_writes_nothing(tmp_path, monkeypatch):
    with open(tmp_path / "f", "wb") as file:
        monkeypatch.setenv(login_report.VARIABLE, str(file.fileno()))
        report("attempt", "panda")
    assert (tmp_path / "f").read_bytes() == b""


def test_report_after_the_reader_is_gone_is_silent(monkeypatch):
    read, write = os.pipe()
    os.close(read)
    monkeypatch.setenv(login_report.VARIABLE, str(write))
    try:
        report("accepted", "paul")  # EPIPE, SIGPIPE is ignored by Python
    finally:
        os.close(write)


@pytest.mark.parametrize("lines, status", [
    ([], None),
    (["attempt panda"], None),
    (["attempt panda", "accepted panda"], "logged_in"),
    (["attempt panda", "accepted panda", "attempt paul"], None),  # PAUL's attempt open: during the login
    (["attempt panda", "accepted panda", "attempt paul", "accepted paul"], "logged_in"),
    (["attempt panda", "refused panda"], "refused"),
    (["attempt panda", "accepted panda", "attempt paul", "refused paul"], "refused"),
    (["accepted panda", "refused paul", "accepted paul"], "refused"),
    (["attempt panda", "accepted other", "nonsense", "accepted"], None),
])
def test_logins_status(lines, status):
    logins = Logins()
    logins.feed("".join(f"{line}\n" for line in lines).encode())
    assert logins.status == status


def test_logins_joins_lines_split_across_reads_and_ignores_a_last_partial_line():
    logins = Logins()
    for chunk in (b"att", b"empt pan", b"da\naccepted pa", b"nda\n", b"attempt pa"):
        logins.feed(chunk)
    assert logins.status == "logged_in"
