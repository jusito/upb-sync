"""The only write path for data/, submissions/ and state/ (plan §2.3, §2.4).

Checked before the first byte: every path component (also temp names),
text and JSON content, for streams every piece with overlap. A match
in the SecretRegister aborts, deletes the temp file, writes nothing to the
target and reports `error=secret_in_output`.

- `data/`: write atomically (temp file in the target folder, fsync, os.replace),
  create folders, rename without replacing (RENAME_NOREPLACE), delete.
- `state/`: write atomically only.
- `submissions/`: only `submission_dir` creates folders, `add_submission_copy` adds new files without ever
  replacing one and `remove_copy_leftovers` removes its own interrupted temp files; everything else raises
  `SubmissionsProtected` (D13, D33, D145).
- Symlinks in roots and paths are rejected. `--dry-run` collects the
  planned operations instead of executing them.
"""

import ctypes
import errno
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
from collections.abc import Iterable
from pathlib import Path

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import STREAM_REASONS, SecretInStream, SecretRegister
from upb_sync_core.storage import paths

DATA, SUBMISSIONS, STATE = "data", "submissions", "state"
COPY_PREFIX = ".tmp-copy-"
_COPY_LEFTOVER = re.compile(r"\.tmp-copy-[0-9a-f]{16}")  # exactly the temp names add_submission_copy creates
_COPY_CHUNK = 1 << 20
_MAX_COPY_CANDIDATES = 1000


class SubmissionsProtected(Exception):
    """Writing, deleting or renaming below submissions/."""


