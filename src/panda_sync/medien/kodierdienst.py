"""Kodierdienst `encode-videos` (Plan Medien-zweistufig §4.3, §5, §6; D58–D63).

Ohne Netz und ohne Secrets (leeres Register, §8), streng seriell: höchstens ein `ffmpeg` (D60). Wählt ohne
Sperre aus einem Snapshot von `state.json`, kodiert in einen memfd und übernimmt unter der Ablagesperre nur,
wenn Auftrag und Rohquelle noch gelten. Fehler nach D63: Kodierfehler sofort verwerfen, Unterbrechungen sofort
erneut, I/O- und Übernahmefehler mit Abstand; nach drei Fehlschlägen in Folge verwerfen. Der nächste Sync lädt
ein verworfenes Original neu.
"""

import copy
import os
import re
import signal
import sys
import threading
import time
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path

from panda_sync.ablage import sperre
from panda_sync.ablage import state as zustand
from panda_sync.ablage.ablage import Ablage, PfadUngueltig
from panda_sync.ablage.state import QUELLINHALT_PFAD, DateiEintrag, ist_datenpfad, zeitstempel
from panda_sync.ausgabe.fehler import Fehler, ort_von
from panda_sync.ausgabe.log import Log, entzaehme_bibliotheken, installiere_fehlerkanaele, zaehme_bibliotheken
from panda_sync.geheim.register import SecretRegister
from panda_sync.medien.download import lies, sha256
from panda_sync.medien.kodierung import quellinhalt
from panda_sync.medien.video import kodiere_strom
from panda_sync.netz.unterprozess import FfmpegFehler, UnterprozessAbgelehnt

# Feste Takte und Grenzen (Plan §3); keine Konfiguration.
TAKT = 60
HERZSCHLAG = 60
SPERRTAKT = 5
MAX_FEHLSCHLAEGE = 3
MAX_UEBERNAHMEN = 3
MAX_VERWORFEN = 1000
EXIT_OK, EXIT_FEHLER, EXIT_AUFRUF = 0, 1, 4
VERZEICHNISSE = ("data", "logs", "state")


def abstand(anzahl: int) -> int:
    """1, 2, 4, … Minuten, höchstens 60 (Sekunden)."""
    return min(3600, 60 * 2 ** (anzahl - 1))


def _ids(eintrag) -> list[int]:
    return [i for i in (eintrag["kurs"], eintrag["cmid"]) if i is not None]


class Beendet(Exception):
    """SIGTERM oder SIGINT: `ffmpeg` beenden, nichts zu Ende kodieren; der Auftrag bleibt offen (§6.2)."""


class _Fehlschlag(Exception):
    """Auftragsbezogener Fehlschlag; `art` ist `unterbrechung` (ohne Abstand) oder `io` (mit Abstand)."""

    def __init__(self, fehler: Fehler, art: str, *, vergleich: str | None = None, uebernahme: bool = False):
        self.fehler = fehler
        self.art = art
        self.vergleich = vergleich
        self.uebernahme = uebernahme  # mit derselben Ausgabe erneut übernehmbar
        super().__init__(fehler.value)


class Stand:
    """Dienststand im Speicher; Hauptschleife und Herzschlag-Thread ändern ihn nur unter dem Lock (N-2)."""

    def __init__(self, ablage: Ablage, daten: dict):
        self._ablage = ablage
        self.daten = daten
        self._lock = threading.RLock()

    def __enter__(self):
        self._lock.acquire()
        return self.daten

    def __exit__(self, *_):
        self._lock.release()

    def speichere(self) -> None:
        """Einziger Schreibweg für `state/kodierdienst.json`: Abbild und Schreiben unter demselben Lock."""
        with self._lock:
            zustand.speichere_dienststand(self._ablage, copy.deepcopy(self.daten))


