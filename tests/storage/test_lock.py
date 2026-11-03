"""Ablagesperre und Dienstsperre (Plan Medien-zweistufig §5, M7, M10)."""

import fcntl
import os

import pytest

from panda_sync.storage import lock


@pytest.fixture
def root(tmp_path):
    (tmp_path / "state").mkdir()
    return tmp_path


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def time_of_day(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def time_of_day(monkeypatch):
    u = Clock()
    monkeypatch.setattr(lock, "_clock", u.time_of_day)
    monkeypatch.setattr(lock, "_sleep", u.sleep)
    return u


def _free(path) -> bool:
    fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def test_storage_lock_exclusive_and_release(root):
    path = root / "state" / ".sperre"
    with lock.take(root) as s:
        assert path.is_file() and not _free(path)
        assert os.get_inheritable(s.fd) is False
        assert fcntl.fcntl(s.fd, fcntl.F_GETFD) & fcntl.FD_CLOEXEC
    assert _free(path)


def test_occupied_waits_each_second_until_ten_minutes(root, time_of_day):
    seen = []
    with lock.take(root):
        with pytest.raises(lock.Blocked):
            lock.take(root, on_wait=lambda: seen.append(time_of_day.now))
    assert time_of_day.now == 600
    assert set(time_of_day.sleeps) == {1.0} and len(time_of_day.sleeps) == 600
    assert len(seen) == 600
    # Nach dem Abbruch hält der Wartende keinen Deskriptor mehr.
    assert _free(root / "state" / ".sperre")


def test_waiting_gets_lock_after_release(root, time_of_day):
    first = lock.take(root)

    def release():
        if time_of_day.now >= 30:
            first.release()

    with lock.take(root, on_wait=release):
        assert time_of_day.now == 31  # Freigabe im 30. Wartezyklus, nächster Versuch eine Sekunde später
    first.release()  # doppelte Freigabe ist harmlos


def test_service_waits_without_time_limit_in_own_tick(root, time_of_day):
    class Stop(Exception):
        pass

    def stop():
        if time_of_day.now >= 3600:
            raise Stop

    with lock.take(root, lock.SERVICE):
        with pytest.raises(Stop):
            lock.take(root, lock.SERVICE, wait_time=None, tick=5, on_wait=stop)
    assert set(time_of_day.sleeps) == {5}
    # Dienstsperre und Ablagesperre sind getrennte Dateien.
    with lock.take(root, lock.SERVICE), lock.take(root):
        assert (root / "state" / ".kodierdienst.sperre").is_file()


def test_symlink_as_lock_file_rejected(root, tmp_path):
    foreign = tmp_path / "fremd"
    foreign.write_bytes(b"")
    (root / "state" / ".sperre").symlink_to(foreign)
    with pytest.raises(OSError):
        lock.take(root)


def test_unknown_name_rejected(root):
    with pytest.raises(ValueError):
        lock.take(root, "../x")
