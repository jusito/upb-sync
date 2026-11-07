"""OC13 (plan operator-config §6.1; D175 B, D211): the console file of a service."""

import errno
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest

from upb_sync_core.output import console as console_module
from upb_sync_core.output.console import TRUNCATED, UNAVAILABLE, Console


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def _lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def test_path_name_and_line_form_oc13(tmp_path):
    clock = Clock(datetime(2026, 11, 6, 23, 59, 59, 999000, tzinfo=UTC))
    c = Console("sync", tmp_path / "logs", clock=clock)
    (tmp_path / "logs").mkdir()
    c.mirror("[upb-sync][INFO] step=run_start")
    folder = tmp_path / "logs" / "sync"
    assert oct(folder.stat().st_mode & 0o777) == "0o750"
    path = folder / "console-2026-11-06.log"
    assert _lines(path) == ["2026-11-06T23:59:59.999000Z [upb-sync][INFO] step=run_start"]
    assert oct(path.stat().st_mode & 0o777) in ("0o640", "0o600", "0o620", "0o440")
    clock.now += timedelta(seconds=1)  # 00:00 UTC: the next file, also with a wrong local clock
    c.mirror("[upb-sync][INFO] step=run_end")
    assert _lines(folder / "console-2026-11-07.log") == ["2026-11-07T00:00:00.999000Z [upb-sync][INFO] step=run_end"]
    assert len(_lines(path)) == 1


def test_limit_writes_one_truncated_line_then_nothing_oc13(tmp_path, capsys):
    (tmp_path / "logs").mkdir()
    c = Console("sync", tmp_path / "logs", clock=Clock(datetime(2026, 11, 6, tzinfo=UTC)), limit=200)
    for n in range(20):
        c.mirror(f"[upb-sync][INFO] step=line value={n}")
    lines = _lines(tmp_path / "logs/sync/console-2026-11-06.log")
    assert lines[-1].endswith(TRUNCATED) and sum(TRUNCATED in l for l in lines) == 1
    assert (tmp_path / "logs/sync/console-2026-11-06.log").stat().st_size <= 200  # OCR-R7: the closing line fits
    assert capsys.readouterr().err == ""
    again = Console("sync", tmp_path / "logs", clock=Clock(datetime(2026, 11, 6, tzinfo=UTC)), limit=200)
    size = (tmp_path / "logs/sync/console-2026-11-06.log").stat().st_size
    again.mirror("x" * 10)
    assert (tmp_path / "logs/sync/console-2026-11-06.log").stat().st_size == size or size < 200


def test_full_file_from_an_earlier_process_gets_nothing_oc13(tmp_path):
    folder = tmp_path / "logs" / "sync"
    folder.mkdir(parents=True)
    path = folder / "console-2026-11-06.log"
    path.write_bytes(b"x" * 300)
    Console("sync", tmp_path / "logs", clock=Clock(datetime(2026, 11, 6, tzinfo=UTC)), limit=300).mirror("y")
    assert path.read_bytes() == b"x" * 300


def test_rotation_removes_only_old_own_console_files_oc13(tmp_path):
    folder = tmp_path / "logs" / "sync"
    folder.mkdir(parents=True)
    other = tmp_path / "logs" / "encode-videos"
    other.mkdir()
    old, kept = "console-2026-10-22.log", "console-2026-10-23.log"  # today 2026-11-06: 15 and 14 days back
    for name in (old, kept, "console-2026-10-01.txt", "notes-2026-10-01.log", "console-2026-13-01.log"):
        (folder / name).write_text("x")
    (other / old).write_text("x")
    (folder / "console-2026-10-02.log.d").mkdir()
    (folder / "sub").mkdir()
    (folder / "sub" / old).write_text("x")
    target = tmp_path / "ziel.log"
    target.write_text("ziel")
    (folder / "console-2026-10-03.log").symlink_to(target)
    Console("sync", tmp_path / "logs", clock=Clock(datetime(2026, 11, 6, 8, tzinfo=UTC))).mirror("line")
    names = sorted(p.name for p in folder.iterdir())
    assert old not in names and kept in names and "console-2026-10-03.log" in names
    assert {"console-2026-10-01.txt", "notes-2026-10-01.log", "console-2026-13-01.log", "sub",
            "console-2026-10-02.log.d"} <= set(names)
    assert (other / old).exists() and (folder / "sub" / old).exists() and target.read_text() == "ziel"


@pytest.mark.parametrize("case", ["folder symlink", "file symlink", "logs symlink"])
def test_symlinks_are_not_writable_oc13(tmp_path, capsys, case):
    logs = tmp_path / "logs"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    if case == "logs symlink":
        logs.symlink_to(elsewhere)
        c = Console("validate-env", logs, owner=os.geteuid(), clock=Clock(datetime(2026, 11, 6, tzinfo=UTC)))
    else:
        logs.mkdir()
        if case == "folder symlink":
            (logs / "sync").symlink_to(elsewhere)
        else:
            (logs / "sync").mkdir()
            (logs / "sync" / "console-2026-11-06.log").symlink_to(elsewhere / "f.log")
        c = Console("sync", logs, clock=Clock(datetime(2026, 11, 6, tzinfo=UTC)))
    c.mirror("a")
    c.mirror("b")
    assert capsys.readouterr().err == UNAVAILABLE + "\n"
    assert list(elsewhere.iterdir()) == []