class Dienst:
    def __init__(self, wurzel: Path, log: Log, *, uhr=None, warte=None):
        self.wurzel = Path(wurzel).absolute()
        self.log = log
        self.register = SecretRegister()  # leer: der Dienst kennt kein Laufsecret (§8)
        self.ablage = Ablage(self.wurzel, self.register, log)
        self.uhr = uhr or (lambda: datetime.now(UTC))
        self._warte = warte
        self.stop = threading.Event()
        self.stand: Stand | None = None
        self._dienstsperre = None
        self._ende_herzschlag = threading.Event()
        self._herzschlag = None
        self._nicht_vor: dict[str, tuple[str, datetime]] = {}
        self._beendet = False

    # Lebenszyklus

    def starte(self, *, herzschlag: bool = True) -> None:
        self.log.ereignis(schritt="dienst_start")
        gemeldet = []

        def warten():
            if self.stop.is_set():
                raise Beendet
            if not gemeldet:
                gemeldet.append(True)
                self.log.ereignis(schritt="dienst_wartet")

        self._dienstsperre = sperre.nimm(self.wurzel, sperre.DIENST, wartezeit=None, takt=SPERRTAKT,
                                         beim_warten=warten)
        self.stand = Stand(self.ablage, zustand.lade_dienststand(self.ablage) or zustand.neuer_dienststand())
        self.fortschritt()
        self.stand.speichere()
        if herzschlag:
            self._herzschlag = threading.Thread(target=self._herzschlag_schleife, name="herzschlag", daemon=True)
            self._herzschlag.start()

    def _herzschlag_schleife(self) -> None:
        while not self._ende_herzschlag.wait(HERZSCHLAG):
            try:
                self.stand.speichere()
            except Exception as exc:
                self.log.ereignis(stufe="fehler", schritt="dienst_fehler", fehler=Fehler.INTERNER_FEHLER,
                                  ort=ort_von(exc))

    def beende(self) -> None:
        if self._beendet:
            return
        self._beendet = True
        self._ende_herzschlag.set()
        if self._herzschlag is not None:
            self._herzschlag.join()
        try:
            if self.stand is not None:
                self.stand.speichere()
        finally:
            if self._dienstsperre is not None:
                self._dienstsperre.freigeben()
            self.log.ereignis(schritt="dienst_ende")

    def laufe(self) -> int:
        """Nach dem Start endet die Schleife nur auf Signal; Ausnahmen sind Dienstfehler mit Abstand."""
        fehler = 0
        try:
            while True:
                try:
                    pause = self.takt()
                    fehler = 0
                except Beendet:
                    raise
                except Exception as exc:
                    fehler += 1
                    self.log.ereignis(stufe="fehler", schritt="dienst_fehler", fehler=Fehler.INTERNER_FEHLER,
                                      ort=ort_von(exc))
                    pause = abstand(fehler)
                if pause:
                    self.warte(pause)
        except Beendet:
            return EXIT_OK

    # Fortschritt und Warten

    def fortschritt(self) -> None:
        """Herzschlag meldet den letzten Fortschritt, nicht die Uhrzeit; ein Stop-Signal endet hier."""
        if self.stop.is_set():
            raise Beendet
        with self.stand as d:
            d["herzschlag"] = zeitstempel(self.uhr())

    def warte(self, sekunden: float) -> None:
        if self._warte is not None:
            self._warte(sekunden)
        else:
            ende = time.monotonic() + sekunden
            while (rest := ende - time.monotonic()) > 0:
                if self.stop.wait(min(SPERRTAKT, rest)):
                    raise Beendet
                self.fortschritt()
        self.fortschritt()

    def _ablagesperre(self):
        return sperre.nimm(self.wurzel, wartezeit=None, takt=SPERRTAKT, beim_warten=self.fortschritt)

    # Takt

    def takt(self) -> float:
        """Ein Durchgang; liefert die Pause bis zum nächsten (0 nach einem bearbeiteten Auftrag)."""
        self.fortschritt()
        snapshot = zustand.lade(self.ablage)
        self._raeume(snapshot)
        self._absturz(snapshot)
        gewaehlt = self._waehle(snapshot)
        if gewaehlt is None:
            return TAKT
        self._bearbeite(*gewaehlt, snapshot)
        return 0

    def _raeume(self, snapshot) -> None:
        auftraege = snapshot.kodierung
        verdraengt = 0
        with self.stand as d:
            geaendert = False
            for k, f in list(d["fehlschlaege"].items()):
                a = auftraege.get(k)
                if a is None or a["quellinhalt_sha256"] != f["quellinhalt_sha256"] or a["seit"] != f["seit"]:
                    del d["fehlschlaege"][k]
                    geaendert = True
            for k in list(d["wiederholungen"]):
                if k not in auftraege:
                    del d["wiederholungen"][k]
                    geaendert = True

            def gemeldet(m):
                marke = snapshot.kodiermeldungen.get(str(m["kurs"]))
                return marke is not None and marke["epoche"] == d["epoche"] and marke["nr"] >= m["nr"]

            behalten = [m for m in d["verworfen"] if not gemeldet(m)]
            if len(behalten) > MAX_VERWORFEN:
                verdraengt = len(behalten) - MAX_VERWORFEN
                behalten = behalten[verdraengt:]
            if len(behalten) != len(d["verworfen"]):
                d["verworfen"] = behalten
                geaendert = True
        for k in list(self._nicht_vor):
            if k not in auftraege:
                del self._nicht_vor[k]
        if verdraengt:
            self.log.ereignis(stufe="fehler", schritt="dienst_fehler", vergleich="meldungen_verdraengt",
                              anzahl=verdraengt)
        if geaendert:
            self.stand.speichere()

    def _absturz(self, snapshot) -> None:
        """Ein offener Versuch ohne `abbruch` stammt von einem Absturz: Unterbrechung `kodierung_absturz`."""
        with self.stand as d:
            versuch = d["versuch"]
        if versuch is None:
            return
        a = snapshot.kodierung.get(versuch["auftrag"])
        if versuch["abbruch"] is None and a is not None and a["quellinhalt_sha256"] == versuch["quellinhalt_sha256"]:
            self._fehlschlag(versuch["auftrag"], a, _Fehlschlag(Fehler.KODIERUNG_ABSTURZ, "unterbrechung"))
            return
        with self.stand as d:
            d["versuch"] = None
        self.stand.speichere()

    def _waehle(self, snapshot):
        jetzt = self.uhr()
        kandidaten = []
        for k, a in snapshot.kodierung.items():
            gesperrt = self._nicht_vor.get(k)
            if gesperrt is not None and gesperrt[0] == a["seit"] and jetzt < gesperrt[1]:
                continue
            if all((snapshot.teile.get(e) or {}).get("vollstaendig") is True for e in a["eingaben"]):
                kandidaten.append((a["seit"], k))
        if not kandidaten:
            return None
        _, k = min(kandidaten)
        return k, snapshot.kodierung[k]

    # Prüfungen

    def _eingaben(self, auftrag, s) -> list[Path]:
        """Größe und SHA-256 jeder Rohdatei gegen `teile` und den Quellinhalt des Auftrags."""
        pfade, hashes = [], []
        for k in auftrag["eingaben"]:
            teil = s.teile.get(k) or {}
            pfad = self.wurzel / "state" / "teile" / f"{k}.teil"
            try:
                gueltig = (teil.get("vollstaendig") is True and not pfad.is_symlink() and pfad.is_file()
                           and pfad.stat().st_size == teil.get("laenge") and sha256(pfad) == teil.get("sha256"))
            except OSError:
                gueltig = False
            if not gueltig:
                raise _Fehlschlag(Fehler.ROHQUELLE_GEAENDERT, "io")
            pfade.append(pfad)
            hashes.append(teil["sha256"])
        if quellinhalt(auftrag["quellpfad"], hashes) != auftrag["quellinhalt_sha256"]:
            raise _Fehlschlag(Fehler.ROHQUELLE_GEAENDERT, "io")
        return pfade

    def _unveraendert(self, auftrag, s) -> bool:
        try:
            self._eingaben(auftrag, s)
            return True
        except _Fehlschlag:
            return False

    def _pruefe_belegung(self, s, rel: str, quellpfad: str, uebernahme: bool) -> None:
        vorhanden = next((e for e in s.dateien if e.lokaler_pfad == rel), None)
        if vorhanden is not None and vorhanden.quellpfad != quellpfad:
            raise _Fehlschlag(Fehler.PFAD_UNGUELTIG, "io", vergleich="ziel_belegt", uebernahme=uebernahme)

    def _ziel(self, auftrag, s, *, uebernahme: bool) -> Path:
        """Hauptziel ist das aktuelle `teile[eingaben[0]].ziel`, das B bei Ordnerbewegungen mitführt."""
        rel = (s.teile.get(auftrag["eingaben"][0]) or {}).get("ziel")
        try:
            if not ist_datenpfad(rel):
                raise PfadUngueltig
            ziel = self.wurzel / rel
            self.ablage._teile(ziel, ("data",))
        except PfadUngueltig:
            raise _Fehlschlag(Fehler.PFAD_UNGUELTIG, "io", uebernahme=uebernahme) from None
        self._pruefe_belegung(s, rel, auftrag["quellpfad"], uebernahme)
        return ziel

    # Bearbeitung

    def _bearbeite(self, k: str, auftrag: dict, snapshot) -> None:
        try:
            eingaben = self._eingaben(auftrag, snapshot)
            self._ziel(auftrag, snapshot, uebernahme=False)
        except _Fehlschlag as f:
            self._fehlschlag(k, auftrag, f)
            return
        with self.stand as d:
            d["versuch"] = {"auftrag": k, "quellinhalt_sha256": auftrag["quellinhalt_sha256"],
                            "beginn": zeitstempel(self.uhr()), "abbruch": None}
        self.stand.speichere()
        self.log.ereignis(schritt="auftrag_start", ids=_ids(auftrag))
        try:
            try:
                with kodiere_strom(eingaben[0], self.wurzel, self.register, self.log,
                                   audio_eingabe=eingaben[1] if len(eingaben) == 2 else None,
                                   audio=auftrag["audio"], dauer=auftrag["dauer"],
                                   fortschritt=self.fortschritt) as strom:
                    uebernommen = self._uebernimm(k, auftrag, strom)
                if uebernommen:
                    self._erfolg(k, auftrag)
            except _Fehlschlag as f:
                self._fehlschlag(k, auftrag, f)
            except FfmpegFehler as exc:
                if exc.signal:
                    self._fehlschlag(k, auftrag, _Fehlschlag(exc.fehler, "unterbrechung", vergleich="signal"))
                elif not self._unveraendert(auftrag, snapshot):
                    self._fehlschlag(k, auftrag, _Fehlschlag(Fehler.ROHQUELLE_GEAENDERT, "io"))
                else:
                    self._verwerfe(k, auftrag, exc.fehler)
            except UnterprozessAbgelehnt:
                self._verwerfe(k, auftrag, Fehler.UNTERPROZESS_ABGELEHNT)
        except Beendet:
            with self.stand as d:
                if d["versuch"] is not None:
                    d["versuch"]["abbruch"] = zeitstempel(self.uhr())
            self.stand.speichere()
            raise
        except Exception:
            with self.stand as d:
                d["versuch"] = None
            self.stand.speichere()
            raise

    def _uebernimm(self, k: str, auftrag: dict, strom) -> bool:
        """Höchstens drei Übernahmeversuche mit derselben Ausgabe, Abstand 1 und 2 min."""
        for nr in range(MAX_UEBERNAHMEN):
            try:
                with self._ablagesperre():
                    return self._uebernahme(k, auftrag, strom)
            except _Fehlschlag as f:
                if not f.uebernahme or nr == MAX_UEBERNAHMEN - 1:
                    raise
            self.warte(abstand(nr + 1))
        return False  # nicht erreichbar

    def _uebernahme(self, k: str, auftrag: dict, strom) -> bool:
        """Unter der Ablagesperre (Plan §5): prüfen, schreiben, ein State-Commit, danach Rohdateien löschen."""
        aktuell = zustand.lade(self.ablage)
        a = aktuell.kodierung.get(k)
        if (a is None or a["quellinhalt_sha256"] != auftrag["quellinhalt_sha256"]
                or a["eingaben"] != auftrag["eingaben"]):
            self.log.ereignis(schritt="auftrag_verworfen", vergleich="auftrag_geaendert", ids=_ids(auftrag))
            with self.stand as d:
                d["versuch"] = None
            self.stand.speichere()
            return False
        self._eingaben(a, aktuell)
        ziel = self._ziel(a, aktuell, uebernahme=True)
        quellhash = a["quellinhalt_sha256"] if QUELLINHALT_PFAD.fullmatch(a["quellpfad"]) else None
        eintraege = []

        def eintrag(pfad):
            def baue(temp):
                eintraege.append(DateiEintrag(
                    a["quellpfad"], **a["version"], sha256=sha256(temp),
                    lokaler_pfad=str(pfad.relative_to(self.wurzel)), kodiert=True,
                    spuren=copy.deepcopy(a["spuren"]), quellidentitaet=a["quellidentitaet"],
                    quellinhalt_sha256=quellhash))
            return baue

        try:
            self.ablage.schreibe_strom(ziel, strom, vor_ersetzen=eintrag(ziel))
        except OSError:
            raise _Fehlschlag(Fehler.ABLAGE_SCHREIBFEHLER, "io", uebernahme=True) from None
        except PfadUngueltig:
            raise _Fehlschlag(Fehler.PFAD_UNGUELTIG, "io", uebernahme=True) from None
        for kopie in a["kopien"]:
            bisher = len(eintraege)
            try:
                if not ist_datenpfad(kopie["ziel"]):
                    raise PfadUngueltig
                self._pruefe_belegung(aktuell, kopie["ziel"], a["quellpfad"], True)
                ziel_kopie = self.wurzel / kopie["ziel"]
                self.ablage.schreibe_strom(ziel_kopie, lies(ziel), vor_ersetzen=eintrag(ziel_kopie))
            except (OSError, PfadUngueltig, _Fehlschlag) as exc:
                # Die Hauptübernahme gilt; die Kopie holt der nächste Sync über `_kopiere` nach.
                del eintraege[bisher:]
                code = Fehler.ABLAGE_SCHREIBFEHLER if isinstance(exc, OSError) else Fehler.PFAD_UNGUELTIG
                self.log.ereignis(stufe="warnung", schritt="auftrag_uebernommen", fehler=code, ids=_ids(kopie))
        neu = {e.lokaler_pfad for e in eintraege}
        aktuell.dateien = [e for e in aktuell.dateien if e.lokaler_pfad not in neu] + eintraege
        del aktuell.kodierung[k]
        for e in a["eingaben"]:
            aktuell.teile.pop(e, None)
        try:
            zustand.speichere(self.ablage, aktuell)
        except OSError:
            raise _Fehlschlag(Fehler.ABLAGE_SCHREIBFEHLER, "io", uebernahme=True) from None
        self._loesche_rohdateien(a)
        return True

    def _loesche_rohdateien(self, auftrag) -> None:
        for e in auftrag["eingaben"]:
            self.ablage.loesche_teil(self.wurzel / "state" / "teile" / f"{e}.teil")

    def _erfolg(self, k: str, auftrag: dict) -> None:
        with self.stand as d:
            d["versuch"] = None
            d["fehlschlaege"].pop(k, None)
            d["wiederholungen"].pop(k, None)
        self.stand.speichere()
        self._nicht_vor.pop(k, None)
        self.log.ereignis(schritt="auftrag_uebernommen", ids=_ids(auftrag))

    def _fehlschlag(self, k: str, auftrag: dict, f: _Fehlschlag) -> None:
        """Zählt aufeinanderfolgende Fehlschläge desselben Auftrags mit demselben Quellinhalt und `seit`."""
        with self.stand as d:
            alt = d["fehlschlaege"].get(k)
            gleich = (alt is not None and alt["quellinhalt_sha256"] == auftrag["quellinhalt_sha256"]
                      and alt["seit"] == auftrag["seit"])
            anzahl = alt["anzahl"] + 1 if gleich else 1
        if anzahl >= MAX_FEHLSCHLAEGE:
            self._verwerfe(k, auftrag, f.fehler)
            return
        jetzt = self.uhr()
        with self.stand as d:
            d["fehlschlaege"][k] = {"quellinhalt_sha256": auftrag["quellinhalt_sha256"], "seit": auftrag["seit"],
                                    "anzahl": anzahl}
            vorher = d["wiederholungen"].get(k)
            nr = d["naechste_nr"]
            d["naechste_nr"] = nr + 1
            d["wiederholungen"][k] = {"nr": nr, "kurs": auftrag["kurs"], "cmid": auftrag["cmid"],
                                      "fehler": Fehler(f.fehler).value,
                                      "anzahl": vorher["anzahl"] + 1 if vorher else 1, "zuletzt": zeitstempel(jetzt)}
            d["versuch"] = None
        self.stand.speichere()
        if f.art == "io":
            self._nicht_vor[k] = (auftrag["seit"], jetzt + timedelta(seconds=abstand(anzahl)))
        self.log.ereignis(stufe="warnung", schritt="auftrag_wiederholung", fehler=f.fehler, vergleich=f.vergleich,
                          anzahl=anzahl, ids=_ids(auftrag))

    def _verwerfe(self, k: str, auftrag: dict, fehler: Fehler) -> None:
        """D63 unter der Ablagesperre: State-Commit, danach Meldung, danach Rohdateien löschen (N-7)."""
        with self._ablagesperre():
            aktuell = zustand.lade(self.ablage)
            a = aktuell.kodierung.get(k)
            if (a is None or a["quellinhalt_sha256"] != auftrag["quellinhalt_sha256"]
                    or a["seit"] != auftrag["seit"]):
                with self.stand as d:
                    d["versuch"] = None
                    d["fehlschlaege"].pop(k, None)
                self.stand.speichere()
                self.log.ereignis(schritt="auftrag_verworfen", vergleich="auftrag_geaendert", ids=_ids(auftrag))
                return
            del aktuell.kodierung[k]
            for e in a["eingaben"]:
                aktuell.teile.pop(e, None)
            zustand.speichere(self.ablage, aktuell)
            with self.stand as d:
                nr = d["naechste_nr"]
                d["naechste_nr"] = nr + 1
                d["verworfen"].append({"nr": nr, "auftrag": k, "kurs": auftrag["kurs"], "cmid": auftrag["cmid"],
                                       "fehler": Fehler(fehler).value, "zeit": zeitstempel(self.uhr())})
                d["wiederholungen"].pop(k, None)
                d["fehlschlaege"].pop(k, None)
                d["versuch"] = None
            self.stand.speichere()
            self._loesche_rohdateien(a)
        self._nicht_vor.pop(k, None)
        self.log.ereignis(stufe="fehler", schritt="auftrag_verworfen", fehler=fehler, vergleich="neu_laden",
                          ids=_ids(auftrag))