class SourceChanged(Exception):
    """The source of a submission copy no longer has its confirmed SHA-256; nothing was added."""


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
            parts = path.relative_to(self.root).parts
        except ValueError:
            raise PathInvalid from None
        if len(parts) < 2 or any(t in ("", ".", "..") for t in parts):
            raise PathInvalid
        if parts[0] == SUBMISSIONS and SUBMISSIONS not in allowed:
            raise SubmissionsProtected
        if parts[0] not in allowed:
            raise PathInvalid
        current = self.root
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise PathInvalid
            if not current.exists():
                break
        return parts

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
        parts = self._parts(path, (DATA, STATE))
        temp_name = f".tmp-{secrets.token_hex(4)}"
        self._check_names(*parts, temp_name)
        if self.dry_run:
            self.planned.append(("write", Path(path)))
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
        parts = self._parts(path, (STATE,))
        if len(parts) != 3 or parts[1] != "parts" or not parts[2].endswith(".part"):
            raise PathInvalid
        self._check_names(*parts)
        if self.dry_run:
            self.planned.append(("part", Path(path)))
            return 0
        self._create_dir(path.parent)
        checker = self._register.stream_checker()
        pending = 0
        step = "secret_part_resume"
        try:
            if append and path.exists():
                with open(path, "rb") as source:
                    while chunk := source.read(65536):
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
        parts = self._parts(path, (STATE,))
        if len(parts) != 3 or parts[1] != "parts" or not parts[2].endswith(".part"):
            raise PathInvalid
        self._check_names(*parts)
        checker = self._register.stream_checker()
        try:
            with open(path, "rb") as source:
                while chunk := source.read(65536):
                    checker.release(chunk)
            checker.finalize()
        except SecretInStream as exc:
            self._secret_found("secret_part_resume", comparison=exc.comparison)

    def delete_part(self, path: Path) -> None:
        parts = self._parts(path, (STATE,))
        if len(parts) != 3 or parts[1] != "parts" or not parts[2].endswith(".part"):
            raise PathInvalid
        if not self.dry_run:
            path.unlink(missing_ok=True)

    # Folders in data/ (plan readability §5.4)

    def create_folder(self, path: Path) -> Path:
        """Create a folder and its missing parents below data/."""
        segments = self._parts(path, (DATA,))
        self._check_names(*segments)
        if self.dry_run:
            self.planned.append(("mkdir", Path(path)))
            return Path(path)
        self._create_dir(Path(path))
        return Path(path)

    def move(self, source: Path, destination: Path) -> None:
        """Rename within data/ or state/ without ever replacing an existing path (§8.3, RENAME_NOREPLACE).

        Missing parents of the destination are created. An occupied destination raises PathInvalid.
        """
        self._parts(source, (DATA, STATE))
        segments = self._parts(destination, (DATA, STATE))
        if Path(source).is_symlink():
            raise PathInvalid
        self._check_names(*segments)
        if self.dry_run:
            self.planned.append(("rename", Path(destination)))
            return
        self._create_dir(Path(destination).parent)
        rename_noreplace(Path(source), Path(destination))

    def put(self, path: Path, payload: bytes | None) -> None:
        """Generated file below data/: write only when the bytes differ; None removes an existing file
        (plan readability §6.1)."""
        self._parts(path, (DATA,))
        path = Path(path)
        if payload is None:
            if path.is_file() or path.is_symlink():
                self.delete(path)
            return
        if not path.exists() or path.read_bytes() != payload:
            self.write(path, payload)

    def delete(self, path: Path) -> None:
        """Only below data/, follows no symlinks. AP G makes the decision."""
        self._parts(path, (DATA,))
        path = Path(path)
        if not path.exists():
            return
        if self.dry_run:
            self.planned.append(("delete", path))
            return
        if path.is_dir():
            shutil.rmtree(path)
        else:
            os.unlink(path)

    def delete_file(self, path: Path) -> bool:
        """Only a regular file below data/ (plan user-decisions §5.3, F7): a folder, a symlink or anything else stays
        and the result is False; a missing path is True. Never `rmtree`, never through a symlink."""
        self._parts(path, (DATA,))
        try:
            mode = os.lstat(path).st_mode
        except FileNotFoundError:
            return True
        if not stat.S_ISREG(mode):
            return False
        if self.dry_run:
            self.planned.append(("delete", Path(path)))
            return True
        os.unlink(path)
        return True

    def remove_empty_folder(self, path: Path) -> bool:
        """`rmdir` of a folder below data/ only when it is empty and no symlink; True when it is gone."""
        self._parts(path, (DATA,))
        path = Path(path)
        if path.is_symlink() or not path.is_dir():
            return not os.path.lexists(path)
        if self.dry_run:
            return False
        try:
            os.rmdir(path)
        except OSError as exc:
            if exc.errno in (errno.ENOTEMPTY, errno.EEXIST):
                return False
            raise
        return True

    def delete_state(self, path: Path) -> None:
        """A file or an empty folder below state/ (migration and service state, plan readability §8)."""
        self._parts(path, (STATE,))
        path = Path(path)
        if self.dry_run:
            self.planned.append(("delete", path))
            return
        if path.is_dir() and not path.is_symlink():
            os.rmdir(path)
        elif os.path.lexists(path):
            os.unlink(path)

    # submissions/ (D13, D33)

    def submission_dir(self, path: Path) -> Path:
        """The only operation below submissions/: create a folder and its missing parents (plan readability §7)."""
        submissions = self.root / SUBMISSIONS
        segments = self._parts(path, (SUBMISSIONS,))
        if submissions.is_symlink() or not submissions.is_dir() or segments[0] != SUBMISSIONS:
            raise PathInvalid
        self._check_names(*segments)
        current = submissions
        for part in segments[1:]:
            current = current / part
            if current.is_symlink() or (current.exists() and not current.is_dir()):
                raise PathInvalid
        if self.dry_run:
            self.planned.append(("submission-dir", Path(path)))
            return Path(path)
        self._create_dir(Path(path))
        return Path(path)


    def _submission_folder(self, folder: Path) -> tuple[str, ...]:
        """An existing folder below submissions/, reached without a symlink."""
        segments = self._parts(folder, (SUBMISSIONS,))
        if segments[0] != SUBMISSIONS or (self.root / SUBMISSIONS).is_symlink() or Path(folder).is_symlink() \
                or not Path(folder).is_dir():
            raise PathInvalid
        return segments

    def add_submission_copy(self, folder: Path, name: str, source: Path, sha256: str) -> Path | None:
        """Add a copy of `source` (a file below data/ with the confirmed SHA-256 `sha256`) to the submission folder
        `folder`, never replacing anything (plan quiz-submissions §5.2, D145).

        Candidates `name`, `<stem> (2)<ext>`, … (D81, shortened after D90): a regular file of the candidate name
        (also equal after case folding) with the same SHA-256 ends the copy (None); any other path of that name
        means the next candidate; a free name gets the copy through a temp file `.tmp-copy-<16 hex>` in the folder,
        fsync and a rename that never replaces. If the name appears in between (EEXIST), it is checked again.
        Returns the new path. A kill leaves at most the temp file; `remove_copy_leftovers` removes it.
        """
        segments = self._submission_folder(folder)
        folder = Path(folder)
        self._parts(source, (DATA,))
        if not isinstance(name, str) or name != paths.safe_name(name, file=True):
            raise PathInvalid
        budget = paths.file_budget(paths.units("/".join(segments[1:])))
        temp = folder / f"{COPY_PREFIX}{secrets.token_hex(8)}"
        self._check_names(*segments, name, temp.name)
        written = False
        try:
            for n in range(1, _MAX_COPY_CANDIDATES + 1):
                candidate = paths.shorten(paths.with_counter(name, n, file=True), budget, file=True)
                if candidate is None:
                    raise PathInvalid
                self._check_names(candidate)
                found = self._copy_candidate(folder, candidate, sha256)
                if found == "equal":
                    return None
                if found == "taken":
                    continue
                if self.dry_run:
                    self.planned.append(("submission-copy", folder / candidate))
                    return folder / candidate
                if not written:
                    written = True
                    self._write_copy(temp, source, sha256)
                try:
                    rename_noreplace(temp, folder / candidate)
                except PathInvalid:  # the name appeared since the check: never replaced, checked again
                    if self._copy_candidate(folder, candidate, sha256) == "equal":
                        return None
                    continue
                written = False
                self._fsync_folder(folder)
                return folder / candidate
            raise PathInvalid
        finally:
            if written:
                try:
                    os.unlink(temp)
                except FileNotFoundError:
                    pass

    def _copy_candidate(self, folder: Path, candidate: str, sha256: str) -> str:
        """`free`, `equal` (a regular file of this name with this SHA-256) or `taken`."""
        key = paths.fold(candidate)
        found = [e for e in os.scandir(folder) if paths.fold(e.name) == key]
        if not found:
            return "free"
        if any(e.is_file(follow_symlinks=False) and _file_sha256(e.path) == sha256 for e in found):
            return "equal"
        return "taken"

    def _write_copy(self, temp: Path, source: Path, sha256: str) -> None:
        """Only checked bytes reach the temp file; a source that no longer has `sha256` raises SourceChanged."""
        checker = self._register.stream_checker()
        digest = hashlib.sha256()
        out = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
        try:
            source_fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
            try:
                while chunk := os.read(source_fd, _COPY_CHUNK):
                    digest.update(chunk)
                    try:
                        free = checker.release(chunk)
                    except SecretInStream as exc:
                        self._secret_found("secret_stream", comparison=exc.comparison)
                    _write_all(out, free)
                try:
                    free = checker.finalize()
                except SecretInStream as exc:
                    self._secret_found("secret_stream_completion", comparison=exc.comparison)
                _write_all(out, free)
            finally:
                os.close(source_fd)
            if digest.hexdigest() != sha256:
                raise SourceChanged
            os.fsync(out)
        finally:
            os.close(out)

    def _fsync_folder(self, folder: Path) -> None:
        directory = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def remove_copy_leftovers(self, folder: Path) -> int:
        """The only deletion below submissions/: regular files named exactly like the temp files of
        `add_submission_copy` (`.tmp-copy-<16 hex>`), left by an interrupted copy (D145). Returns their number."""
        self._submission_folder(folder)
        leftovers = [Path(e.path) for e in os.scandir(folder)
                     if _COPY_LEFTOVER.fullmatch(e.name) and e.is_file(follow_symlinks=False)]
        for path in leftovers:
            if self.dry_run:
                self.planned.append(("delete", path))
            else:
                os.unlink(path)
        if leftovers and not self.dry_run:
            self._fsync_folder(Path(folder))
        return len(leftovers)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def _file_sha256(path) -> str:
    digest = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        while chunk := os.read(fd, _COPY_CHUNK):
            digest.update(chunk)
    finally:
        os.close(fd)
    return digest.hexdigest()


# RENAME_NOREPLACE through renameat2 from the glibc; None without the symbol.
_AT_FDCWD = -100
_RENAME_NOREPLACE = 1


def _load_renameat2():
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        function = libc.renameat2
    except (OSError, AttributeError):
        return None
    function.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    function.restype = ctypes.c_int
    return function


_renameat2 = _load_renameat2()


def rename_noreplace(source: Path, destination: Path) -> None:
    """Never onto an existing path. Without renameat2 (symbol, ENOSYS, EINVAL) lstat and os.rename under the
    exclusive storage lock; an occupied destination raises PathInvalid."""
    if _renameat2 is not None:
        result = _renameat2(_AT_FDCWD, os.fsencode(source), _AT_FDCWD, os.fsencode(destination), _RENAME_NOREPLACE)
        if result == 0:
            return
        error = ctypes.get_errno()
        if error == errno.EEXIST:
            raise PathInvalid
        if error not in (errno.ENOSYS, errno.EINVAL):
            raise OSError(error, os.strerror(error))
    if os.path.lexists(destination):
        raise PathInvalid
    os.rename(source, destination)
