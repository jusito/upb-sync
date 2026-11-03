"""Einziger Schreibweg für data/, abgaben/ und state/ (Plan §2.3, §2.4).

Vor dem ersten Byte wird geprüft: jeder Pfadbestandteil (auch Temp-Namen),
Text- und JSON-Inhalt, bei Strömen jedes Stück mit Überlappung. Ein Treffer
im SecretRegister bricht ab, löscht die Temp-Datei, schreibt nichts an den
Zielort und meldet `fehler=secret_in_ausgabe`.

- `data/`: atomar schreiben (Temp-Datei im Zielordner, fsync, os.replace),
  Ordner über ihr ID-Suffix finden und verschieben, löschen.
- `state/`: nur atomar schreiben.
- `abgaben/`: nur `abgabeordner` legt leere Ordner an; alles andere wirft
  `AbgabenGeschuetzt` (D13, D33).
- Symlinks in Wurzeln und Pfaden werden abgelehnt. `--dry-run` sammelt die
  geplanten Operationen, statt sie auszuführen.
"""

import json
import os
import secrets
import shutil
from collections.abc import Iterable
from pathlib import Path

from panda_sync.ablage import pfade
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import STROM_GRUENDE, SecretImStrom, SecretRegister

DATA, ABGABEN, STATE = "data", "abgaben", "state"


class AbgabenGeschuetzt(Exception):
    """Schreiben, Löschen oder Umbenennen unter abgaben/."""


class PfadUngueltig(Exception):
    """Pfad außerhalb der erlaubten Wurzel, mit `..` oder über einen Symlink."""


class SecretInAusgabe(Exception):
    """Ein Secret stünde im Pfad oder im Inhalt. Trägt keinen Text."""

    def __init__(self, schritt: str = "secret_struktur", *, vergleich: str | None = None):
        self.schritt = schritt
        self.vergleich = vergleich if vergleich in STROM_GRUENDE else None
        super().__init__()


