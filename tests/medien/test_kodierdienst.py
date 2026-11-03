"""Kodierdienst `encode-videos` im Prozess (Plan Medien-zweistufig §4.3, §5, §6; M7–M9, M11, M13–M15).

Aufträge entstehen direkt im State (Plan §12 Schritt 4). `ffmpeg` ist der Fake aus `hilfen.fake_ffmpeg`;
Uhr und Warten sind gepatcht, damit Takte, Abstände und Herzschlag ohne echte Wartezeit prüfbar sind.
"""

import errno
import hashlib
import io
import json
import os
import sys
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from panda_sync.ablage import sperre
from panda_sync.ablage import state as zustand
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import DateiEintrag, lade, lade_dienststand, speichere
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister
from panda_sync.medien import kodierdienst
from panda_sync.medien.kodierung import quellinhalt
from panda_sync.netz.unterprozess import FfmpegFehler, UnterprozessAbgelehnt

ZIEL = "data/WS2026-27/kurs__980011/01_Abschnitt__s1/01_Video__m106/video.mp4"
ZEIT = "2026-11-03T09:00:00.000000Z"


def _sha(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


class Uhr:
    def __init__(self):
        self.jetzt = datetime(2026, 11, 3, 10, tzinfo=UTC)
        self.gewartet = []

    def __call__(self):
        return self.jetzt

    def warte(self, sekunden):
        self.gewartet.append(sekunden)
        self.jetzt += timedelta(seconds=sekunden)


class Anlage:
    def __init__(self, wurzel: Path, fake, clips):
        self.wurzel = wurzel
        self.fake = fake
        self.clips = clips
        for name in ("data", "logs", "state"):
            (wurzel / name).mkdir(exist_ok=True)
        self.register = SecretRegister()
        self.stderr = io.StringIO()
        self.log = Log.oeffne(wurzel / "logs", self.register, streng=True, stderr=self.stderr, praefix="kodierung-")
        self.ablage = Ablage(wurzel, self.register, self.log)
        self.uhr = Uhr()
        self._dienste = []

    def dienst(self):
        d = kodierdienst.Dienst(self.wurzel, self.log, uhr=self.uhr, warte=self.uhr.warte)
        d.starte(herzschlag=False)
        self._dienste.append(d)
        return d

    def auftrag(self, *, ziel=ZIEL, quellpfad="vimp/m106", roh=None, kurs=980011, cmid=106, kopien=(),
                seit=ZEIT, schluessel=None):
        roh = roh if roh is not None else (self.clips["aac"].read_bytes(),)
        s = lade(self.ablage)
        keys, hashes = [], []
        for i, daten in enumerate(roh):
            k = schluessel[i] if schluessel else hashlib.sha256(f"{ziel}#{i}#{seit}".encode()).hexdigest()[:16]
            teil = self.wurzel / "state/teile" / f"{k}.teil"
            teil.parent.mkdir(exist_ok=True)
            teil.write_bytes(daten)
            eintrag = {"quellidentitaet": "2" * 64, "quellpfad": quellpfad, "ziel": ziel, "laenge": len(daten),
                       "vollstaendig": True, "sha256": _sha(daten),
                       "version": {"etag": None, "groesse": len(daten), "last_modified": "Mon, 26 Oct 2026"}}
            if quellpfad.startswith("youtube/"):
                eintrag["format_id"] = ("137", "140")[i]
            else:
                eintrag.update(etag=None, gesamt=len(daten))
            s.teile[k] = eintrag
            keys.append(k)
            hashes.append(_sha(daten))
        s.kodierung[keys[0]] = {
            "eingaben": keys,
            "quellinhalt_sha256": quellinhalt(quellpfad, hashes),
            "quellpfad": quellpfad,
            "version": {"etag": None, "groesse": len(roh[0]), "last_modified": "Mon, 26 Oct 2026"},
            "quellidentitaet": "2" * 64,
            "spuren": [{"format_id": f, "groesse": 1, "etag": None, "last_modified": None,
                        "quellidentitaet": "3" * 64} for f in ("137", "140")[:len(roh)]]
            if quellpfad.startswith("youtube/") else [],
            "audio": "copy" if len(roh) == 2 else None,
            "dauer": 3.0,
            "kurs": kurs,
            "cmid": cmid,
            "kopien": [dict(k) for k in kopien],
            "seit": seit,
        }
        speichere(self.ablage, s)
        return keys[0]

    def state(self):
        return lade(self.ablage)

    def stand(self):
        return lade_dienststand(self.ablage)

    def teildateien(self):
        return sorted(p.name for p in (self.wurzel / "state/teile").glob("*.teil"))

    def logzeilen(self):
        (datei,) = (self.wurzel / "logs").glob("kodierung-*.log")
        return [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()]

    def schritte(self, schritt):
        return [z for z in self.logzeilen() if z.get("schritt") == schritt]

    def schliessen(self):
        for d in self._dienste:
            d.beende()
        self.log.schliessen()


@pytest.fixture
def anlage(tmp_path, fake_ffmpeg, clips):
    a = Anlage(tmp_path, fake_ffmpeg, clips)
    yield a
    a.schliessen()


def absturz(anlage, d):
    """Prozessende ohne Aufräumen: Speicherstand verloren, Sperren frei (wie nach SIGKILL)."""
    anlage._dienste.remove(d)
    d._ende_herzschlag.set()
    d._dienstsperre.freigeben()


def voll_unter_data(monkeypatch, d):
    """ENOSPC nur für Schreibvorgänge nach data/; State und Dienststand bleiben schreibbar."""
    original = d.ablage.schreibe_strom

    def voll(pfad, *a, **kw):
        if Path(pfad).relative_to(d.wurzel).parts[0] == "data":
            raise OSError(errno.ENOSPC, "synthetisch")
        return original(pfad, *a, **kw)

    monkeypatch.setattr(d.ablage, "schreibe_strom", voll)


def eingriff(monkeypatch, aktion):
    """Zwischen fertiger Kodierung und Übernahme in den Stand eingreifen."""
    original = kodierdienst.kodiere_strom

    @contextmanager
    def mit_eingriff(*args, **kwargs):
        with original(*args, **kwargs) as strom:
            aktion()
            yield strom

    monkeypatch.setattr(kodierdienst, "kodiere_strom", mit_eingriff)


def fehler_beim_kodieren(monkeypatch, ausnahme):
    @contextmanager
    def wirft(*args, **kwargs):
        raise ausnahme
        yield

    monkeypatch.setattr(kodierdienst, "kodiere_strom", wirft)


# M8 Übernahme

def test_erfolg_eintrag_auftrag_und_teile_weg_rohdatei_nach_commit(anlage):
    alt = DateiEintrag("panda/termine/1", None, 2, None, "0" * 64, "data/fremd.json")
    s = anlage.state()
    s.dateien.append(alt)
    s.kurse["980011"] = {"semester": "WS2026-27"}
    speichere(anlage.ablage, s)
    k = anlage.auftrag()
    roh = anlage.clips["aac"].read_bytes()
    d = anlage.dienst()
    assert d.takt() == 0
    ziel = anlage.wurzel / ZIEL
    assert ziel.read_bytes() == anlage.fake.ausgabe.read_bytes()
    s = anlage.state()
    assert s.kodierung == {} and k not in s.teile and anlage.teildateien() == []
    assert s.kurse == {"980011": {"semester": "WS2026-27"}} and alt in s.dateien
    (e,) = [e for e in s.dateien if e.lokaler_pfad == ZIEL]
    assert e == DateiEintrag("vimp/m106", None, len(roh), "Mon, 26 Oct 2026", _sha(ziel.read_bytes()), ZIEL,
                             kodiert=True, spuren=[], quellidentitaet="2" * 64, quellinhalt_sha256=_sha(roh))
    stand = anlage.stand()
    assert stand["versuch"] is None and stand["fehlschlaege"] == {} and stand["verworfen"] == []
    assert len(anlage.fake.starts()) == 1
    assert [z["schritt"] for z in anlage.logzeilen() if z.get("schritt") in
            ("auftrag_start", "ffmpeg", "auftrag_uebernommen")] == ["auftrag_start", "ffmpeg", "auftrag_uebernommen"]
    assert anlage.schritte("auftrag_uebernommen")[0]["ids"] == [980011, 106]
    assert d.takt() == kodierdienst.TAKT  # leer: warten


def test_direktes_video_ohne_quellinhalt_im_eintrag(anlage):
    anlage.auftrag(ziel="data/kurs/Blatt 1.mp4", quellpfad="/pluginfile.php/55/mod_resource/content/0/Blatt 1.mp4",
                   cmid=None)
    anlage.dienst().takt()
    (e,) = anlage.state().dateien
    assert e.kodiert and e.quellinhalt_sha256 is None and e.lokaler_pfad == "data/kurs/Blatt 1.mp4"
    assert anlage.schritte("auftrag_uebernommen")[0]["ids"] == [980011]


def _mit_altem_ziel(anlage):
    ziel = anlage.wurzel / ZIEL
    anlage.ablage.schreibe(ziel, b"alte fassung")
    s = anlage.state()
    alt = DateiEintrag("vimp/m106", None, 12, None, _sha(b"alte fassung"), ZIEL, kodiert=True)
    s.dateien.append(alt)
    speichere(anlage.ablage, s)
    return ziel, alt


def _auftrag_entfernen(anlage, k):
    s = anlage.state()
    del s.kodierung[k]
    speichere(anlage.ablage, s)


def _auftrag_aendern(anlage, k):
    s = anlage.state()
    s.kodierung[k]["quellinhalt_sha256"] = "9" * 64
    speichere(anlage.ablage, s)


@pytest.mark.parametrize("aenderung", [_auftrag_entfernen, _auftrag_aendern])
def test_auftrag_waehrend_kodierung_entfernt_oder_geaendert_verworfen_ohne_fehlschlag(anlage, monkeypatch,
                                                                                     aenderung):
    ziel, alt = _mit_altem_ziel(anlage)
    mtime = ziel.stat().st_mtime_ns
    k = anlage.auftrag()
    d = anlage.dienst()
    eingriff(monkeypatch, lambda: aenderung(anlage, k))
    d.takt()
    assert ziel.read_bytes() == b"alte fassung" and ziel.stat().st_mtime_ns == mtime
    assert alt in anlage.state().dateien
    (z,) = anlage.schritte("auftrag_verworfen")
    assert z["vergleich"] == "auftrag_geaendert" and "fehler" not in z
    stand = anlage.stand()
    assert stand["fehlschlaege"] == {} and stand["verworfen"] == [] and stand["versuch"] is None
    assert not list(ziel.parent.glob(".tmp-*"))


@pytest.mark.parametrize("art", ["geaendert", "fehlend"])
def test_rohdatei_waehrend_kodierung_geaendert_ist_fehlschlag_ziel_unveraendert(anlage, monkeypatch, art):
    ziel, alt = _mit_altem_ziel(anlage)
    k = anlage.auftrag()
    teil = anlage.wurzel / "state/teile" / f"{k}.teil"
    d = anlage.dienst()
    eingriff(monkeypatch, lambda: teil.write_bytes(b"anders") if art == "geaendert" else teil.unlink())
    d.takt()
    assert ziel.read_bytes() == b"alte fassung"
    assert k in anlage.state().kodierung
    stand = anlage.stand()
    assert stand["fehlschlaege"][k]["anzahl"] == 1
    assert stand["wiederholungen"][k]["fehler"] == "rohquelle_geaendert"
    assert anlage.schritte("auftrag_wiederholung")[0]["fehler"] == "rohquelle_geaendert"


def test_kurs_waehrend_kodierung_umbenannt_neues_ziel(anlage, monkeypatch):
    k = anlage.auftrag()
    neu = ZIEL.replace("kurs__980011", "Neuer Name__980011")

    def umbenennen():
        s = anlage.state()
        s.teile[k]["ziel"] = neu
        speichere(anlage.ablage, s)

    d = anlage.dienst()
    eingriff(monkeypatch, umbenennen)
    d.takt()
    assert (anlage.wurzel / neu).is_file() and not (anlage.wurzel / ZIEL).exists()
    assert [e.lokaler_pfad for e in anlage.state().dateien] == [neu]


def test_fremder_eintrag_am_ziel_nichts_geschrieben(anlage):
    ziel = anlage.wurzel / ZIEL
    anlage.ablage.schreibe(ziel, b"fremd")
    s = anlage.state()
    fremd = DateiEintrag("/pluginfile.php/1/fremd.mp4", None, 5, None, _sha(b"fremd"), ZIEL)
    s.dateien.append(fremd)
    speichere(anlage.ablage, s)
    k = anlage.auftrag()
    anlage.dienst().takt()
    assert ziel.read_bytes() == b"fremd" and anlage.state().dateien == [fremd]
    assert anlage.fake.starts() == []  # schon vor ffmpeg erkannt
    z = anlage.schritte("auftrag_wiederholung")[0]
    assert z["fehler"] == "pfad_ungueltig" and z["vergleich"] == "ziel_belegt"
    assert anlage.stand()["fehlschlaege"][k]["anzahl"] == 1


def test_fehler_vor_replace_ohne_verlust_und_retry_nach_replace(anlage, monkeypatch):
    ziel, alt = _mit_altem_ziel(anlage)
    k = anlage.auftrag()
    d = anlage.dienst()
    original = zustand.speichere
    aufrufe = []

    def state_schreibfehler(ablage, s):
        aufrufe.append(1)
        if len(aufrufe) == 1:
            raise OSError(errno.EIO, "synthetisch")
        return original(ablage, s)

    monkeypatch.setattr(zustand, "speichere", state_schreibfehler)
    d.takt()
    # Erster Commit scheiterte nach dem Replace; zweiter Übernahmeversuch mit derselben Ausgabe gelingt.
    assert len(anlage.fake.starts()) == 1 and anlage.uhr.gewartet == [60]
    assert ziel.read_bytes() == anlage.fake.ausgabe.read_bytes()
    s = anlage.state()
    assert s.kodierung == {} and [e.lokaler_pfad for e in s.dateien] == [ZIEL] and s.dateien[0].kodiert
    assert not list(ziel.parent.glob(".tmp-*"))

    # Schreibfehler vor dem Replace: alte Datei bleibt bytegleich, keine Temp-Datei.
    k2 = anlage.auftrag(ziel=ZIEL, seit="2026-11-03T09:30:00.000000Z")
    vorher = ziel.read_bytes()
    voll_unter_data(monkeypatch, d)
    d.takt()
    assert ziel.read_bytes() == vorher and not list(ziel.parent.glob(".tmp-*"))
    assert anlage.stand()["fehlschlaege"][k2]["anzahl"] == 1


# M9 Kopien

def test_youtube_in_zwei_kursen_eine_kodierung_zwei_eintraege(anlage):
    kopie = "data/WS2026-27/zwei__2/youtube__AbCdEfGhIj0.mp4"
    anlage.auftrag(ziel="data/WS2026-27/kurs__980011/youtube__AbCdEfGhIj0.mp4", quellpfad="youtube/AbCdEfGhIj0",
                   roh=(anlage.clips["video"].read_bytes(), anlage.clips["audio"].read_bytes()),
                   kopien=[{"ziel": kopie, "kurs": 2, "cmid": 7}])
    anlage.dienst().takt()
    assert len(anlage.fake.starts()) == 1
    s = anlage.state()
    eintraege = {e.lokaler_pfad: e for e in s.dateien}
    assert set(eintraege) == {"data/WS2026-27/kurs__980011/youtube__AbCdEfGhIj0.mp4", kopie}
    hashes = [_sha(anlage.clips[n].read_bytes()) for n in ("video", "audio")]
    for e in eintraege.values():
        assert e.kodiert and len(e.spuren) == 2 and e.quellinhalt_sha256 == quellinhalt("youtube/AbCdEfGhIj0", hashes)
        assert (anlage.wurzel / e.lokaler_pfad).read_bytes() == anlage.fake.ausgabe.read_bytes()
    assert s.teile == {} and anlage.teildateien() == []


def test_kopienkurs_vor_uebernahme_bewegt_kopie_am_neuen_ort(anlage, monkeypatch):
    alt = "data/WS2026-27/zwei__2/youtube__AbCdEfGhIj0.mp4"
    neu = "data/WS2026-27/Zwei neu__2/youtube__AbCdEfGhIj0.mp4"
    k = anlage.auftrag(ziel="data/WS2026-27/kurs__980011/youtube__AbCdEfGhIj0.mp4",
                       quellpfad="youtube/AbCdEfGhIj0", kopien=[{"ziel": alt, "kurs": 2, "cmid": 7}])

    def bewege():
        s = anlage.state()
        s.kodierung[k]["kopien"][0]["ziel"] = neu
        speichere(anlage.ablage, s)

    d = anlage.dienst()
    eingriff(monkeypatch, bewege)
    d.takt()
    assert (anlage.wurzel / neu).is_file() and not (anlage.wurzel / alt).exists()


def test_fehlgeschlagene_kopie_hauptziel_gilt(anlage):
    kopie = "data/WS2026-27/zwei__2/youtube__AbCdEfGhIj0.mp4"
    haupt = "data/WS2026-27/kurs__980011/youtube__AbCdEfGhIj0.mp4"
    anlage.ablage.schreibe(anlage.wurzel / kopie, b"fremd")
    s = anlage.state()
    s.dateien.append(DateiEintrag("/pluginfile.php/1/x.mp4", None, 5, None, _sha(b"fremd"), kopie))
    speichere(anlage.ablage, s)
    anlage.auftrag(ziel=haupt, quellpfad="youtube/AbCdEfGhIj0", kopien=[{"ziel": kopie, "kurs": 2, "cmid": 7}])
    anlage.dienst().takt()
    s = anlage.state()
    assert s.kodierung == {} and {e.lokaler_pfad for e in s.dateien} == {haupt, kopie}
    assert (anlage.wurzel / kopie).read_bytes() == b"fremd"
    assert any(z.get("stufe") == "warnung" and z.get("ids") == [2, 7] for z in anlage.logzeilen())


# M11 Start, Takt, Herzschlag

@pytest.fixture
def wurzel_main(tmp_path, monkeypatch):
    for name in ("data", "logs", "state"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("PANDA_ROOT", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("fall", ["argument", "speicher_text", "speicher_null", "logs_fehlt", "state_ro",
                                  "sperre_symlink", "stand_verzeichnis", "stand_symlink"])
def test_startfehler_exit_4_vor_dem_log(wurzel_main, monkeypatch, capsys, fall):
    argv = []
    if fall == "sperre_symlink":  # MZ-R6: Dienstsperre nicht nutzbar
        (wurzel_main / "fremd").write_bytes(b"")
        (wurzel_main / "state/.kodierdienst.sperre").symlink_to(wurzel_main / "fremd")
    elif fall == "stand_verzeichnis":  # MZ-R6: Dienststand nicht schreibbar
        (wurzel_main / "state/kodierdienst.json").mkdir()
    elif fall == "stand_symlink":
        (wurzel_main / "state/kodierdienst.json").symlink_to(wurzel_main / "fremd")
    elif fall == "argument":
        argv = ["irgendwas"]
    elif fall == "speicher_text":
        monkeypatch.setenv("PANDA_VIDEO_MAX_MIB", "viel")
    elif fall == "speicher_null":
        monkeypatch.setenv("PANDA_VIDEO_MAX_MIB", "0")
    elif fall == "logs_fehlt":
        (wurzel_main / "logs").rmdir()
    else:
        if os.geteuid() == 0:
            pytest.skip("root ignoriert Dateirechte")
        (wurzel_main / "state").chmod(0o555)
    try:
        for _ in range(10):
            assert kodierdienst.main(argv) == 4
    finally:
        (wurzel_main / "state").chmod(0o755)
    logs = wurzel_main / "logs"
    assert not logs.exists() or list(logs.iterdir()) == []
    assert capsys.readouterr().out == ""


def test_main_laedt_keine_zugangsdatei_und_endet_auf_signal(wurzel_main, monkeypatch):
    import panda_sync.geheim.zugang as zugang

    def verboten(*a, **kw):
        raise AssertionError("Kodierdienst lädt Zugangsdaten")

    monkeypatch.setattr(zugang, "lade", verboten)
    monkeypatch.setattr(kodierdienst.Dienst, "takt", lambda self: os.kill(os.getpid(), 15) or 0.01)
    assert kodierdienst.main([]) == 0
    (log,) = (wurzel_main / "logs").iterdir()
    assert log.name.startswith("kodierung-") and log.name.endswith(".log")
    schritte = [json.loads(z).get("schritt") for z in log.read_text().splitlines()]
    assert schritte[0] == "dienst_start" and schritte[-1] == "dienst_ende"
    assert all("quelle" not in json.loads(z) for z in log.read_text().splitlines())


def test_unerwartete_ausnahme_ist_dienstfehler_mit_wachsendem_abstand(anlage, monkeypatch):
    d = anlage.dienst()
    aufrufe = []

    def takt():
        aufrufe.append(1)
        if len(aufrufe) == 4:
            d.stop.set()
            raise kodierdienst.Beendet
        raise RuntimeError("synthetisch")

    monkeypatch.setattr(d, "takt", takt)
    assert d.laufe() == 0
    fehler = anlage.schritte("dienst_fehler")
    assert len(fehler) == 3 and all(z["fehler"] == "interner_fehler" and "ort" in z for z in fehler)
    assert anlage.uhr.gewartet == [60, 120, 240]


def test_unlesbarer_state_ist_dienstfehler_ohne_zaehler(anlage, monkeypatch):
    k = anlage.auftrag()
    d = anlage.dienst()
    (anlage.wurzel / "state/state.json").write_text("{kaputt")
    with pytest.raises(ValueError):
        d.takt()
    assert anlage.stand()["fehlschlaege"] == {}


def test_leere_warteschlange_kein_logwachstum(anlage):
    d = anlage.dienst()
    vorher = len(anlage.logzeilen())
    for _ in range(20):
        assert d.takt() == kodierdienst.TAKT
    assert len(anlage.logzeilen()) == vorher


def test_herzschlag_thread_schreibt_letzten_fortschritt(anlage, monkeypatch):
    monkeypatch.setattr(kodierdienst, "HERZSCHLAG", 0.05)
    d = kodierdienst.Dienst(anlage.wurzel, anlage.log, uhr=anlage.uhr, warte=anlage.uhr.warte)
    d.starte()
    try:
        anlage.uhr.jetzt += timedelta(minutes=3)
        d.fortschritt()
        erwartet = zustand.zeitstempel(anlage.uhr.jetzt)
        for _ in range(100):
            if (anlage.stand() or {}).get("herzschlag") == erwartet:
                break
            threading.Event().wait(0.02)
        assert anlage.stand()["herzschlag"] == erwartet
        # Hängt die Hauptschleife, schreibt der Thread weiter, aber der Herzschlag altert.
        anlage.uhr.jetzt += timedelta(minutes=20)
        threading.Event().wait(0.2)
        assert anlage.stand()["herzschlag"] == erwartet
    finally:
        d.beende()


def test_herzschlag_in_jedem_zustand(anlage, monkeypatch):
    d = anlage.dienst()
    gesehen = []
    original = d.fortschritt

    def merke():
        gesehen.append(zustand.zeitstempel(anlage.uhr.jetzt))
        original()

    monkeypatch.setattr(d, "fortschritt", merke)
    d.takt()  # Auswahl ohne Auftrag
    assert len(gesehen) == 1
    anlage.auftrag()
    anlage.fake.konfiguriere(schlaf=1.2)
    d.takt()  # Auswahl, ffmpeg-Polls
    assert len(gesehen) >= 3


def test_gleichzeitig_schreiben_nur_ueber_speichere(anlage, monkeypatch):
    original = zustand.speichere_dienststand
    fremd = []

    def spion(ablage, daten):
        aufrufer = sys._getframe(1)
        if aufrufer.f_code.co_name != "speichere" or not isinstance(aufrufer.f_locals.get("self"),
                                                                   kodierdienst.Stand):
            fremd.append(aufrufer.f_code.co_name)
        return original(ablage, daten)

    monkeypatch.setattr(zustand, "speichere_dienststand", spion)
    d = anlage.dienst()
    schranke = threading.Barrier(3)
    ungueltig = []

    def schreiber():
        schranke.wait()
        for _ in range(100):
            d.fortschritt()
            d.stand.speichere()

    def leser():
        schranke.wait()
        for _ in range(200):
            if lade_dienststand(anlage.ablage) is None:
                ungueltig.append(1)

    threads = [threading.Thread(target=f) for f in (schreiber, schreiber, leser)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    anlage.auftrag()
    d.takt()
    fehler_beim_kodieren(monkeypatch, FfmpegFehler(Fehler.FFMPEG_FEHLER))
    anlage.auftrag(seit="2026-11-03T09:10:00.000000Z", ziel=ZIEL.replace("video", "zwei"))
    d.takt()
    assert ungueltig == [] and fremd == []


# M7 Ablagesperre im Dienst

def test_dienst_schreibt_state_nur_unter_ablagesperre(anlage, monkeypatch):
    original = zustand.speichere
    ohne = []

    def spion(ablage, s):
        try:
            sperre.nimm(anlage.wurzel, wartezeit=0).freigeben()
            ohne.append(1)
        except sperre.Gesperrt:
            pass
        return original(ablage, s)

    anlage.auftrag()
    anlage.auftrag(seit="2026-11-03T09:10:00.000000Z", ziel=ZIEL.replace("video", "zwei"))
    d = anlage.dienst()
    monkeypatch.setattr(zustand, "speichere", spion)
    d.takt()
    fehler_beim_kodieren(monkeypatch, FfmpegFehler(Fehler.FFMPEG_FEHLER))
    d.takt()
    assert ohne == [] and anlage.state().kodierung == {}


def test_sync_haelt_sperre_20_min_herzschlag_bleibt_frisch(anlage, monkeypatch):
    anlage.auftrag()
    d = anlage.dienst()
    halter = sperre.nimm(anlage.wurzel)
    alter = []
    beginn = anlage.uhr.jetzt
    naechster = [beginn + timedelta(seconds=kodierdienst.HERZSCHLAG)]

    def schlafe(sekunden):
        anlage.uhr.jetzt += timedelta(seconds=sekunden)
        while anlage.uhr.jetzt >= naechster[0]:
            d.stand.speichere()  # wie der Herzschlag-Thread alle 60 s
            herz = zustand.aus_zeitstempel(anlage.stand()["herzschlag"])
            alter.append((anlage.uhr.jetzt - herz).total_seconds())
            naechster[0] += timedelta(seconds=kodierdienst.HERZSCHLAG)
        if anlage.uhr.jetzt - beginn >= timedelta(minutes=20):
            halter.freigeben()

    monkeypatch.setattr(sperre, "_schlafe", schlafe)
    d.takt()
    assert len(alter) >= 19 and max(alter) <= 65
    assert anlage.state().kodierung == {}
    assert anlage.stand()["fehlschlaege"] == {}  # Warten zählt nicht
    # Sicht des Syncs: der Dienst gilt laut gepatchter Uhr als aktiv.
    from types import SimpleNamespace
    from panda_sync.lauf import Zustand
    from panda_sync.medien import kodierung
    monkeypatch.setattr(kodierung, "_jetzt", lambda: anlage.uhr.jetzt)
    anlage.auftrag(seit="2026-11-03T09:30:00.000000Z", ziel=ZIEL.replace("video", "offen"))
    u = SimpleNamespace(ablage=anlage.ablage, log=anlage.log, dry_run=False)
    assert kodierung.kodierstand(u, {980011}).zustand == Zustand.VOLLSTAENDIG
    assert anlage.schritte("kodierung_stand")[-1]["vergleich"] == "dienst_aktiv"


# M13 Fehlerklassen und Verwerfen (D63)

@pytest.mark.parametrize("fall,code", [
    ("exit", "ffmpeg_fehler"), ("muell", "ffmpeg_fehler"), ("timeout", "ffmpeg_timeout"),
    ("zu_gross", "video_zu_gross"), ("abgelehnt", "unterprozess_abgelehnt"),
])
def test_kodierfehler_sofort_verworfen_alte_fassung_bleibt(anlage, monkeypatch, fall, code):
    ziel, alt = _mit_altem_ziel(anlage)
    mtime = ziel.stat().st_mtime_ns
    k = anlage.auftrag()
    if fall in ("exit", "muell"):
        anlage.fake.konfiguriere(modus=fall)
    else:
        fehler_beim_kodieren(monkeypatch, UnterprozessAbgelehnt() if fall == "abgelehnt"
                             else FfmpegFehler(Fehler(code)))
    commits = []
    original = zustand.speichere
    geloescht_vor_commit = []

    def zaehle(ablage, s):
        geloescht_vor_commit.append(not (anlage.wurzel / "state/teile" / f"{k}.teil").exists())
        commits.append(1)
        return original(ablage, s)

    monkeypatch.setattr(zustand, "speichere", zaehle)
    d = anlage.dienst()
    d.takt()
    assert len(commits) == 1 and geloescht_vor_commit == [False]
    s = anlage.state()
    assert s.kodierung == {} and s.teile == {} and anlage.teildateien() == []
    assert ziel.read_bytes() == b"alte fassung" and ziel.stat().st_mtime_ns == mtime and s.dateien == [alt]
    stand = anlage.stand()
    (m,) = stand["verworfen"]
    assert (m["auftrag"], m["kurs"], m["cmid"], m["fehler"]) == (k, 980011, 106, code)
    assert stand["fehlschlaege"] == {} and stand["wiederholungen"] == {} and stand["versuch"] is None
    (z,) = anlage.schritte("auftrag_verworfen")
    assert z["fehler"] == code and z["vergleich"] == "neu_laden" and z["ids"] == [980011, 106]
    assert len(anlage.fake.starts()) <= 1


def test_fremdes_signal_sofort_erneut_beim_dritten_verworfen(anlage):
    k = anlage.auftrag()
    anlage.fake.konfiguriere(modus="sigkill")
    d = anlage.dienst()
    for anzahl in (1, 2):
        assert d.takt() == 0
        stand = anlage.stand()
        assert stand["fehlschlaege"][k]["anzahl"] == anzahl and stand["versuch"] is None
        assert anlage.schritte("auftrag_wiederholung")[-1]["vergleich"] == "signal"
    assert anlage.uhr.gewartet == []  # kein Abstand
    d.takt()
    assert len(anlage.fake.starts()) == 3
    assert anlage.state().kodierung == {} and anlage.stand()["verworfen"][0]["fehler"] == "ffmpeg_fehler"


def test_exit_255_nach_fremdem_sigterm_ist_unterbrechung(anlage):
    """MZ-R5: ffmpeg fängt SIGTERM/SIGINT selbst ab und endet mit 255 statt per Signal."""
    k = anlage.auftrag()
    anlage.fake.konfiguriere(modus="exit255")
    d = anlage.dienst()
    assert d.takt() == 0
    stand = anlage.stand()
    assert stand["fehlschlaege"][k]["anzahl"] == 1 and stand["verworfen"] == []
    assert anlage.schritte("auftrag_wiederholung")[-1]["vergleich"] == "signal"
    assert k in anlage.state().kodierung and anlage.uhr.gewartet == []


def test_offener_versuch_beim_start_ist_absturz(anlage):
    k = anlage.auftrag()
    qi = anlage.state().kodierung[k]["quellinhalt_sha256"]
    d = anlage.dienst()
    for runde in (1, 2, 3):
        with d.stand:
            d.stand.daten["versuch"] = {"auftrag": k, "quellinhalt_sha256": qi, "beginn": ZEIT, "abbruch": None}
        d.stand.speichere()
        absturz(anlage, d)
        d = anlage.dienst()  # Neustart liest den offenen Versuch; die Prüfung läuft am Anfang des Takts
        d._absturz(anlage.state())
        stand = anlage.stand()
        assert stand["versuch"] is None
        if runde < 3:
            assert stand["fehlschlaege"][k]["anzahl"] == runde
            assert anlage.schritte("auftrag_wiederholung")[-1]["fehler"] == "kodierung_absturz"
    assert anlage.state().kodierung == {} and anlage.fake.starts() == []
    assert anlage.stand()["verworfen"][0]["fehler"] == "kodierung_absturz"


def test_abgebrochener_versuch_zaehlt_nicht(anlage):
    k = anlage.auftrag()
    d = anlage.dienst()
    with d.stand:
        d.stand.daten["versuch"] = {"auftrag": k, "quellinhalt_sha256": anlage.state().kodierung[k][
            "quellinhalt_sha256"], "beginn": ZEIT, "abbruch": ZEIT}
    d.stand.speichere()
    d.takt()
    assert anlage.stand()["fehlschlaege"] == {} and anlage.state().kodierung == {}


@pytest.mark.parametrize("art", ["enospc", "ziel_belegt"])
def test_uebernahmefehler_drei_versuche_ein_ffmpeg_dann_ein_fehlschlag(anlage, monkeypatch, art):
    k = anlage.auftrag()
    d = anlage.dienst()
    if art == "enospc":
        voll_unter_data(monkeypatch, d)
        code = "ablage_schreibfehler"
    else:
        def belegen():
            s = anlage.state()
            s.dateien.append(DateiEintrag("/pluginfile.php/1/fremd.mp4", None, 1, None, "0" * 64, ZIEL))
            speichere(anlage.ablage, s)
        eingriff(monkeypatch, belegen)
        code = "pfad_ungueltig"
    d.takt()
    assert len(anlage.fake.starts()) == 1 and anlage.uhr.gewartet == [60, 120]
    stand = anlage.stand()
    assert stand["fehlschlaege"][k]["anzahl"] == 1 and stand["wiederholungen"][k]["fehler"] == code
    assert not any("memfd:panda-ffmpeg" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())


def test_fehlende_rohdatei_abstand_waechst_dritter_verworfen(anlage):
    k = anlage.auftrag()
    (anlage.wurzel / "state/teile" / f"{k}.teil").unlink()
    d = anlage.dienst()
    d.takt()
    assert anlage.stand()["fehlschlaege"][k]["anzahl"] == 1
    assert d.takt() == kodierdienst.TAKT  # im Abstand nicht berechtigt
    anlage.uhr.jetzt += timedelta(minutes=1)
    d.takt()
    assert anlage.stand()["fehlschlaege"][k]["anzahl"] == 2
    anlage.uhr.jetzt += timedelta(minutes=1)
    assert d.takt() == kodierdienst.TAKT
    anlage.uhr.jetzt += timedelta(minutes=1)
    d.takt()
    assert anlage.state().kodierung == {} and anlage.stand()["verworfen"][0]["fehler"] == "rohquelle_geaendert"
    assert anlage.fake.starts() == []
    assert [kodierdienst.abstand(n) for n in (1, 2, 3, 6, 7, 20)] == [60, 120, 240, 1920, 3600, 3600]


def test_zaehler_je_auftrag_a_und_b(anlage, monkeypatch):
    a = anlage.auftrag(seit="2026-11-03T08:00:00.000000Z")
    b = anlage.auftrag(seit="2026-11-03T08:30:00.000000Z", ziel=ZIEL.replace("video", "b"))
    anlage.fake.konfiguriere(modus="sigkill")
    d = anlage.dienst()
    d.takt()  # A scheitert (ältester)
    original = d._waehle

    def nur(id_):
        def waehle(snapshot):
            gewaehlt = original(snapshot)
            return (id_, snapshot.kodierung[id_]) if id_ in snapshot.kodierung else gewaehlt
        return waehle

    anlage.fake.konfiguriere()
    monkeypatch.setattr(d, "_waehle", nur(b))
    d.takt()  # B dazwischen übernommen
    assert b not in anlage.state().kodierung
    anlage.fake.konfiguriere(modus="sigkill")
    monkeypatch.setattr(d, "_waehle", original)
    d.takt()
    assert anlage.stand()["fehlschlaege"][a]["anzahl"] == 2
    d.takt()
    assert a not in anlage.state().kodierung
    assert [m["auftrag"] for m in anlage.stand()["verworfen"]] == [a]


def test_erfolg_und_neuer_quellinhalt_setzen_zaehler_zurueck(anlage):
    k = anlage.auftrag()
    anlage.fake.konfiguriere(modus="sigkill")
    d = anlage.dienst()
    d.takt()
    assert anlage.stand()["fehlschlaege"][k]["anzahl"] == 1
    # Neuer Quellinhalt unter derselben ID: Zähler beginnt bei 1.
    s = anlage.state()
    teil = anlage.wurzel / "state/teile" / f"{k}.teil"
    teil.write_bytes(anlage.clips["mp3"].read_bytes())
    s.teile[k]["sha256"] = _sha(teil.read_bytes())
    s.teile[k]["laenge"] = teil.stat().st_size
    s.kodierung[k]["quellinhalt_sha256"] = _sha(teil.read_bytes())
    speichere(anlage.ablage, s)
    d.takt()
    assert anlage.stand()["fehlschlaege"][k]["anzahl"] == 1
    anlage.fake.konfiguriere()
    d.takt()
    stand = anlage.stand()
    assert stand["fehlschlaege"] == {} and stand["wiederholungen"] == {} and stand["verworfen"] == []


def test_neu_eingereihter_auftrag_gleiche_id_neues_seit_erbt_keinen_zaehler(anlage):
    k = anlage.auftrag()
    anlage.fake.konfiguriere(modus="sigkill")
    d = anlage.dienst()
    d.takt()
    d.takt()
    assert anlage.stand()["fehlschlaege"][k]["anzahl"] == 2
    s = anlage.state()
    s.kodierung[k]["seit"] = "2026-11-03T09:59:00.000000Z"
    speichere(anlage.ablage, s)
    d.takt()
    assert k in anlage.state().kodierung and anlage.stand()["fehlschlaege"][k]["anzahl"] == 1


def test_sigterm_waehrend_ffmpeg_zaehlt_nicht(anlage):
    k = anlage.auftrag()
    anlage.fake.konfiguriere(schlaf=5)
    d = anlage.dienst()
    threading.Timer(0.8, d.stop.set).start()
    with pytest.raises(kodierdienst.Beendet):
        d.takt()
    stand = anlage.stand()
    assert stand["versuch"]["auftrag"] == k and stand["versuch"]["abbruch"] is not None
    assert stand["fehlschlaege"] == {} and k in anlage.state().kodierung
    assert not any("memfd:panda-ffmpeg" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())
    pid = anlage.fake.starts()[0]["pid"]
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_auftrag_zwischen_entscheidung_und_commit_geaendert_keine_meldung(anlage, monkeypatch):
    k = anlage.auftrag()

    @contextmanager
    def fehler_und_aenderung(*a, **kw):
        s = anlage.state()
        s.kodierung[k]["seit"] = "2026-11-03T09:59:00.000000Z"  # Sync hat neu eingereiht
        speichere(anlage.ablage, s)
        raise FfmpegFehler(Fehler.FFMPEG_FEHLER)
        yield

    monkeypatch.setattr(kodierdienst, "kodiere_strom", fehler_und_aenderung)
    anlage.dienst().takt()
    assert k in anlage.state().kodierung and anlage.teildateien() == [f"{k}.teil"]
    assert anlage.stand()["verworfen"] == []
    (z,) = anlage.schritte("auftrag_verworfen")
    assert z["vergleich"] == "auftrag_geaendert"


def test_verwerfen_commit_meldung_und_loeschen_unter_der_ablagesperre(anlage, monkeypatch):
    """MZ-R2: Reihenfolge nach N-7 (Commit → Meldung → Löschen), alles unter der Ablagesperre."""
    k = anlage.auftrag()
    d = anlage.dienst()
    ereignisse = []

    def gesperrt():
        try:
            sperre.nimm(anlage.wurzel, wartezeit=0).freigeben()
            return False
        except sperre.Gesperrt:
            return True

    original_state, original_stand, original_loesche = zustand.speichere, kodierdienst.Stand.speichere, d.ablage.loesche_teil

    def commit(ablage, s):
        ereignisse.append(("commit", gesperrt()))
        return original_state(ablage, s)

    def meldung(self):
        if self.daten["verworfen"]:
            ereignisse.append(("meldung", gesperrt()))
        return original_stand(self)

    def loeschen(pfad):
        ereignisse.append(("loeschen", gesperrt()))
        return original_loesche(pfad)

    monkeypatch.setattr(zustand, "speichere", commit)
    monkeypatch.setattr(kodierdienst.Stand, "speichere", meldung)
    monkeypatch.setattr(d.ablage, "loesche_teil", loeschen)
    fehler_beim_kodieren(monkeypatch, FfmpegFehler(Fehler.FFMPEG_FEHLER))
    d.takt()
    assert ereignisse[:3] == [("commit", True), ("meldung", True), ("loeschen", True)]
    assert anlage.state().kodierung == {} and anlage.teildateien() == [] and len(anlage.stand()["verworfen"]) == 1


def test_absturz_nach_schritt_eins_des_verwerfens_ohne_meldung(anlage, monkeypatch):
    k = anlage.auftrag()
    d = anlage.dienst()
    fehler_beim_kodieren(monkeypatch, FfmpegFehler(Fehler.FFMPEG_FEHLER))
    original = kodierdienst.Stand.speichere
    zaehler = []

    def stirbt(self):
        zaehler.append(1)
        if len(zaehler) == 2:  # 1: Versuch setzen, 2: Meldung nach dem State-Commit
            raise SystemExit("Absturz")
        return original(self)

    monkeypatch.setattr(kodierdienst.Stand, "speichere", stirbt)
    with pytest.raises(SystemExit):
        d.takt()
    monkeypatch.setattr(kodierdienst.Stand, "speichere", original)
    absturz(anlage, d)
    assert anlage.state().kodierung == {}
    assert anlage.stand()["verworfen"] == []  # keine falsche Exit-1-Meldung
    d2 = anlage.dienst()
    d2.takt()  # offener Versuch gilt einem verschwundenen Auftrag: still verworfen
    stand = anlage.stand()
    assert stand["versuch"] is None and stand["verworfen"] == [] and stand["fehlschlaege"] == {}


def test_absturz_nach_schritt_zwei_freie_rohdatei(anlage, monkeypatch):
    k = anlage.auftrag()
    d = anlage.dienst()
    fehler_beim_kodieren(monkeypatch, FfmpegFehler(Fehler.FFMPEG_FEHLER))

    def absturz(*a, **kw):
        raise SystemExit("Absturz")

    monkeypatch.setattr(d.ablage, "loesche_teil", absturz)
    with pytest.raises(SystemExit):
        d.takt()
    assert anlage.state().teile == {} and anlage.teildateien() == [f"{k}.teil"]
    assert len(anlage.stand()["verworfen"]) == 1


def test_ffmpeg_fehler_bei_geaenderter_eingabe_ist_rohquelle_geaendert(anlage, monkeypatch):
    k = anlage.auftrag()
    teil = anlage.wurzel / "state/teile" / f"{k}.teil"

    @contextmanager
    def aendert_und_scheitert(*a, **kw):
        teil.write_bytes(b"anders")
        raise FfmpegFehler(Fehler.FFMPEG_FEHLER)
        yield

    monkeypatch.setattr(kodierdienst, "kodiere_strom", aendert_und_scheitert)
    anlage.dienst().takt()
    assert k in anlage.state().kodierung and anlage.stand()["verworfen"] == []
    assert anlage.stand()["wiederholungen"][k]["fehler"] == "rohquelle_geaendert"


# Meldungen ohne Verdrängen (N-9) und Gemeldet-Marke (N-6)

def test_wiederholungen_ein_eintrag_je_auftrag_verwerfung_bleibt(anlage):
    k = anlage.auftrag()
    v = anlage.auftrag(seit="2026-11-03T08:00:00.000000Z", ziel=ZIEL.replace("video", "v"), kurs=5, cmid=9)
    d = anlage.dienst()
    snapshot = anlage.state()
    d._verwerfe(v, snapshot.kodierung[v], Fehler.FFMPEG_FEHLER)
    job = anlage.state().kodierung[k]
    speichern = d.stand.speichere
    d.stand.speichere = lambda: None  # 5000 fsyncs sparen; der Inhalt wird am Ende einmal geschrieben
    for i in range(5000):
        with d.stand:
            d.stand.daten["fehlschlaege"].pop(k, None)
        d._fehlschlag(k, job, kodierdienst._Fehlschlag(Fehler.KODIERUNG_ABSTURZ, "unterbrechung"))
    speichern()
    stand = anlage.stand()
    assert list(stand["wiederholungen"]) == [k] and stand["wiederholungen"][k]["anzahl"] == 5000
    assert [m["auftrag"] for m in stand["verworfen"]] == [v]


def test_von_der_marke_abgedeckte_verwerfungen_fallen_heraus(anlage):
    d = anlage.dienst()
    with d.stand:
        epoche = d.stand.daten["epoche"]
        d.stand.daten["verworfen"] = [
            {"nr": n, "auftrag": f"{n:016x}", "kurs": kurs, "cmid": None, "fehler": "ffmpeg_fehler", "zeit": ZEIT}
            for n, kurs in ((1, 1), (2, 2), (3, 1))]
        d.stand.daten["naechste_nr"] = 4
    d.stand.speichere()
    s = anlage.state()
    s.kodiermeldungen = {"1": {"epoche": epoche, "nr": 1}, "2": {"epoche": "f" * 32, "nr": 9}}
    speichere(anlage.ablage, s)
    d.takt()
    assert [m["nr"] for m in anlage.stand()["verworfen"]] == [2, 3]


def test_ueber_1000_ungemeldete_aelteste_faellt_heraus(anlage):
    d = anlage.dienst()
    with d.stand:
        d.stand.daten["verworfen"] = [
            {"nr": n, "auftrag": f"{n:016x}", "kurs": 1, "cmid": None, "fehler": "ffmpeg_fehler", "zeit": ZEIT}
            for n in range(1, 1002)]
        d.stand.daten["naechste_nr"] = 1002
    d.stand.speichere()
    d.takt()
    assert [m["nr"] for m in anlage.stand()["verworfen"]] == list(range(2, 1002))
    (z,) = anlage.schritte("dienst_fehler")
    assert z["anzahl"] == 1


# M14 Dienstlog

def test_dienstlog_nur_positivliste(anlage):
    anlage.auftrag()
    anlage.auftrag(seit="2026-11-03T09:10:00.000000Z", ziel=ZIEL.replace("video", "zwei"))
    d = anlage.dienst()
    d.takt()
    anlage.fake.konfiguriere(modus="exit")
    d.takt()
    d.beende()
    (datei,) = (anlage.wurzel / "logs").iterdir()
    assert datei.name.startswith("kodierung-") and datei.name.endswith("Z.log")
    zeilen = anlage.logzeilen()
    assert not any(z.get("fehler") == "log_feld_unzulaessig" for z in zeilen)
    assert {z.get("schritt") for z in zeilen} >= {"dienst_start", "auftrag_start", "ffmpeg", "auftrag_uebernommen",
                                                  "auftrag_verworfen", "dienst_ende"}
    assert all("quelle" not in z for z in zeilen)