@pytest.mark.parametrize("code", [errno.EACCES, errno.ENOSPC, errno.EIO])
def test_os_errors_turn_the_mirror_off_once_oc13(tmp_path, capsys, monkeypatch, code):
    (tmp_path / "logs").mkdir()
    c = Console("sync", tmp_path / "logs", clock=Clock(datetime(2026, 11, 6, tzinfo=UTC)))

    def failing(fd, data):
        raise OSError(code, os.strerror(code))
    monkeypatch.setattr(console_module.os, "write", failing)
    assert c.mirror("a") is None and c.mirror("b") is None
    assert capsys.readouterr().err == UNAVAILABLE + "\n"


def test_not_writable_folder_oc13(tmp_path, capsys):
    if os.geteuid() == 0:
        pytest.skip("root writes everywhere")
    logs = tmp_path / "logs"
    logs.mkdir(mode=0o500)
    try:
        Console("sync", logs).mirror("a")
    finally:
        logs.chmod(0o700)
    assert capsys.readouterr().err == UNAVAILABLE + "\n" and not (logs / "sync").exists()


def test_foreign_owner_of_logs_for_validate_env_oc13(tmp_path, capsys):
    (tmp_path / "logs").mkdir()
    Console("validate-env", tmp_path / "logs", owner=os.geteuid() + 1).mirror("a")
    assert capsys.readouterr().err == UNAVAILABLE + "\n" and not (tmp_path / "logs" / "validate-env").exists()


WRITER = ("import sys; from datetime import UTC, datetime; from upb_sync_core.output.console import Console; "
          "c = Console('sync', sys.argv[1], clock=lambda: datetime(2026, 11, 6, tzinfo=UTC)); "
          "[c.mirror(f'[upb-sync][INFO] step=line metric={sys.argv[2]} value={n}') for n in range(10000)]")


def test_two_processes_write_every_line_once_and_whole_oc13(tmp_path):
    (tmp_path / "logs").mkdir()
    processes = [subprocess.Popen([sys.executable, "-c", WRITER, str(tmp_path / "logs"), name]) for name in ("a", "b")]
    assert [p.wait(timeout=120) for p in processes] == [0, 0]
    lines = _lines(tmp_path / "logs/sync/console-2026-11-06.log")
    assert len(lines) == 20000 and len(set(lines)) == 20000
    for name in ("a", "b"):
        assert sorted(int(l.rsplit("=", 1)[1]) for l in lines if f"metric={name} " in l) == list(range(10000))


def test_folder_created_by_another_process_at_the_same_moment_oc13(tmp_path, capsys, monkeypatch):
    """Two processes of one service create logs/<service>/ together: the one that loses keeps writing."""
    (tmp_path / "logs").mkdir()
    real = os.mkdir

    def racing(path, mode=0o777):
        real(path, mode)  # the other process was first
        raise FileExistsError(errno.EEXIST, "exists")
    monkeypatch.setattr(console_module.os, "mkdir", racing)
    Console("sync", tmp_path / "logs", clock=Clock(datetime(2026, 11, 6, tzinfo=UTC))).mirror("a")
    assert capsys.readouterr().err == ""
    assert _lines(tmp_path / "logs/sync/console-2026-11-06.log") == ["2026-11-06T00:00:00.000000Z a"]


def test_rotation_tolerates_a_file_removed_by_another_process_ocr_r4(tmp_path, capsys, monkeypatch):
    """OCR-R4: two processes of one service rotate at once; the one that finds an old file gone keeps writing."""
    folder = tmp_path / "logs" / "sync"
    folder.mkdir(parents=True)
    (folder / "console-2026-10-01.log").write_text("x")
    real = os.unlink

    def racing(path, *args, **kwargs):
        real(path)  # the other process was first
        raise FileNotFoundError(errno.ENOENT, "gone")
    monkeypatch.setattr(console_module.os, "unlink", racing)
    Console("sync", tmp_path / "logs", clock=Clock(datetime(2026, 11, 6, tzinfo=UTC))).mirror("a")
    assert capsys.readouterr().err == ""
    assert _lines(folder / "console-2026-11-06.log") == ["2026-11-06T00:00:00.000000Z a"]


LIMITED = ("import sys; from datetime import UTC, datetime; from upb_sync_core.output.console import Console; "
           "c = Console('sync', sys.argv[1], clock=lambda: datetime(2026, 11, 6, tzinfo=UTC), limit=int(sys.argv[3])); "
           "[c.mirror(f'[upb-sync][INFO] step=line metric={sys.argv[2]} value={n}') for n in range(3000)]")


@pytest.mark.parametrize("limit", [200, 5000, 65536])
def test_concurrent_writers_keep_the_byte_limit_and_close_once_ocr_r7(tmp_path, limit):
    """Codex review round 2, OCR-R7: size check and write are one step across processes; the file never exceeds the
    limit and ends with exactly one closing line."""
    (tmp_path / "logs").mkdir()
    processes = [subprocess.Popen([sys.executable, "-c", LIMITED, str(tmp_path / "logs"), name, str(limit)])
                 for name in ("a", "b", "c")]
    assert [p.wait(timeout=120) for p in processes] == [0, 0, 0]
    path = tmp_path / "logs/sync/console-2026-11-06.log"
    lines = _lines(path)
    assert path.stat().st_size <= limit
    assert sum(TRUNCATED in l for l in lines) == 1 and lines[-1].endswith(TRUNCATED)
    assert all(l.split(" ", 1)[1].startswith("[upb-sync][") for l in lines)
