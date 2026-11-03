"""Ablagesperre und Dienstsperre (Plan Medien-zweistufig §5, M7, M10)."""

import fcntl
import os

import pytest

from panda_sync.ablage import sperre


@pytest.fixture
def wurzel(tmp_path):
    (tmp_path / "state").mkdir()
    return tmp_path


class Uhr:
    def __init__(self):
        self.jetzt = 0.0
        self.schlaefe = []

    def uhr(self):
        return self.jetzt

    def schlafe(self, sekunden):
        self.schlaefe.append(sekunden)
        self.jetzt += sekunden


@pytest.fixture
def uhr(monkeypatch):
    u = Uhr()
    monkeypatch.setattr(sperre, "_uhr", u.uhr)
    monkeypatch.setattr(sperre, "_schlafe", u.schlafe)
    return u


def _frei(pfad) -> bool:
    fd = os.open(pfad, os.O_RDWR | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def test_ablagesperre_exklusiv_und_freigabe(wurzel):
    pfad = wurzel / "state" / ".sperre"
    with sperre.nimm(wurzel) as s:
        assert pfad.is_file() and not _frei(pfad)
        assert os.get_inheritable(s.fd) is False
        assert fcntl.fcntl(s.fd, fcntl.F_GETFD) & fcntl.FD_CLOEXEC
    assert _frei(pfad)


def test_belegt_wartet_jede_sekunde_bis_zehn_minuten(wurzel, uhr):
    gesehen = []
    with sperre.nimm(wurzel):
        with pytest.raises(sperre.Gesperrt):
            sperre.nimm(wurzel, beim_warten=lambda: gesehen.append(uhr.jetzt))
    assert uhr.jetzt == 600
    assert set(uhr.schlaefe) == {1.0} and len(uhr.schlaefe) == 600
    assert len(gesehen) == 600
    # Nach dem Abbruch hält der Wartende keinen Deskriptor mehr.
    assert _frei(wurzel / "state" / ".sperre")


def test_wartender_bekommt_sperre_nach_freigabe(wurzel, uhr):
    erste = sperre.nimm(wurzel)

    def gib_frei():
        if uhr.jetzt >= 30:
            erste.freigeben()

    with sperre.nimm(wurzel, beim_warten=gib_frei):
        assert uhr.jetzt == 31  # Freigabe im 30. Wartezyklus, nächster Versuch eine Sekunde später
    erste.freigeben()  # doppelte Freigabe ist harmlos


def test_dienst_wartet_ohne_zeitgrenze_im_eigenen_takt(wurzel, uhr):
    class Stop(Exception):
        pass

    def stop():
        if uhr.jetzt >= 3600:
            raise Stop

    with sperre.nimm(wurzel, sperre.DIENST):
        with pytest.raises(Stop):
            sperre.nimm(wurzel, sperre.DIENST, wartezeit=None, takt=5, beim_warten=stop)
    assert set(uhr.schlaefe) == {5}
    # Dienstsperre und Ablagesperre sind getrennte Dateien.
    with sperre.nimm(wurzel, sperre.DIENST), sperre.nimm(wurzel):
        assert (wurzel / "state" / ".kodierdienst.sperre").is_file()


def test_symlink_als_sperrdatei_abgelehnt(wurzel, tmp_path):
    fremd = tmp_path / "fremd"
    fremd.write_bytes(b"")
    (wurzel / "state" / ".sperre").symlink_to(fremd)
    with pytest.raises(OSError):
        sperre.nimm(wurzel)


def test_unbekannter_name_abgelehnt(wurzel):
    with pytest.raises(ValueError):
        sperre.nimm(wurzel, "../x")
