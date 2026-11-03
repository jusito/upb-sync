"""CLI: Hilfe, Aufruffehler, leere Adapter, fehlendes Secret, Ausnahmen, Abbruch, --dry-run."""

import json
import os
import secrets
import subprocess
import sys

import pytest

from panda_sync import cli
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.lauf import Bereich, Zustand


@pytest.fixture
def wurzel(tmp_path, monkeypatch):
    for name in ("data", "abgaben", "logs", "state", "config"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("PANDA_ROOT", str(tmp_path))
    monkeypatch.setenv("PANDA_ZUGANG_DATEI", "/dev/null")
    return tmp_path


def _log(wurzel):
    (datei,) = (wurzel / "logs").iterdir()
    return [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()]


def _cli(*argumente, env=None):
    return subprocess.run(
        [sys.executable, "-c", "import sys; from panda_sync.cli import main; sys.exit(main())", *argumente],
        capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=60,
    )


def test_hilfe_exit_0():
    ergebnis = _cli("--help")
    assert ergebnis.returncode == 0
    assert "--quelle {panda,paul,uni-web}" in ergebnis.stdout
    assert "--dry-run" in ergebnis.stdout


def test_unbekannte_option_exit_4_ohne_echo(wurzel):
    geheim = secrets.token_hex(8)
    ergebnis = _cli(f"--passwort={geheim}", env={"PANDA_ROOT": str(wurzel)})
    assert ergebnis.returncode == 4
    assert ergebnis.stdout == ""
    assert geheim not in ergebnis.stderr
    assert "ungueltiger_aufruf" in ergebnis.stderr


def test_unbekannte_quelle_exit_4(wurzel):
    assert cli.main(["--quelle", "moodle"]) == 4


def test_nicht_umgesetzter_adapter_exit_1(wurzel, capsys, monkeypatch):
    from panda_sync.quellen.basis import LeereQuelle
    class Platzhalter(LeereQuelle):
        name="uni-web"
    monkeypatch.setitem(cli.QUELLEN,"uni-web",Platzhalter)
    assert cli.main(["--quelle", "uni-web"]) == 1
    zeilen = _log(wurzel)
    assert any(z.get("fehler") == Fehler.NICHT_UMGESETZT for z in zeilen)
    assert capsys.readouterr().out == ""
    assert (wurzel / "state" / "state.json").exists()


@pytest.mark.parametrize("quelle", [[], ["--quelle", "panda"], ["--quelle", "paul"]])
def test_ohne_secret_exit_4_vor_jedem_request(wurzel, quelle, monkeypatch):
    def kein_netz(*a, **kw):
        raise AssertionError("Request trotz fehlendem Secret")

    monkeypatch.setattr("panda_sync.netz.transport.Transport.sende", kein_netz)
    assert cli.main(quelle) == 4
    assert any(z.get("fehler") == Fehler.ZUGANG_FEHLT for z in _log(wurzel))
    assert not (wurzel / "state" / "state.json").exists()


def test_mit_secret_loginfehler_exit_1(wurzel, monkeypatch, tmp_path_factory):
    from panda_sync.netz.antwort import NetzFehler

    def timeout(*a, **kw):
        raise NetzFehler("timeout")

    monkeypatch.setattr("panda_sync.netz.transport.Transport.sende", timeout)
    datei = tmp_path_factory.mktemp("secret") / "uni_zugang"
    datei.write_text(f"benutzer=nutzer\npasswort={secrets.token_hex(10)}\n", encoding="utf-8")
    monkeypatch.setenv("PANDA_ZUGANG_DATEI", str(datei))
    assert cli.main(["--quelle", "panda"]) == 1
    assert any(z.get("fehler") == Fehler.LOGIN_FEHLGESCHLAGEN and z.get("quelle") == "panda" for z in _log(wurzel))


class _Quelle:
    name = "uni-web"
    braucht_zugang = False

    def __init__(self, verhalten):
        self._verhalten = verhalten

    def synchronisiere(self, umgebung):
        return self._verhalten(umgebung)


def _setze_quelle(monkeypatch, verhalten):
    monkeypatch.setitem(cli.QUELLEN, "uni-web", lambda: _Quelle(verhalten))


def test_ausnahme_exit_1_nur_klasse_und_ort(wurzel, monkeypatch, capsys):
    geheim = secrets.token_hex(10)

    def wirft(umgebung):
        raise ValueError(geheim)

    _setze_quelle(monkeypatch, wirft)
    assert cli.main(["--quelle", "uni-web"]) == 1
    inhalt = next((wurzel / "logs").iterdir()).read_text(encoding="utf-8")
    assert geheim not in inhalt and geheim not in capsys.readouterr().err
    assert any(z.get("fehler") == Fehler.INTERNER_FEHLER and z["ort"].endswith(":wirft") for z in _log(wurzel))


@pytest.mark.parametrize(
    "zustand, erwartet", [(Zustand.VOLLSTAENDIG, 0), (Zustand.ZURUECKGESTELLT, 2), (Zustand.UNVOLLSTAENDIG, 1)]
)
def test_exit_aus_bereichen(wurzel, monkeypatch, zustand, erwartet):
    _setze_quelle(monkeypatch, lambda u: [Bereich("uni-web", zustand)])
    assert cli.main(["--quelle", "uni-web"]) == erwartet


@pytest.mark.parametrize("fehler", [Fehler.LOGIN_FEHLGESCHLAGEN, Fehler.PASSWORT_ABGELAUFEN])
def test_abbruch_exit_1_mit_fehlercode(wurzel, monkeypatch, fehler):
    def bricht_ab(umgebung):
        umgebung.kontext.abbrechen(fehler)
        return [Bereich("uni-web", Zustand.VOLLSTAENDIG)]

    _setze_quelle(monkeypatch, bricht_ab)
    assert cli.main(["--quelle", "uni-web"]) == 1
    assert any(z.get("fehler") == fehler for z in _log(wurzel))


def test_dry_run_schreibt_nichts(wurzel, monkeypatch):
    def schreibt(umgebung):
        umgebung.ablage.schreibe(umgebung.ablage.wurzel / "data" / "x.txt", b"x")
        return [Bereich("uni-web", Zustand.VOLLSTAENDIG)]

    _setze_quelle(monkeypatch, schreibt)
    (wurzel / "state" / ".sperre").write_bytes(b"")  # Ablagesperre vorab angelegt (Plan Medien-zweistufig M17)
    assert cli.main(["--quelle", "uni-web", "--dry-run"]) == 0
    assert list((wurzel / "data").iterdir()) == []
    assert [p.name for p in (wurzel / "state").iterdir()] == [".sperre"]
    assert (wurzel / "state" / ".sperre").read_bytes() == b""


@pytest.mark.parametrize("name", ["data", "abgaben", "logs", "state", "config"])
def test_fehlendes_verzeichnis_ist_vorbereitungsfehler_4(wurzel, capsys, name):
    (wurzel / name).rmdir()
    assert cli.main(["--quelle", "uni-web"]) == 4
    fehler = capsys.readouterr().err
    assert f"schritt=pruefe_{name}" in fehler and "fehler=verzeichnis_fehlt" in fehler
    assert "interner_fehler" not in fehler


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignoriert Dateirechte")
@pytest.mark.parametrize("name", ["data", "abgaben", "logs", "state"])
def test_nicht_beschreibbares_verzeichnis_ist_vorbereitungsfehler_4(wurzel, capsys, name):
    (wurzel / name).chmod(0o555)
    try:
        assert cli.main(["--quelle", "uni-web"]) == 4
    finally:
        (wurzel / name).chmod(0o755)
    fehler = capsys.readouterr().err
    assert f"schritt=pruefe_{name}" in fehler and "fehler=verzeichnis_nicht_beschreibbar" in fehler
    assert "interner_fehler" not in fehler


def test_config_darf_nur_lesbar_sein(wurzel):
    (wurzel / "config").chmod(0o555)
    try:
        assert cli.main(["--quelle", "uni-web"]) == 1  # Quellenfehler, kein Vorbereitungsfehler
    finally:
        (wurzel / "config").chmod(0o755)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignoriert Dateirechte")
def test_nicht_lesbares_config_ist_vorbereitungsfehler_4(wurzel, capsys):
    (wurzel / "config").chmod(0o000)
    try:
        assert cli.main(["--quelle", "uni-web"]) == 4
    finally:
        (wurzel / "config").chmod(0o755)
    assert "schritt=pruefe_config fehler=verzeichnis_nicht_lesbar" in capsys.readouterr().err


@pytest.mark.parametrize("argumente", [
    ["--kurs", "980011"], ["--quelle", "paul", "--kurs", "980011"],
    ["--quelle", "uni-web", "--kurs", "980011"],
    *[["--quelle", "panda", "--kurs", wert] for wert in ("0", "-1", "1.5", "Titel", "", "+2", "１２")],
])
def test_kurs_ungueltig_vor_secret_verzeichnissen_und_netz(monkeypatch, argumente):
    def verboten(*a, **kw):
        raise AssertionError("Aufruffehler muss vor Seiteneffekten enden")
    monkeypatch.setattr(cli, "_verzeichnisse_bereit", verboten)
    monkeypatch.setattr(cli, "lade_zugang", verboten)
    monkeypatch.setattr(cli.Transport, "sende", verboten)
    assert cli.main(argumente) == 4


def test_kurs_wird_explizit_an_panda_uebergeben(wurzel, monkeypatch):
    class Panda:
        name = "panda"
        braucht_zugang = False
        def __init__(self, *, kurs):
            assert kurs == 980011
        def synchronisiere(self, u):
            return [Bereich("panda:kursliste", Zustand.VOLLSTAENDIG)]
    monkeypatch.setitem(cli.QUELLEN, "panda", Panda)
    assert cli.main(["--quelle", "panda", "--kurs", "980011"]) == 0


@pytest.mark.parametrize('wert', ['PrivaterSynthetischerWert', '', '0123456789abcdeF'])
def test_ungepruefte_lauf_id_vor_jedem_seiteneffekt(monkeypatch, wert):
    monkeypatch.setenv('PANDA_LAUF_ID', wert)
    def verboten(*a, **kw): raise AssertionError('Keine Seiteneffekte')
    monkeypatch.setattr(cli, '_verzeichnisse_bereit', verboten)
    assert cli.main(['--quelle', 'uni-web']) == 4


def test_explizite_lauf_id_im_log(wurzel, monkeypatch):
    monkeypatch.setenv('PANDA_LAUF_ID', 'fedcba9876543210')
    _setze_quelle(monkeypatch, lambda u: [Bereich('uni-web', Zustand.VOLLSTAENDIG)])
    assert cli.main(['--quelle', 'uni-web']) == 0
    assert {z['lauf'] for z in _log(wurzel)} == {'fedcba9876543210'}


def test_operator_env_modus_laedt_exakte_werte(wurzel, monkeypatch, tmp_path):
    datei=tmp_path/'operator.env'
    datei.write_text('IMT_USER="synthetic-user"\nIMT_PASS="synthetic-$$-pass"\n')
    monkeypatch.setenv('PANDA_ZUGANG_DATEI',str(datei))
    monkeypatch.setenv('PANDA_ZUGANG_FORMAT','operator-env')
    class Quelle:
        name='panda'
        braucht_zugang=True
        def synchronisiere(self,u):
            assert u.zugang.benutzer=='synthetic-user'
            assert u.zugang.passwort=='synthetic-$-pass'
            return [Bereich('panda',Zustand.VOLLSTAENDIG)]
    monkeypatch.setitem(cli.QUELLEN,'panda',Quelle)
    assert cli.main(['--quelle','panda'])==0


def test_operator_env_ungueltig_vor_transport(wurzel, monkeypatch, tmp_path):
    datei=tmp_path/'operator.env';datei.write_text('IMT_USER="synthetic-user"\nIMT_PASS="${HOME}"\n')
    monkeypatch.setenv('PANDA_ZUGANG_DATEI',str(datei))
    monkeypatch.setenv('PANDA_ZUGANG_FORMAT','operator-env')
    def verboten(*a,**kw):raise AssertionError('Request trotz ungültiger Operator-Eingabe')
    monkeypatch.setattr('panda_sync.netz.transport.Transport.sende',verboten)
    assert cli.main(['--quelle','panda'])==4


# Ablagesperre je Lauf (Plan Medien-zweistufig §5, M7)

def _baum(wurzel):
    return {str(p.relative_to(wurzel)): (p.read_bytes() if p.is_file() else None) for p in sorted(wurzel.rglob("*"))}


@pytest.mark.parametrize("trocken", [False, True])
def test_belegte_ablagesperre_exit_4_nach_zehn_minuten_vor_log_und_request(wurzel, monkeypatch, capsys, trocken):
    from panda_sync.ablage import sperre

    uhr = {"jetzt": 0.0, "schlaefe": 0}

    def schlafe(s):
        uhr["jetzt"] += s
        uhr["schlaefe"] += 1

    monkeypatch.setattr(sperre, "_uhr", lambda: uhr["jetzt"])
    monkeypatch.setattr(sperre, "_schlafe", schlafe)

    def verboten(*a, **kw):
        raise AssertionError("Seiteneffekt trotz belegter Ablagesperre")

    monkeypatch.setattr(cli, "lade_zugang", verboten)
    monkeypatch.setattr(cli.Transport, "sende", verboten)
    _setze_quelle(monkeypatch, verboten)
    halter = sperre.nimm(wurzel)
    vorher = _baum(wurzel)
    try:
        assert cli.main(["--quelle", "uni-web", *(["--dry-run"] if trocken else [])]) == 4
    finally:
        halter.freigeben()
    assert uhr["jetzt"] == 600 and uhr["schlaefe"] == 600
    assert _baum(wurzel) == vorher  # Δ0: kein Log, kein State
    assert "fehler=ablage_gesperrt" in capsys.readouterr().err


def test_sync_wartet_nur_die_dauer_einer_uebernahme(wurzel, monkeypatch):
    from panda_sync.ablage import sperre

    halter = sperre.nimm(wurzel)
    uhr = {"jetzt": 0.0}

    def schlafe(s):
        uhr["jetzt"] += s
        if uhr["jetzt"] >= 3:  # der Dienst gibt nach seinem Commit frei
            halter.freigeben()

    monkeypatch.setattr(sperre, "_uhr", lambda: uhr["jetzt"])
    monkeypatch.setattr(sperre, "_schlafe", schlafe)
    _setze_quelle(monkeypatch, lambda u: [Bereich("uni-web", Zustand.VOLLSTAENDIG)])
    assert cli.main(["--quelle", "uni-web"]) == 0
    assert uhr["jetzt"] == 3


@pytest.mark.parametrize("trocken", [False, True])
def test_lauf_haelt_ablagesperre_bis_zum_ende(wurzel, monkeypatch, trocken):
    from panda_sync.ablage import sperre

    gehalten = []

    def pruefe(u):
        with pytest.raises(sperre.Gesperrt):
            sperre.nimm(wurzel, wartezeit=0)
        gehalten.append(True)
        return [Bereich("uni-web", Zustand.VOLLSTAENDIG)]

    _setze_quelle(monkeypatch, pruefe)
    assert cli.main(["--quelle", "uni-web", *(["--dry-run"] if trocken else [])]) == 0
    assert gehalten == [True]
    sperre.nimm(wurzel, wartezeit=0).freigeben()  # nach dem Lauf frei


# Kodierstand im CLI-Lauf (Plan Medien-zweistufig §7.2, §7.3; M5, M6)

def test_ausstehende_dateien_je_kurs_geloggt(wurzel, monkeypatch):
    class Panda:
        name = "panda"
        braucht_zugang = False

        def __init__(self):
            self.bestaetigte_dateien = {}
            self.ausstehende_dateien = {}

        def synchronisiere(self, u):
            self.bestaetigte_dateien = {980011: {wurzel / "data/a.pdf"}}
            self.ausstehende_dateien = {980011: {wurzel / "data/v.mp4", wurzel / "data/w.mp4"}}
            return [Bereich("panda:kursliste", Zustand.VOLLSTAENDIG)]

    monkeypatch.setitem(cli.QUELLEN, "panda", Panda)
    assert cli.main(["--quelle", "panda"]) == 0
    (z,) = [z for z in _log(wurzel) if z.get("kennzahl") == "kodierung_ausstehend"]
    assert (z["ids"], z["wert"], z["quelle"]) == ([980011], 2, "panda")


@pytest.mark.parametrize("quelle", ["uni-web", "paul"])
def test_paul_oder_uniweb_lauf_laesst_gemeldet_marke_bytegleich(wurzel, monkeypatch, tmp_path_factory, quelle):
    """MZ-R3: nur PANDA-Läufe setzen `kodiermeldungen` (Plan Medien-zweistufig §4.3a)."""
    from panda_sync.ablage import state as zustand
    from panda_sync.ablage.ablage import Ablage
    from panda_sync.ausgabe.log import Log
    from panda_sync.geheim.register import SecretRegister
    from panda_sync.netz.antwort import NetzFehler

    r = SecretRegister()
    a = Ablage(wurzel, r, Log.nur_stderr(r, streng=True))
    zustand.speichere(a, zustand.State(kodiermeldungen={"980011": {"epoche": "e" * 32, "nr": 1}}))
    d = zustand.neuer_dienststand()
    d["epoche"] = "e" * 32
    d["verworfen"] = [{"nr": 2, "auftrag": "a" * 16, "kurs": 980011, "cmid": None, "fehler": "ffmpeg_fehler",
                       "zeit": "2026-11-03T09:00:00.000000Z"}]
    d["naechste_nr"] = 3
    zustand.speichere_dienststand(a, d)

    def marke():
        roh = json.loads((wurzel / "state/state.json").read_text(encoding="utf-8"))
        return json.dumps(roh["kodiermeldungen"], sort_keys=True).encode()

    vorher = marke()
    # Produktive Quelle; das Netz scheitert, der Lauf endet trotzdem regulär.
    monkeypatch.setattr("panda_sync.netz.transport.Transport.sende",
                        lambda *a, **kw: (_ for _ in ()).throw(NetzFehler("timeout")))
    zugang = tmp_path_factory.mktemp("secret") / "uni_zugang"
    zugang.write_text(f"benutzer=nutzer\npasswort={secrets.token_hex(10)}\n", encoding="utf-8")
    monkeypatch.setenv("PANDA_ZUGANG_DATEI", str(zugang))
    assert cli.main(["--quelle", quelle]) == 1
    assert marke() == vorher
    assert any(z.get("schritt") == "lauf_ende" for z in _log(wurzel))
    assert not any(z.get("schritt") in ("kodierung_stand", "kodierung_meldung") for z in _log(wurzel))
