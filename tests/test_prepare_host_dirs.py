"""scripts/deploy/prepare_host_dirs.sh: Exit-Vertrag 0/4/5 und angelegte Verzeichnisse."""

import os
import stat
import subprocess
from pathlib import Path

import pytest

SKRIPT = Path(__file__).resolve().parents[1] / "scripts" / "deploy" / "prepare_host_dirs.sh"
VERZEICHNISSE = ("data", "abgaben", "logs", "state", "config")


def _lauf(*argumente):
    return subprocess.run([str(SKRIPT), *argumente], capture_output=True, text=True, timeout=30)


def test_ausfuehrbar():
    assert SKRIPT.stat().st_mode & 0o777 == 0o755


def test_legt_verzeichnisse_an_und_ist_wiederholbar(tmp_path):
    for _ in range(2):
        ergebnis = _lauf(str(tmp_path))
        assert ergebnis.returncode == 0, ergebnis.stderr
    for name in VERZEICHNISSE:
        pfad = tmp_path / name
        assert pfad.is_dir()
        assert stat.S_IMODE(pfad.stat().st_mode) == 0o750
        assert pfad.stat().st_uid == os.getuid()
    assert ergebnis.stdout == ""


@pytest.mark.parametrize("argumente", [(), ("a", "b")])
def test_aufruffehler_4(argumente):
    assert _lauf(*argumente).returncode == 4


def test_ziel_kein_verzeichnis_4(tmp_path):
    datei = tmp_path / "datei"
    datei.write_text("x")
    assert _lauf(str(datei)).returncode == 4
    assert _lauf(str(tmp_path / "fehlt")).returncode == 4


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignoriert Dateirechte")
def test_anlegen_scheitert_5(tmp_path):
    ziel = tmp_path / "gesperrt"
    ziel.mkdir()
    ziel.chmod(0o555)
    try:
        assert _lauf(str(ziel)).returncode == 5
    finally:
        ziel.chmod(0o755)
