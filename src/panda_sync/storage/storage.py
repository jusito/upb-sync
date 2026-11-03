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

from panda_sync.storage import paths
from panda_sync.output.errors import ErrorCode
from panda_sync.output.log import Log
from panda_sync.secret.register import STREAM_REASONS, SecretInStream, SecretRegister

DATA, SUBMISSIONS, STATE = "data", "abgaben", "state"


class SubmissionsProtected(Exception):
    """Schreiben, Löschen oder Umbenennen unter abgaben/."""


class PathInvalid(Exception):
    """Pfad außerhalb der erlaubten Wurzel, mit `..` oder über einen Symlink."""


class SecretInOutput(Exception):
    """Ein Secret stünde im Pfad oder im Inhalt. Trägt keinen Text."""

    def __init__(self, step: str = "secret_struktur", *, comparison: str | None = None):
        self.step = step
        self.comparison = comparison if comparison in STREAM_REASONS else None
        super().__init__()


class Storage:
    def __init__(self, root: Path, register: SecretRegister, log: Log, *, dry_run: bool = False) -> None:
        self.root = Path(root).absolute()
        self._register = register
        self._log = log
        self.dry_run = dry_run
        self.planned: list[tuple[str, Path]] = []

    # Prüfungen

    def _parts(self, path: Path, allowed: tuple[str, ...]) -> tuple[str, ...]:
        path = Path(path)
        if not path.is_absolute():
            raise PathInvalid
        try:
            teile = path.relative_to(self.root).parts
        except ValueError:
            raise PathInvalid from None
        if len(teile) < 2 or any(t in ("", ".", "..") for t in teile):
            raise PathInvalid
        if teile[0] == SUBMISSIONS and SUBMISSIONS not in allowed:
            raise SubmissionsProtected
        if teile[0] not in allowed:
            raise PathInvalid
        current = self.root
        for part in teile:
            current = current / part
            if current.is_symlink():
                raise PathInvalid
            if not current.exists():
                break
        return teile

    def _check_names(self, *names: str) -> None:
        if any(self._register.contains(n) for n in names):
            self._secret_found("secret_pfad")

    def _secret_found(self, step="secret_struktur", *, comparison=None):
        error = SecretInOutput(step, comparison=comparison)
        self._log.event(stufe="fehler", fehler=ErrorCode.SECRET_IN_OUTPUT, schritt=step,
                           ort="panda_sync.storage.storage:write", vergleich=error.comparison)
        raise error

    def _create_dir(self, dir: Path) -> None:
        missing = []
        while not dir.exists():
            missing.append(dir)
            dir = dir.parent
        for o in reversed(missing):
            os.mkdir(o)

    # Schreiben

    def write_json(self, path: Path, payload) -> None:
        """Prüft jeden Schlüssel und Wert vor der Serialisierung, dann wie `schreibe`."""
        if self._register.contains_structure(payload):
            self._secret_found("secret_json")
        self.write(path, json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True))

    def write(self, path: Path, payload: bytes | str) -> None:
        unparsed = payload.encode("utf-8") if isinstance(payload, str) else bytes(payload)
        self.write_stream(path, [unparsed])

    def write_stream(self, path: Path, chunks: Iterable[bytes], *, before_replace=None) -> None:
        teile = self._parts(path, (DATA, STATE))
        temp_name = f".tmp-{secrets.token_hex(4)}"
        self._check_names(*teile, temp_name)
        if self.dry_run:
            self.planned.append(("schreibe", Path(path)))
            return
        destination = Path(path)
        self._create_dir(destination.parent)
        temp = destination.parent / temp_name
        checker = self._register.stream_checker()
        try:
            with open(temp, "xb") as file:
                for chunk in chunks:
                    try:
                        free = checker.release(chunk)  # nur Geprüftes; offene Kodierungen bleiben zurück
                    except SecretInStream as exc:
                        self._secret_found("secret_strom", comparison=exc.comparison)
                    file.write(free)
                    file.flush()  # die Temp-Datei enthält genau das Freigegebene
                try:
                    free = checker.finalize()
                except SecretInStream as exc:
                    self._secret_found("secret_strom_abschluss", comparison=exc.comparison)
                file.write(free)
                file.flush()
                os.fsync(file.fileno())
            if before_replace is not None:
                before_replace(temp)
            os.replace(temp, destination)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        directory = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def write_part(self, path: Path, chunks: Iterable[bytes], *, append: bool = False) -> int:
        """Nur freigegebene Bytes persistieren; beim Resume den ganzen Prüferzustand aufbauen."""
        teile = self._parts(path, (STATE,))
        if len(teile) != 3 or teile[1] != "teile" or not teile[2].endswith(".teil"):
            raise PathInvalid
        self._check_names(*teile)
        if self.dry_run:
            self.planned.append(("teil", Path(path)))
            return 0
        self._create_dir(path.parent)
        checker = self._register.stream_checker()
        pending = 0
        step = "secret_teil_resume"
        try:
            if append and path.exists():
                with open(path, "rb") as quelle:
                    while chunk := quelle.read(65536):
                        pending += len(chunk) - len(checker.release(chunk))
            with open(path, "ab" if append else "wb") as file:
                step = "secret_teil_strom"
                for chunk in chunks:
                    free = checker.release(chunk)
                    skip = min(pending, len(free))
                    pending -= skip
                    file.write(free[skip:])
                    file.flush()
                step = "secret_teil_abschluss"
                free = checker.finalize()
                file.write(free[pending:])
                file.flush()
                os.fsync(file.fileno())
        except SecretInStream as exc:
            path.unlink(missing_ok=True)
            self._secret_found(step, comparison=exc.comparison)
        return path.stat().st_size

    def check_part(self, path: Path) -> None:
        """Erneute Secretprüfung eines vollständigen Teils, nur lesend; ein Treffer löscht nichts.

        Plan Medien-zweistufig §4.4: Rohdateien offener Kodieraufträge werden nie zum Schreiben geöffnet;
        über Auftrag und Löschen entscheidet der Aufrufer.
        """
        teile = self._parts(path, (STATE,))
        if len(teile) != 3 or teile[1] != "teile" or not teile[2].endswith(".teil"):
            raise PathInvalid
        self._check_names(*teile)
        checker = self._register.stream_checker()
        try:
            with open(path, "rb") as quelle:
                while chunk := quelle.read(65536):
                    checker.release(chunk)
            checker.finalize()
        except SecretInStream as exc:
            self._secret_found("secret_teil_resume", comparison=exc.comparison)

    def delete_part(self, path: Path) -> None:
        teile = self._parts(path, (STATE,))
        if len(teile) != 3 or teile[1] != "teile" or not teile[2].endswith(".teil"):
            raise PathInvalid
        if not self.dry_run:
            path.unlink(missing_ok=True)

    # Ordner in data/ über die Quell-ID

    def find(self, id_suffix: str, under: Path) -> Path | None:
        match = [
            Path(base) / name
            for base, dir, _ in os.walk(under)
            for name in dir
            if name.endswith(id_suffix) and not (Path(base) / name).is_symlink()
        ]
        if len(match) > 1:
            raise PathInvalid
        return match[0] if match else None

    def place(self, destination: Path, id_suffix: str) -> Path:
        teile = self._parts(destination, (DATA,))
        if not teile[-1].endswith(id_suffix):
            raise PathInvalid
        self._check_names(*teile)
        destination = Path(destination)
        present = self.find(id_suffix, self.root / DATA)
        if present == destination:
            return destination
        if self.dry_run:
            self.planned.append(("platziere", destination))
            return destination
        if destination.exists():
            raise PathInvalid
        self._create_dir(destination.parent)
        if present is not None:
            os.rename(present, destination)  # gleiches Dateisystem: data/
        else:
            os.mkdir(destination)
        return destination

    def delete(self, path: Path) -> None:
        """Nur unter data/, folgt keinen Symlinks. Die Entscheidung trifft AP G."""
        self._parts(path, (DATA,))
        path = Path(path)
        if not path.exists():
            return
        if self.dry_run:
            self.planned.append(("loesche", path))
            return
        if path.is_dir():
            shutil.rmtree(path)
        else:
            os.unlink(path)

    # abgaben/ (D13, D33)

    def submission_dir(self, semester: str, course_short: str, course_id: int, aktivitaet: str, cmid: int) -> Path:
        """Legt `abgaben/<sem>/<kurz>__<kurs>/<akt>__m<cmid>/` an, nur wenn es noch keinen gibt."""
        submissions = self.root / SUBMISSIONS
        if submissions.is_symlink() or not submissions.is_dir():
            raise PathInvalid
        course_suffix, act_suffix = paths.id_suffix("", course_id), paths.id_suffix("m", cmid)
        for sem in sorted(submissions.iterdir()):
            if sem.is_symlink() or not sem.is_dir():
                continue
            for kurs in sorted(sem.iterdir()):
                if kurs.is_symlink() or not kurs.is_dir() or not kurs.name.endswith(course_suffix):
                    continue
                for act in sorted(kurs.iterdir()):
                    if not act.is_symlink() and act.is_dir() and act.name.endswith(act_suffix):
                        return act
        sem_dir = submissions / paths.clean(semester)
        if sem_dir.is_symlink():
            raise PathInvalid
        course_dir = next(
            (k for k in sorted(sem_dir.iterdir()) if k.is_dir() and not k.is_symlink() and k.name.endswith(course_suffix)),
            None,
        ) if sem_dir.is_dir() else None
        course_dir = course_dir or sem_dir / paths.segment(course_short, "", course_id)
        act_dir = course_dir / paths.segment(aktivitaet, "m", cmid)
        self._check_names(sem_dir.name, course_dir.name, act_dir.name)
        if self.dry_run:
            self.planned.append(("abgabeordner", act_dir))
            return act_dir
        self._create_dir(act_dir)
        return act_dir
