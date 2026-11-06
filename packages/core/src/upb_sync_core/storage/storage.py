"""The only write path for data/ and state/ (plan §2.3, §2.4).

Checked before the first byte: every path component (also temp names),
text and JSON content, for streams every piece with overlap. A match
in the SecretRegister aborts, deletes the temp file, writes nothing to the
target and reports `error=secret_in_output`.

- `data/`: write atomically (temp file in the target folder, fsync, os.replace),
  create folders, rename without replacing (RENAME_NOREPLACE), delete.
- `state/`: write atomically only; the work file of `ffmpeg` in `state/encoding-work/` (D159).
- Any other path below the root, also a leftover `submissions/` (D154), is `PathInvalid`.
- Symlinks in roots and paths are rejected.
"""

import ctypes
import errno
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

DATA, STATE = "data", "state"
WORK_FOLDER = "encoding-work"  # below state/: the output of ffmpeg (plan user-decisions §6b, D159)
_WORK_FILE = re.compile(r"ffmpeg-[0-9a-f]{16}\.mp4")
_TEMP_FILE = re.compile(r"\.tmp-[0-9a-f]{8}")  # exactly the temp names of write_stream
TEMP_JOURNAL = "temp-journal"  # below state/: one entry per temp file in data/ (review round 1, UD-R1)
_JOURNAL_ENTRY = re.compile(r"[0-9a-f]{16}")


class PathInvalid(Exception):
    """Path outside the allowed root, with `..` or through a symlink."""


class SecretInOutput(Exception):
    """A secret would end up in the path or in the content. Carries no text."""

    def __init__(self, step: str = "secret_structure", *, comparison: str | None = None):
        self.step = step
        self.comparison = comparison if comparison in STREAM_REASONS else None
        super().__init__()


