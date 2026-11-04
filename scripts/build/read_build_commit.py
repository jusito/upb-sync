#!/usr/bin/env -S python3 -I
"""Build step: read the commit from `<context>/.git` without git and write it to `<output>` (D65).

Usage: read_build_commit.py <context> <output>

Reads only `.git/HEAD`, a loose ref below `.git/refs/` and `.git/packed-refs`. Missing or invalid git data
(worktree with `.git` as a file, broken `HEAD`, missing ref) gives `unknown` and exit 0; the build goes on.
The output is one line, never a ref name; stdout stays empty. Exit 4 on a wrong call or an unwritable output,
with a fixed line on stderr without paths.
"""

import re
import sys
from pathlib import Path

UNKNOWN = "unknown"
EXIT_USAGE = 4
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_REF = re.compile(r"refs/[A-Za-z0-9._/-]{1,250}")


def _text(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise OSError
    return path.read_bytes().decode("ascii")


def _line(text: str) -> str:
    return text[:-1] if text.endswith("\n") else text


def _loose(git: Path, ref: str) -> str | None:
    path = git
    for part in ref.split("/"):
        path = path / part
        if path.is_symlink():
            raise OSError
    return _line(_text(path)) if path.exists() else None


def _packed(git: Path, ref: str) -> str | None:
    path = git / "packed-refs"
    if not path.exists():
        return None
    for line in _text(path).splitlines():
        if line.startswith(("#", "^")):
            continue
        value, _, name = line.partition(" ")
        if name == ref:
            return value
    return None


def read_commit(context: Path) -> str:
    git = context / ".git"
    if git.is_symlink() or not git.is_dir():
        return UNKNOWN
    head = _line(_text(git / "HEAD"))
    if _COMMIT.fullmatch(head):
        return head
    if not head.startswith("ref: "):
        return UNKNOWN
    ref = head[len("ref: "):]
    if not _REF.fullmatch(ref) or len(ref) > 255 or any(p in ("", ".", "..") for p in ref.split("/")):
        return UNKNOWN
    value = _loose(git, ref)
    if value is None:
        value = _packed(git, ref)
    return value if value is not None and _COMMIT.fullmatch(value) else UNKNOWN


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not Path(argv[0]).is_dir():
        sys.stderr.write("read_build_commit: invalid call\n")
        return EXIT_USAGE
    try:
        commit = read_commit(Path(argv[0]))
    except Exception:  # any unreadable or undecodable git data
        commit = UNKNOWN
    output = Path(argv[1])
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(commit + "\n", encoding="ascii")
    except OSError:
        sys.stderr.write("read_build_commit: output not writable\n")
        return EXIT_USAGE
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
