"""The only write path for data/ and state/ (plan §2.3, §2.4).

Checked before the first byte: every path component (also temp names),
text and JSON content, for streams every piece with overlap. A match
in the SecretRegister aborts, deletes the temp file, writes nothing to the
target and reports `error=secret_in_output`.

- `data/`: write atomically (temp file in the target folder, fsync, os.replace),
  create folders, rename without replacing (RENAME_NOREPLACE), delete.
- Writes return the SHA-256 of the written bytes, formed while writing (plan download-passes §4).
- Parts (`state/parts/`): `write_part` and `check_part` return a `PartProof` of the released bytes, kept only in
  memory. `copy_part` takes a part over into data/ without a second check only with a proof of this storage whose
  register has not grown: a block reaches the temp file only when it equals the proof, and the check of the register
  plus the write, and the check plus the rename, each run under the register lock. Any deviation deletes the temp
  file and takes the full path of `write_stream` (D180). No byte reaches data/ that was not checked under the
  register valid when it is written.
- `state/`: write atomically only; the work file of `ffmpeg` in `state/encoding-work/` (D159).
- Any other path below the root, also a leftover `submissions/` (D154), is `PathInvalid`.
- Symlinks in roots and paths are rejected.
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

DATA, STATE = "data", "state"
WORK_FOLDER = "encoding-work"  # below state/: the output of ffmpeg (plan user-decisions §6b, D159)
_WORK_FILE = re.compile(r"ffmpeg-[0-9a-f]{16}\.mp4")
_TEMP_FILE = re.compile(r"\.tmp-[0-9a-f]{8}")  # exactly the temp names of write_stream
TEMP_JOURNAL = "temp-journal"  # below state/: one entry per temp file in data/ (code review round 1, UD-R1)
_JOURNAL_ENTRY = re.compile(r"[0-9a-f]{16}")
_PART_FILE = re.compile(r"([0-9a-f]{16})\.part")
_MAX_ENTRY = 8192  # bytes of one journal entry (UD-R5)
_BLOCK = 1024 * 1024  # a proof block ends at the first release boundary from this length on (plan download-passes §3.1)


class PathInvalid(Exception):
    """Path outside the allowed root, with `..` or through a symlink."""


class SecretInOutput(Exception):
    """A secret would end up in the path or in the content. Carries no text."""

    def __init__(self, step: str = "secret_structure", *, comparison: str | None = None):
        self.step = step
        self.comparison = comparison if comparison in STREAM_REASONS else None
        super().__init__()


class PartProof:
    """What a stream checker released into a part, only in the memory of this process (plan download-passes §3.1,
    D180): the part, its length, the SHA-256 of all released bytes, blocks `(length, SHA-256 digest)` that end at
    release boundaries, the checker and the storage that wrote or checked it. Never stored, logged or serialized."""

    __slots__ = ("storage", "path", "length", "sha256", "blocks", "checker")

    def __init__(self, storage, path, length, sha256, blocks, checker) -> None:
        self.storage, self.path, self.length, self.sha256 = storage, path, length, sha256
        self.blocks, self.checker = blocks, checker

    def __repr__(self) -> str:
        return f"PartProof({self.length} bytes)"


class _Released:
    """Digest and blocks over the released bytes, in order."""

    def __init__(self) -> None:
        self.length = 0
        self._whole = hashlib.sha256()
        self._block = hashlib.sha256()
        self._open = 0
        self.blocks = []

    def add(self, free: bytes) -> None:
        if not free:
            return
        self._whole.update(free)
        self._block.update(free)
        self._open += len(free)
        self.length += len(free)
        if self._open >= _BLOCK:
            self._end_block()

    def _end_block(self) -> None:
        self.blocks.append((self._open, self._block.digest()))
        self._block, self._open = hashlib.sha256(), 0

    def proof(self, storage, path, checker) -> PartProof:
        if self._open:
            self._end_block()
        return PartProof(storage, path, self.length, self._whole.hexdigest(), tuple(self.blocks), checker)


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

    def write_stream(self, path: Path, chunks: Iterable[bytes], *, before_replace=None) -> str:
        """Atomic: temp file `.tmp-<8 hex>` beside the target, fsync, `os.replace`, fsync of the folder. A temp file
        in data/ is journaled first (`state/temp-journal/`, code review round 1, UD-R1), so that after a kill the
        cleanup touches only journaled paths, never a look-alike of the user (D159 (7)). Returns the SHA-256 of the
        written bytes, formed while writing; `before_replace(temp, sha256)` gets it, too (plan download-passes §4)."""
        parts = self._parts(path, (DATA, STATE))
        destination = Path(path)
        while True:  # a free name: the journal entry must never name an existing file
            temp_name = f".tmp-{secrets.token_hex(4)}"
            if not os.path.lexists(destination.parent / temp_name):
                break
        self._check_names(*parts, temp_name)
        self._create_dir(destination.parent)
        temp = destination.parent / temp_name
        entry = self._journal_temp(temp) if parts[0] == DATA else None
        checker = self._register.stream_checker()
        digest = hashlib.sha256()
        created = False
        try:
            with open(temp, "xb") as file:
                created = True
                for chunk in chunks:
                    try:
                        free = checker.release(chunk)  # only checked bytes; open encodings stay withheld
                    except SecretInStream as exc:
                        self._secret_found("secret_stream", comparison=exc.comparison)
                    file.write(free)
                    file.flush()  # the temp file contains exactly the released bytes
                    digest.update(free)
                try:
                    free = checker.finalize()
                except SecretInStream as exc:
                    self._secret_found("secret_stream_completion", comparison=exc.comparison)
                file.write(free)
                file.flush()
                digest.update(free)
                os.fsync(file.fileno())
            sha256 = digest.hexdigest()
            if before_replace is not None:
                before_replace(temp, sha256)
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
        return sha256

    def copy_part(self, path: Path, proof: PartProof, *, before_replace) -> str:
        """Take a checked part over into data/ without a second check (plan download-passes §3.2, D180).

        Only with a proof of this storage whose checker saw no growth of the register: the part is read block by
        block, and a block reaches the temp file only when its length and SHA-256 equal the proof and the register
        is still unchanged; that check and the write, and the check and `os.replace`, each run under the register
        lock. After the last block the part must end. Any deviation (other bytes, shorter, longer, unreadable,
        grown register) deletes the temp file and takes the full path of `write_stream`. Returns the SHA-256."""
        parts = self._parts(path, (DATA,))
        source = Path(proof.path)
        # the part's folder like every state path; the part itself is opened with O_NOFOLLOW below (a symlink falls
        # back to the full check, as before)
        if (self._parts(source.parent, (STATE,)) != (STATE, "parts") or _PART_FILE.fullmatch(source.name) is None):
            raise PathInvalid
        destination = Path(path)
        if proof.storage is not self or not proof.checker.unchanged():
            return self.write_stream(destination, _read(source), before_replace=before_replace)
        while True:
            temp_name = f".tmp-{secrets.token_hex(4)}"
            if not os.path.lexists(destination.parent / temp_name):
                break
        self._check_names(*parts, temp_name)
        self._create_dir(destination.parent)
        temp = destination.parent / temp_name
        entry = self._journal_temp(temp)
        created = False
        try:
            try:
                fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o666)
                created = True
                try:
                    self._copy_blocks(source, fd, proof)
                    os.fsync(fd)
                finally:
                    os.close(fd)
                before_replace(temp, proof.sha256)
                with proof.checker.held() as unchanged:
                    if not unchanged:
                        raise _Deviation
                    os.replace(temp, destination)
            except _Deviation:
                temp.unlink(missing_ok=True)
                created = False
                os.unlink(entry)
                entry = None
                return self.write_stream(destination, _read(source), before_replace=before_replace)
        except BaseException:
            if created:
                temp.unlink(missing_ok=True)
            if entry is not None:
                entry.unlink(missing_ok=True)
            raise
        self._fsync_folder(destination.parent)
        os.unlink(entry)
        return proof.sha256

    def _copy_blocks(self, source: Path, fd: int, proof: PartProof) -> None:
        """Each block of the proof from the part into `fd`, only when it matches; `_Deviation` otherwise."""
        try:
            part = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        except OSError:
            raise _Deviation from None
        try:
            for length, digest in proof.blocks:
                block = _read_exactly(part, length)
                if len(block) != length or hashlib.sha256(block).digest() != digest:
                    raise _Deviation
                with proof.checker.held() as unchanged:
                    if not unchanged:
                        raise _Deviation
                    _write_all(fd, block)
            if _read_exactly(part, 1):
                raise _Deviation  # longer than proven
        finally:
            os.close(part)

    # Journal of temp files in data/ (code review rounds 1 to 3, UD-R1, D159 (7)): one entry per temp file below
    # state/temp-journal/, `<temp path relative to the root>\n`, written and synced before the temp file exists and
    # removed after the rename. After a kill the start of the next sync deletes the regular file at a journaled path;
    # temp data is synced again (user, 2026-11-06).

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

    def _journal_temp(self, temp: Path) -> Path:
        folder = self._journal_folder()
        self._create_dir(folder)
        entry = folder / secrets.token_hex(8)
        fd = os.open(entry, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            _write_all(fd, (temp.relative_to(self.root).as_posix() + "\n").encode())
            os.fsync(fd)
        finally:
            os.close(fd)
        self._fsync_folder(folder)
        return entry

    def _journaled(self, entry: Path) -> Path | None:
        """The temp path of a complete entry: one line, a path below data/ named `.tmp-<8 hex>` (UD-R5: bounded,
        strict); None for a torn, corrupt or foreign one, which never touches a file."""
        try:
            with open(entry, "rb") as file:
                raw = file.read(_MAX_ENTRY + 1)
            text = raw.decode("utf-8")
        except (OSError, UnicodeError):
            return None
        if len(raw) > _MAX_ENTRY or not text.endswith("\n") or text.count("\n") != 1 or "\x00" in text:
            return None
        path = self.root / text[:-1]
        try:
            parts = self._parts(path, (DATA,))
        except PathInvalid:
            return None
        return path if _TEMP_FILE.fullmatch(parts[-1]) else None

    def write_part(self, path: Path, chunks: Iterable[bytes], *, append: bool = False) -> PartProof:
        """Persist only released bytes; on resume rebuild the whole checker state. The proof covers every released
        byte in order, the ones the checker releases again from the existing part, too: exactly the part's bytes."""
        parts = self._parts(path, (STATE,))
        if len(parts) != 3 or parts[1] != "parts" or not parts[2].endswith(".part"):
            raise PathInvalid
        self._check_names(*parts)
        self._create_dir(path.parent)
        checker = self._register.stream_checker()
        released = _Released()
        pending = 0
        step = "secret_part_resume"
        try:
            if append and path.exists():
                with open(path, "rb") as source:
                    while chunk := source.read(65536):
                        free = checker.release(chunk)
                        released.add(free)
                        pending += len(chunk) - len(free)
            with open(path, "ab" if append else "wb") as file:
                step = "secret_part_stream"
                for chunk in chunks:
                    free = checker.release(chunk)
                    released.add(free)
                    skip = min(pending, len(free))
                    pending -= skip
                    file.write(free[skip:])
                    file.flush()
                step = "secret_part_completion"
                free = checker.finalize()
                released.add(free)
                file.write(free[pending:])
                file.flush()
                os.fsync(file.fileno())
        except SecretInStream as exc:
            path.unlink(missing_ok=True)
            self._secret_found(step, comparison=exc.comparison)
        return released.proof(self, path, checker)

    def check_part(self, path: Path) -> PartProof:
        """Repeat the secret check of a complete part, read-only; a match deletes nothing. The proof covers the
        released bytes like the one of `write_part`.

        Plan Medien-zweistufig §4.4: raw files of open encoding jobs are never opened for writing;
        the caller decides about the job and deletion.
        """
        parts = self._parts(path, (STATE,))
        if len(parts) != 3 or parts[1] != "parts" or not parts[2].endswith(".part"):
            raise PathInvalid
        self._check_names(*parts)
        checker = self._register.stream_checker()
        released = _Released()
        try:
            with open(path, "rb") as source:
                while chunk := source.read(65536):
                    released.add(checker.release(chunk))
            released.add(checker.finalize())
        except SecretInStream as exc:
            self._secret_found("secret_part_resume", comparison=exc.comparison)
        return released.proof(self, path, checker)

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
        """Temp files of `write_stream` that a kill or power loss left in data/ (D159 (7), code review rounds 1 to 3,
        UD-R1, UD-R5): only a regular file at a journaled path goes, never a folder, never through a symlink; nothing
        without a journal entry is touched. Temp data is synced again; a file the user puts at exactly a journaled
        path after a crash would go with it (the residual the user accepted, 2026-11-06). Only under the storage lock,
        which every writer to data/ holds. An OSError is a warning and the entry stays; a torn or corrupt entry goes
        with a warning. Returns the number removed."""
        folder = self._journal_folder()
        if not folder.is_dir():
            return 0
        removed = invalid = 0
        for item in sorted(os.scandir(folder), key=lambda e: e.name):
            if not _JOURNAL_ENTRY.fullmatch(item.name) or not item.is_file(follow_symlinks=False):
                continue  # not ours
            entry = Path(item.path)
            path = self._journaled(entry)
            try:
                if path is None:
                    invalid += 1
                elif (status := _lstat(path)) is not None and stat.S_ISREG(status.st_mode):
                    os.unlink(path)
                    removed += 1
                os.unlink(entry)
            except (OSError, PathInvalid):
                self._log.event(level="warning", step="temp_cleanup", error=ErrorCode.OS_ERROR)
        if invalid:
            self._log.event(level="warning", step="temp_cleanup", comparison="journal_invalid", count=invalid)
        if removed:
            self._log.event(step="temp_cleanup", count=removed)
        return removed

    def remove_part_leftovers(self, referenced) -> int:
        """Raw files below state/parts/ that no state entry references (plan known-bugs: a kill in the encoding service
        between its state commit and the unlink). Only a regular `<16 hex>.part` goes, never a folder, never through a
        symlink. Only under the storage lock, which every writer of state.parts and state/parts/ holds. An OSError is a
        warning and the file stays. Returns the number removed."""
        folder = self.root / STATE / "parts"
        if folder.is_symlink() or not folder.is_dir():
            return 0
        removed = 0
        for entry in sorted(os.scandir(folder), key=lambda e: e.name):
            match = _PART_FILE.fullmatch(entry.name)
            if match is None or match[1] in referenced or not entry.is_file(follow_symlinks=False):
                continue
            try:
                os.unlink(entry.path)
                removed += 1
            except OSError:
                self._log.event(level="warning", step="part_cleanup", error=ErrorCode.OS_ERROR)
        if removed:
            self._log.event(step="part_cleanup", count=removed)
        return removed

    def delete_state(self, path: Path) -> None:
        """A file or an empty folder below state/ (migration and service state, plan readability §8)."""
        self._parts(path, (STATE,))
        path = Path(path)
        if path.is_dir() and not path.is_symlink():
            os.rmdir(path)
        elif os.path.lexists(path):
            os.unlink(path)


class _Deviation(Exception):
    """The part or the register differs from the proof: take the full path."""


def _read(path: Path):
    with open(path, "rb") as file:
        while chunk := file.read(65536):
            yield chunk


def _read_exactly(fd: int, length: int) -> bytes:
    """Up to `length` bytes, fewer only at the end of the file; an OSError is a deviation."""
    out = bytearray()
    try:
        while len(out) < length:
            chunk = os.read(fd, length - len(out))
            if not chunk:
                break
            out += chunk
    except OSError:
        raise _Deviation from None
    return bytes(out)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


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