class Storage:
    def __init__(self, root: Path, register: SecretRegister, log: Log) -> None:
        self.root = Path(root).absolute()
        self._register = register
        self._log = log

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
        """Atomic: temp file `.tmp-<8 hex>` beside the target, fsync, `os.replace`, fsync of the folder. A temp file
        in data/ is journaled first (`state/temp-journal/`, review round 1, UD-R1), so that the cleanup after a kill
        removes only our own temp files, never a look-alike of the user."""
        parts = self._parts(path, (DATA, STATE))
        destination = Path(path)
        while True:  # a free name: the journal entry must never name an existing file
            temp_name = f".tmp-{secrets.token_hex(4)}"
            if not os.path.lexists(destination.parent / temp_name):
                break
        self._check_names(*parts, temp_name)
        self._create_dir(destination.parent)
        temp = destination.parent / temp_name
        entry = self._journal_temp(temp, destination) if parts[0] == DATA else None
        checker = self._register.stream_checker()
        created = False
        try:
            with open(temp, "xb") as file:
                created = True
                if entry is not None:
                    self._journal_inode(entry, os.fstat(file.fileno()))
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
            if created:  # never a file this call did not create
                temp.unlink(missing_ok=True)
            if entry is not None:
                entry.unlink(missing_ok=True)
            raise
        self._fsync_folder(destination.parent)
        if entry is not None:
            os.unlink(entry)

    # Journal of temp files in data/ (review round 1, UD-R1): one entry per temp file below state/temp-journal/,
    # `<temp path>\n<target path>\n` (relative to the root) before the temp file exists, then `<dev> <inode>\n` right
    # after its creation.

    def _fsync_folder(self, folder: Path) -> None:
        directory = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def _journal_folder(self) -> Path:
        folder = self.root / STATE / TEMP_JOURNAL
        self._parts(folder / "x", (STATE,))
        if folder.is_symlink():
            raise PathInvalid
        return folder

    def _journal_temp(self, temp: Path, destination: Path) -> Path:
        folder = self._journal_folder()
        self._create_dir(folder)
        entry = folder / secrets.token_hex(8)
        fd = os.open(entry, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            os.write(fd, (temp.relative_to(self.root).as_posix() + "\n"
                          + destination.relative_to(self.root).as_posix() + "\n").encode())
            os.fsync(fd)
        finally:
            os.close(fd)
        self._fsync_folder(folder)
        return entry

    def _journal_inode(self, entry: Path, status) -> None:
        fd = os.open(entry, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            os.write(fd, f"{status.st_dev} {status.st_ino}\n".encode())
            os.fsync(fd)
        finally:
            os.close(fd)

    def _journaled(self, entry: Path) -> tuple[Path, Path, tuple[int, int] | None] | None:
        """(temp path, target path, (dev, inode) or None) of a complete entry; None for a torn or foreign one."""
        try:
            text = entry.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return None
        lines = text.split("\n")
        if len(lines) < 3 or not lines[0] or not lines[1]:
            return None
        path, target = self.root / lines[0], self.root / lines[1]
        try:
            parts = self._parts(path, (DATA,))
            self._parts(target, (DATA,))
        except PathInvalid:
            return None
        if _TEMP_FILE.fullmatch(parts[-1]) is None or target.parent != path.parent:
            return None
        inode = None
        if len(lines) >= 4 and re.fullmatch(r"[0-9]+ [0-9]+", lines[2]):
            dev, ino = lines[2].split()
            inode = (int(dev), int(ino))
        return path, target, inode

    def write_part(self, path: Path, chunks: Iterable[bytes], *, append: bool = False) -> int:
        """Persist only released bytes; on resume rebuild the whole checker state."""
        parts = self._parts(path, (STATE,))
        if len(parts) != 3 or parts[1] != "parts" or not parts[2].endswith(".part"):
            raise PathInvalid
        self._check_names(*parts)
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
        path.unlink(missing_ok=True)

    # Folders in data/ (plan readability §5.4)

    def create_folder(self, path: Path) -> Path:
        """Create a folder and its missing parents below data/."""
        segments = self._parts(path, (DATA,))
        self._check_names(*segments)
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
        os.unlink(path)
        return True

    def remove_empty_folder(self, path: Path) -> bool:
        """`rmdir` of a folder below data/ only when it is empty and no symlink; True when it is gone."""
        self._parts(path, (DATA,))
        path = Path(path)
        if path.is_symlink() or not path.is_dir():
            return not os.path.lexists(path)
        try:
            os.rmdir(path)
        except OSError as exc:
            if exc.errno in (errno.ENOTEMPTY, errno.EEXIST):
                return False
            raise
        return True

    # Work file of ffmpeg (plan user-decisions §6b, D159): never in data/, no size limit, removed after each job

    def open_work_file(self) -> tuple[Path, int]:
        """A new empty `state/encoding-work/ffmpeg-<16 hex>.mp4`, mode 0600, opened read-write; the folder is created
        when missing and is never a symlink."""
        folder = self.root / STATE / WORK_FOLDER
        self._parts(folder / "x", (STATE,))
        if folder.is_symlink():
            raise PathInvalid
        self._create_dir(folder)
        path = folder / f"ffmpeg-{secrets.token_hex(8)}.mp4"
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        return path, fd

    def _work_file(self, path: Path) -> Path:
        path = Path(path)
        parts = self._parts(path, (STATE,))
        if parts[1:-1] != (WORK_FOLDER,) or _WORK_FILE.fullmatch(parts[-1]) is None:
            raise PathInvalid
        return path

    def remove_work_file(self, path: Path) -> None:
        """Exactly this work file; a missing one is no error."""
        path = self._work_file(path)
        if path.is_file() and not path.is_symlink():
            os.unlink(path)

    def remove_work_leftovers(self) -> int:
        """At the start of the encoding service (one service at a time): every regular work file of an ended run goes;
        other entries and symlinks stay and are counted (`encoding_work_foreign`). Returns the number removed."""
        folder = self.root / STATE / WORK_FOLDER
        self._parts(folder / "x", (STATE,))
        if folder.is_symlink() or not folder.is_dir():
            return 0
        removed = foreign = 0
        for entry in os.scandir(folder):
            if _WORK_FILE.fullmatch(entry.name) and entry.is_file(follow_symlinks=False):
                os.unlink(entry.path)
                removed += 1
            else:
                foreign += 1
        if foreign:
            self._log.event(level="warning", step="encoding_work_foreign", count=foreign)
        return removed

    def remove_temp_leftovers(self) -> int:
        """Temp files of `write_stream` in data/ that a kill or power loss left (D159 d, review round 1, UD-R1): only
        the ones the journal proves to be ours, i.e. a regular file at the journaled path with the journaled inode
        while the target does not hold that inode (else the rename happened and the entry is only stale), or an empty
        one when the kill came before the inode record. A file of the user, even with exactly such a name, has
        no entry and stays. Only under the storage lock, which every writer to data/ holds. An OSError is a warning,
        the entry stays for the next run. Returns the number removed."""
        folder = self._journal_folder()
        if not folder.is_dir():
            return 0
        removed = 0
        for item in sorted(os.scandir(folder), key=lambda e: e.name):
            if not _JOURNAL_ENTRY.fullmatch(item.name) or not item.is_file(follow_symlinks=False):
                continue  # not ours
            entry = Path(item.path)
            found = self._journaled(entry)
            try:
                if found is not None:
                    path, target, inode = found
                    status, renamed = _lstat(path), _lstat(target)
                    if status is not None and stat.S_ISREG(status.st_mode) and (
                            (inode is not None and (status.st_dev, status.st_ino) == inode
                             and (renamed is None or (renamed.st_dev, renamed.st_ino) != inode))
                            or (inode is None and status.st_size == 0)):
                        os.unlink(path)
                        removed += 1
                os.unlink(entry)
            except OSError:
                self._log.event(level="warning", step="temp_cleanup", error=ErrorCode.OS_ERROR)
        return removed

    def delete_state(self, path: Path) -> None:
        """A file or an empty folder below state/ (migration and service state, plan readability §8)."""
        self._parts(path, (STATE,))
        path = Path(path)
        if path.is_dir() and not path.is_symlink():
            os.rmdir(path)
        elif os.path.lexists(path):
            os.unlink(path)


def _lstat(path: Path):
    try:
        return os.lstat(path)
    except FileNotFoundError:
        return None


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
