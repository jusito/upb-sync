"""Systematic fault injection for every mutating file operation of the storage layer (plan user-decisions §8).

Every mutating operation that `upb_sync_core.storage.storage` performs below the root — create or open for
writing, write, fsync, truncate, rename (also RENAME_NOREPLACE), unlink, mkdir, rmdir — and the `ftruncate` of the
work file in `upb_sync_core.net.subprocesses` is a numbered point. Not individual points: the writes of the `ffmpeg`
child process (covered by a real SIGKILL while it writes) and the inner steps of `shutil.rmtree` (one point). An
`Injector` with `at=n` acts at point n:

- `Killed` (default): the process dies before the operation; every later operation raises `Killed` again, so neither
  a `finally` nor an `except BaseException` cleanup reaches the disk (`torn`: a write lands with half of its bytes).
- `error=<errno>`: the operation raises that `OSError` once and the run goes on.

`Injector()` without `at` only records the points (`kinds`), the reference for a matrix over every point.
"""

import builtins
import os
import pathlib
from contextlib import contextmanager

from upb_sync_core.net import subprocesses as subprocesses_module
from upb_sync_core.storage import storage as storage_module

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


class Killed(BaseException):
    """The process is gone: nothing after this point reaches the disk."""


class Injector:
    def __init__(self, at=None, *, torn=False, error=None, only=None):
        self.at, self.torn, self.error, self.only = at, torn, error, only
        self.count, self.dead, self.kinds = 0, False, []

    def step(self, kind: str) -> str | None:
        """None: go on; 'kill' or 'error' at the chosen point."""
        if self.dead:
            raise Killed
        if self.only is not None and kind not in self.only:
            return None
        self.count += 1
        self.kinds.append(kind)
        if self.count != self.at:
            return None
        if self.error is not None:
            return "error"
        self.dead = True
        return "kill"

    def act(self, kind: str, path=None) -> None:
        what = self.step(kind)
        if what == "kill":
            raise Killed
        if what == "error":
            raise OSError(self.error, os.strerror(self.error), str(path) if path is not None else None)


class _File:
    """A file object of `open()` in the storage module: every write and truncate is a point."""

    def __init__(self, injector, file):
        self._injector, self._file = injector, file

    def write(self, data):
        what = self._injector.step("write")
        if what == "kill":
            if self._injector.torn:
                self._file.write(bytes(data)[: len(data) // 2])
                self._file.flush()
            raise Killed
        if what == "error":
            raise OSError(self._injector.error, os.strerror(self._injector.error))
        return self._file.write(data)

    def truncate(self, *args):
        self._injector.act("truncate")
        return self._file.truncate(*args)

    def __getattr__(self, name):
        return getattr(self._file, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._file.close()  # closing changes nothing on the disk

    def __iter__(self):
        return iter(self._file)


class _Os:
    def __init__(self, injector):
        self._injector = injector

    def __getattr__(self, name):
        return getattr(os, name)

    def open(self, path, flags, mode=0o777, **kw):
        if flags & _WRITE_FLAGS:
            self._injector.act("create", path)
        return os.open(path, flags, mode, **kw)

    def write(self, fd, data):
        what = self._injector.step("write")
        if what == "kill":
            if self._injector.torn:
                os.write(fd, bytes(data)[: len(data) // 2])
            raise Killed
        if what == "error":
            raise OSError(self._injector.error, os.strerror(self._injector.error))
        return os.write(fd, data)

    def fsync(self, fd):
        self._injector.act("fsync")
        return os.fsync(fd)

    def ftruncate(self, fd, length):
        self._injector.act("truncate")
        return os.ftruncate(fd, length)

    def replace(self, src, dst, **kw):
        self._injector.act("rename", dst)
        return os.replace(src, dst, **kw)

    def rename(self, src, dst, **kw):
        self._injector.act("rename", dst)
        return os.rename(src, dst, **kw)

    def unlink(self, path, **kw):
        self._injector.act("unlink", path)
        return os.unlink(path, **kw)

    def remove(self, path, **kw):
        self._injector.act("unlink", path)
        return os.remove(path, **kw)

    def mkdir(self, path, *args, **kw):
        self._injector.act("mkdir", path)
        return os.mkdir(path, *args, **kw)

    def rmdir(self, path, **kw):
        self._injector.act("rmdir", path)
        return os.rmdir(path, **kw)


class _Shutil:
    def __init__(self, injector):
        self._injector = injector

    def __getattr__(self, name):
        import shutil
        return getattr(shutil, name)

    def rmtree(self, path, *args, **kw):
        import shutil
        self._injector.act("rmtree", path)
        return shutil.rmtree(path, *args, **kw)


@contextmanager
def injected(monkeypatch, injector: Injector):
    """Route every file operation of the storage module through `injector` while the block runs."""
    rename_noreplace = storage_module.rename_noreplace
    unlink = pathlib.Path.unlink

    def rename(src, dst):
        injector.act("rename", dst)
        return rename_noreplace(src, dst)

    def opener(file, mode="r", *args, **kw):
        if any(c in mode for c in "wxa+"):
            injector.act("create", file)
            return _File(injector, builtins.open(file, mode, *args, **kw))
        return builtins.open(file, mode, *args, **kw)

    def path_unlink(self, missing_ok=False):
        injector.act("unlink", self)  # also the cleanup of a temp file: a dead process cleans nothing up
        return unlink(self, missing_ok=missing_ok)

    with monkeypatch.context() as m:
        m.setattr(storage_module, "os", _Os(injector))
        m.setattr(subprocesses_module, "os", _Os(injector))  # `ftruncate` of the work file in `ffmpeg_stream`
        m.setattr(storage_module, "shutil", _Shutil(injector))
        m.setattr(storage_module, "open", opener, raising=False)
        m.setattr(storage_module, "rename_noreplace", rename)
        m.setattr(pathlib.Path, "unlink", path_unlink)
        yield injector


def snapshot(root, *bases, skip=lambda path: False) -> dict:
    """Every path below `root/<base>` with its bytes (None for a folder, `->target` for a symlink)."""
    found = {}
    for base in bases:
        for path in sorted((root / base).rglob("*")):
            rel = path.relative_to(root).as_posix()
            if skip(path):
                continue
            if path.is_symlink():
                found[rel] = "->" + os.readlink(path)
            else:
                found[rel] = None if path.is_dir() else path.read_bytes()
    return found