class Ablage:
    def __init__(self, wurzel: Path, register: SecretRegister, log: Log, *, dry_run: bool = False) -> None:
        self.wurzel = Path(wurzel).absolute()
        self._register = register
        self._log = log
        self.dry_run = dry_run
        self.geplant: list[tuple[str, Path]] = []

    # Prüfungen

    def _teile(self, pfad: Path, erlaubt: tuple[str, ...]) -> tuple[str, ...]:
        pfad = Path(pfad)
        if not pfad.is_absolute():
            raise PfadUngueltig
        try:
            teile = pfad.relative_to(self.wurzel).parts
        except ValueError:
            raise PfadUngueltig from None
        if len(teile) < 2 or any(t in ("", ".", "..") for t in teile):
            raise PfadUngueltig
        if teile[0] == ABGABEN and ABGABEN not in erlaubt:
            raise AbgabenGeschuetzt
        if teile[0] not in erlaubt:
            raise PfadUngueltig
        aktuell = self.wurzel
        for teil in teile:
            aktuell = aktuell / teil
            if aktuell.is_symlink():
                raise PfadUngueltig
            if not aktuell.exists():
                break
        return teile

    def _pruefe_namen(self, *namen: str) -> None:
        if any(self._register.enthaelt(n) for n in namen):
            self._secret_gefunden("secret_pfad")

    def _secret_gefunden(self, schritt="secret_struktur", *, vergleich=None):
        fehler = SecretInAusgabe(schritt, vergleich=vergleich)
        self._log.ereignis(stufe="fehler", fehler=Fehler.SECRET_IN_AUSGABE, schritt=schritt,
                           ort="panda_sync.ablage.ablage:schreibe", vergleich=fehler.vergleich)
        raise fehler

    def _lege_ordner_an(self, ordner: Path) -> None:
        fehlend = []
        while not ordner.exists():
            fehlend.append(ordner)
            ordner = ordner.parent
        for o in reversed(fehlend):
            os.mkdir(o)

    # Schreiben

    def schreibe_json(self, pfad: Path, daten) -> None:
        """Prüft jeden Schlüssel und Wert vor der Serialisierung, dann wie `schreibe`."""
        if self._register.enthaelt_struktur(daten):
            self._secret_gefunden("secret_json")
        self.schreibe(pfad, json.dumps(daten, ensure_ascii=False, indent=1, sort_keys=True))

    def schreibe(self, pfad: Path, daten: bytes | str) -> None:
        roh = daten.encode("utf-8") if isinstance(daten, str) else bytes(daten)
        self.schreibe_strom(pfad, [roh])

    def schreibe_strom(self, pfad: Path, chunks: Iterable[bytes], *, vor_ersetzen=None) -> None:
        teile = self._teile(pfad, (DATA, STATE))
        temp_name = f".tmp-{secrets.token_hex(4)}"
        self._pruefe_namen(*teile, temp_name)
        if self.dry_run:
            self.geplant.append(("schreibe", Path(pfad)))
            return
        ziel = Path(pfad)
        self._lege_ordner_an(ziel.parent)
        temp = ziel.parent / temp_name
        pruefer = self._register.strompruefer()
        try:
            with open(temp, "xb") as datei:
                for chunk in chunks:
                    try:
                        frei = pruefer.freigeben(chunk)  # nur Geprüftes; offene Kodierungen bleiben zurück
                    except SecretImStrom as exc:
                        self._secret_gefunden("secret_strom", vergleich=exc.vergleich)
                    datei.write(frei)
                    datei.flush()  # die Temp-Datei enthält genau das Freigegebene
                try:
                    frei = pruefer.abschliessen()
                except SecretImStrom as exc:
                    self._secret_gefunden("secret_strom_abschluss", vergleich=exc.vergleich)
                datei.write(frei)
                datei.flush()
                os.fsync(datei.fileno())
            if vor_ersetzen is not None:
                vor_ersetzen(temp)
            os.replace(temp, ziel)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        verzeichnis = os.open(ziel.parent, os.O_RDONLY)
        try:
            os.fsync(verzeichnis)
        finally:
            os.close(verzeichnis)

    def schreibe_teil(self, pfad: Path, chunks: Iterable[bytes], *, anhaengen: bool = False) -> int:
        """Nur freigegebene Bytes persistieren; beim Resume den ganzen Prüferzustand aufbauen."""
        teile = self._teile(pfad, (STATE,))
        if len(teile) != 3 or teile[1] != "teile" or not teile[2].endswith(".teil"):
            raise PfadUngueltig
        self._pruefe_namen(*teile)
        if self.dry_run:
            self.geplant.append(("teil", Path(pfad)))
            return 0
        self._lege_ordner_an(pfad.parent)
        pruefer = self._register.strompruefer()
        ausstehend = 0
        schritt = "secret_teil_resume"
        try:
            if anhaengen and pfad.exists():
                with open(pfad, "rb") as quelle:
                    while chunk := quelle.read(65536):
                        ausstehend += len(chunk) - len(pruefer.freigeben(chunk))
            with open(pfad, "ab" if anhaengen else "wb") as datei:
                schritt = "secret_teil_strom"
                for chunk in chunks:
                    frei = pruefer.freigeben(chunk)
                    ueberspringen = min(ausstehend, len(frei))
                    ausstehend -= ueberspringen
                    datei.write(frei[ueberspringen:])
                    datei.flush()
                schritt = "secret_teil_abschluss"
                frei = pruefer.abschliessen()
                datei.write(frei[ausstehend:])
                datei.flush()
                os.fsync(datei.fileno())
        except SecretImStrom as exc:
            pfad.unlink(missing_ok=True)
            self._secret_gefunden(schritt, vergleich=exc.vergleich)
        return pfad.stat().st_size

    def pruefe_teil(self, pfad: Path) -> None:
        """Erneute Secretprüfung eines vollständigen Teils, nur lesend; ein Treffer löscht nichts.

        Plan Medien-zweistufig §4.4: Rohdateien offener Kodieraufträge werden nie zum Schreiben geöffnet;
        über Auftrag und Löschen entscheidet der Aufrufer.
        """
        teile = self._teile(pfad, (STATE,))
        if len(teile) != 3 or teile[1] != "teile" or not teile[2].endswith(".teil"):
            raise PfadUngueltig
        self._pruefe_namen(*teile)
        pruefer = self._register.strompruefer()
        try:
            with open(pfad, "rb") as quelle:
                while chunk := quelle.read(65536):
                    pruefer.freigeben(chunk)
            pruefer.abschliessen()
        except SecretImStrom as exc:
            self._secret_gefunden("secret_teil_resume", vergleich=exc.vergleich)

    def loesche_teil(self, pfad: Path) -> None:
        teile = self._teile(pfad, (STATE,))
        if len(teile) != 3 or teile[1] != "teile" or not teile[2].endswith(".teil"):
            raise PfadUngueltig
        if not self.dry_run:
            pfad.unlink(missing_ok=True)

    # Ordner in data/ über die Quell-ID

    def finde(self, id_suffix: str, unter: Path) -> Path | None:
        treffer = [
            Path(basis) / name
            for basis, ordner, _ in os.walk(unter)
            for name in ordner
            if name.endswith(id_suffix) and not (Path(basis) / name).is_symlink()
        ]
        if len(treffer) > 1:
            raise PfadUngueltig
        return treffer[0] if treffer else None

    def platziere(self, ziel: Path, id_suffix: str) -> Path:
        teile = self._teile(ziel, (DATA,))
        if not teile[-1].endswith(id_suffix):
            raise PfadUngueltig
        self._pruefe_namen(*teile)
        ziel = Path(ziel)
        vorhanden = self.finde(id_suffix, self.wurzel / DATA)
        if vorhanden == ziel:
            return ziel
        if self.dry_run:
            self.geplant.append(("platziere", ziel))
            return ziel
        if ziel.exists():
            raise PfadUngueltig
        self._lege_ordner_an(ziel.parent)
        if vorhanden is not None:
            os.rename(vorhanden, ziel)  # gleiches Dateisystem: data/
        else:
            os.mkdir(ziel)
        return ziel

    def loesche(self, pfad: Path) -> None:
        """Nur unter data/, folgt keinen Symlinks. Die Entscheidung trifft AP G."""
        self._teile(pfad, (DATA,))
        pfad = Path(pfad)
        if not pfad.exists():
            return
        if self.dry_run:
            self.geplant.append(("loesche", pfad))
            return
        if pfad.is_dir():
            shutil.rmtree(pfad)
        else:
            os.unlink(pfad)

    # abgaben/ (D13, D33)

    def abgabeordner(self, semester: str, kurs_kurz: str, kurs_id: int, aktivitaet: str, cmid: int) -> Path:
        """Legt `abgaben/<sem>/<kurz>__<kurs>/<akt>__m<cmid>/` an, nur wenn es noch keinen gibt."""
        abgaben = self.wurzel / ABGABEN
        if abgaben.is_symlink() or not abgaben.is_dir():
            raise PfadUngueltig
        kurs_suffix, akt_suffix = pfade.id_suffix("", kurs_id), pfade.id_suffix("m", cmid)
        for sem in sorted(abgaben.iterdir()):
            if sem.is_symlink() or not sem.is_dir():
                continue
            for kurs in sorted(sem.iterdir()):
                if kurs.is_symlink() or not kurs.is_dir() or not kurs.name.endswith(kurs_suffix):
                    continue
                for akt in sorted(kurs.iterdir()):
                    if not akt.is_symlink() and akt.is_dir() and akt.name.endswith(akt_suffix):
                        return akt
        sem_ordner = abgaben / pfade.bereinige(semester)
        if sem_ordner.is_symlink():
            raise PfadUngueltig
        kurs_ordner = next(
            (k for k in sorted(sem_ordner.iterdir()) if k.is_dir() and not k.is_symlink() and k.name.endswith(kurs_suffix)),
            None,
        ) if sem_ordner.is_dir() else None
        kurs_ordner = kurs_ordner or sem_ordner / pfade.segment(kurs_kurz, "", kurs_id)
        akt_ordner = kurs_ordner / pfade.segment(aktivitaet, "m", cmid)
        self._pruefe_namen(sem_ordner.name, kurs_ordner.name, akt_ordner.name)
        if self.dry_run:
            self.geplant.append(("abgabeordner", akt_ordner))
            return akt_ordner
        self._lege_ordner_an(akt_ordner)
        return akt_ordner