def _verzeichnisse_bereit(wurzel: Path, meldung: Log) -> bool:
    bereit = True
    for name in VERZEICHNISSE:
        pfad = wurzel / name
        if pfad.is_symlink() or not pfad.is_dir():
            fehler = Fehler.VERZEICHNIS_FEHLT
        elif not os.access(pfad, os.W_OK | os.X_OK):
            fehler = Fehler.VERZEICHNIS_NICHT_BESCHREIBBAR
        else:
            continue
        meldung.ereignis(stufe="fehler", schritt=f"pruefe_{name}", fehler=fehler)
        bereit = False
    return bereit


def _state_bereit(wurzel: Path, meldung: Log) -> bool:
    """Dienstsperre und Dienststand vor dem Log prüfen; sonst legte jeder Neustart eine Logdatei an (MZ-R6)."""
    stand = wurzel / "state" / zustand.DIENST_DATEI
    try:
        sperre.pruefe(wurzel, sperre.DIENST)
        if stand.is_symlink() or (stand.exists() and not stand.is_file()):
            raise OSError
    except OSError:
        meldung.ereignis(stufe="fehler", schritt="pruefe_state", fehler=Fehler.PFAD_UNGUELTIG)
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    """`encode-videos` ohne Argumente; Startfehler enden mit 4 vor dem Öffnen des Logs, nur auf stderr."""
    argv = sys.argv[1:] if argv is None else list(argv)
    register = SecretRegister()
    meldung = Log.nur_stderr(register, streng=False)
    if argv or re.fullmatch(r"[1-9][0-9]*", os.environ.get("PANDA_VIDEO_MAX_MIB", "2048")) is None:
        meldung.ereignis(stufe="fehler", fehler=Fehler.UNGUELTIGER_AUFRUF)
        return EXIT_AUFRUF
    wurzel = Path(os.environ.get("PANDA_ROOT", ".")).absolute()
    if not _verzeichnisse_bereit(wurzel, meldung) or not _state_bereit(wurzel, meldung):
        return EXIT_AUFRUF
    try:
        log = Log.oeffne(wurzel / "logs", register, streng=False, praefix="kodierung-")
    except OSError:
        meldung.ereignis(stufe="fehler", fehler=Fehler.INTERNER_FEHLER, ort="panda_sync.medien.kodierdienst:main")
        return EXIT_FEHLER
    dienst = Dienst(wurzel, log)
    alte_kanaele = (sys.excepthook, threading.excepthook, warnings.showwarning)
    alte_signale = {s: signal.signal(s, lambda nummer, rahmen: dienst.stop.set())
                    for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        installiere_fehlerkanaele(log)
        zaehme_bibliotheken(log)
        try:
            dienst.starte()
            return dienst.laufe()
        except Beendet:
            return EXIT_OK
        finally:
            dienst.beende()
    except BaseException as ausnahme:
        log.ereignis(stufe="fehler", fehler=Fehler.INTERNER_FEHLER, ort=ort_von(ausnahme))
        return EXIT_FEHLER
    finally:
        entzaehme_bibliotheken()
        sys.excepthook, threading.excepthook, warnings.showwarning = alte_kanaele
        for s, handler in alte_signale.items():
            signal.signal(s, handler)
        log.schliessen()
