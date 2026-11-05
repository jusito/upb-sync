"""The only write path for data/, submissions/ and state/ (plan §2.3, §2.4).

Checked before the first byte: every path component (also temp names),
text and JSON content, for streams every piece with overlap. A match
in the SecretRegister aborts, deletes the temp file, writes nothing to the
target and reports `error=secret_in_output`.

- `data/`: write atomically (temp file in the target folder, fsync, os.replace),
  find folders by their ID suffix and move them, delete.
- `state/`: write atomically only.
- `submissions/`: only `submission_dir` creates empty folders; everything else raises
  `SubmissionsProtected` (D13, D33).
- Symlinks in roots and paths are rejected. `--dry-run` collects the
  planned operations instead of executing them.
"""

import json
import os
import secrets
import shutil
from collections.abc import Iterable
from pathlib import Path

from upb_sync_core.storage import paths
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import STREAM_REASONS, SecretInStream, SecretRegister

DATA, SUBMISSIONS, STATE = "data", "submissions", "state"


class SubmissionsProtected(Exception):
    """Writing, deleting or renaming below submissions/."""


class PathInvalid(Exception):
    """Path outside the allowed root, with `..` or through a symlink."""


class SecretInOutput(Exception):
    """A secret would end up in the path or in the content. Carries no text."""

    def __init__(self, step: str = "secret_structure", *, comparison: str | None = None):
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

    # Checks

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
            self._secret_found("secret_path")

    def _secret_found(self, step="secret_structure", *, comparison=None):
        error = SecretInOutput(step, comparison=comparison)
        self._log.event(level="error", error=ErrorCode.SECRET_IN_OUTPUT, step=step,
                           location="upb_sync_core.storage.storage:write", comparison=error.comparison)
        raise error

    def _create_dir(self, dir: Path) -> None:
        missing = []
        while not dir.exists():
            missing.append(dir)
            dir = dir.parent
        for o in reversed(missing):
            os.mkdir(o)

    # Writing

    def write_json(self, path: Path, payload) -> None:
        """Checks every key and value before serialization, then like `write`."""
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
                        free = checker.release(chunk)  # only checked bytes; open encodings stay withheld
                    except SecretInStream as exc:
                        self._secret_found("secret_stream", comparison=exc.comparison)
                    file.write(free)
                    file.flush()  # the temp file contains exactly the released bytes
                try:
                    free = checker.finalize()
                except SecretInStream as exc:
                    self._secret_found("secret_stream_completion", comparison=exc.comparison)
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
        """Persist only released bytes; on resume rebuild the whole checker state."""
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
        step = "secret_part_resume"
        try:
            if append and path.exists():
                with open(path, "rb") as quelle:
                    while chunk := quelle.read(65536):
                        pending += len(chunk) - len(checker.release(chunk))
            with open(path, "ab" if append else "wb") as file:
                step = "secret_part_stream"
                for chunk in chunks:
                    free = checker.release(chunk)
                    skip = min(pending, len(free))
                    pending -= skip
                    file.write(free[skip:])
                    file.flush()
                step = "secret_part_completion"
                free = checker.finalize()
                file.write(free[pending:])
                file.flush()
                os.fsync(file.fileno())
        except SecretInStream as exc:
            path.unlink(missing_ok=True)
            self._secret_found(step, comparison=exc.comparison)
        return path.stat().st_size

    def check_part(self, path: Path) -> None:
        """Repeat the secret check of a complete part, read-only; a match deletes nothing.

        Plan Medien-zweistufig §4.4: raw files of open encoding jobs are never opened for writing;
        the caller decides about the job and deletion.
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
            self._secret_found("secret_part_resume", comparison=exc.comparison)

    def delete_part(self, path: Path) -> None:
        teile = self._parts(path, (STATE,))
        if len(teile) != 3 or teile[1] != "teile" or not teile[2].endswith(".teil"):
            raise PathInvalid
        if not self.dry_run:
            path.unlink(missing_ok=True)

    # Folders in data/ via the source ID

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
            os.rename(present, destination)  # same file system: data/
        else:
            os.mkdir(destination)
        return destination

    def delete(self, path: Path) -> None:
        """Only below data/, follows no symlinks. AP G makes the decision."""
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

    # submissions/ (D13, D33)

    def submission_dir(self, semester: str, course_short: str, course_id: int, aktivitaet: str, cmid: int) -> Path:
        """Creates `submissions/<sem>/<kurz>__<kurs>/<akt>__m<cmid>/`, only if none exists yet."""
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
