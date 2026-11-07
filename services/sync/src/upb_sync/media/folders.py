"""File name from the source path, never from Content-Disposition."""

import re
from collections.abc import Mapping, MutableMapping
from pathlib import Path
from urllib.parse import unquote, urlsplit
from upb_sync_core.storage import paths
from upb_sync_core.storage.storage import PathInvalid


# Plan readability §5.3: names the adapters own in their folders, taken even before the first write.
RESERVED_NAMES = frozenset(
    {
        "instructions.md",
        "feedback.md",
        "my-submission",
        "announcements",
        "events.json",
        "events.md",
        "grades.md",
        "timetable.json",
    }
)
# quiz reviews and their files in the activity folder (plan quiz-submissions §4.3, user-decisions §5.2)
_REVIEW = re.compile(r"review-[0-9]+(\.md)?")
_ONLINE_TEXT = "online-text.md"  # the own online text in my-submission/ (§5.1)
_MY_SUBMISSION = "my-submission"


def raw_destination(url: str, dir: Path, *, base: Path | None = None) -> Path:
    """Safe name per segment of the source path (§5.1); with `base` (data/) also the length limits of §5.6."""
    path = urlsplit(url).path
    parts = unquote(path).split("/")
    if any(t in (".", "..") or "\\" in t for t in parts):
        raise PathInvalid
    if "mod_folder" in parts:
        i = parts.index("mod_folder")
        if parts[i + 1 : i + 2] != ["content"] or len(parts) < i + 4:
            raise PathInvalid
        names = parts[i + 3 :]
    else:
        names = parts[-1:]
    if not all(names):
        raise PathInvalid
    names = [paths.safe_name(n, file=i == len(names) - 1) for i, n in enumerate(names)]
    if base is None:
        return dir.joinpath(*names)
    destination = dir
    for i, name in enumerate(names):
        parent = paths.units(destination.relative_to(base).as_posix())
        last = i == len(names) - 1
        budget = paths.file_budget(parent) if last else paths.folder_budget(parent, levels_below=None)
        short = paths.shorten(name, budget, file=last)
        if short is None:
            raise PathInvalid
        destination = destination / short
    return destination


class Occupied(MutableMapping):
    """Occupied path → its source, indexed by folder and folded name (plan download-passes §6): `_taken` looks only at
    the paths of the same name instead of all of them. Every change goes through `__setitem__` and `__delitem__`."""

    def __init__(self) -> None:
        self._paths: dict[Path, str] = {}
        self._folded: dict[tuple[Path, str], dict[Path, str]] = {}

    def __getitem__(self, path: Path) -> str:
        return self._paths[path]

    def __setitem__(self, path: Path, source_path: str) -> None:
        self._paths[path] = source_path
        self._folded.setdefault((path.parent, paths.fold(path.name)), {})[path] = source_path

    def __delitem__(self, path: Path) -> None:
        del self._paths[path]
        key = (path.parent, paths.fold(path.name))
        del self._folded[key][path]
        if not self._folded[key]:
            del self._folded[key]

    def __iter__(self):
        return iter(self._paths)

    def __len__(self) -> int:
        return len(self._paths)

    def same_name(self, destination: Path) -> Mapping[Path, str]:
        """The paths in the folder of `destination` whose name is equal after NFC and casefold."""
        return self._folded.get((destination.parent, paths.fold(destination.name)), {})


def _taken(destination: Path, source_path: str, occupied: Occupied) -> bool:
    """Taken by another source, also when equal only after NFC and casefold (§5.3)."""
    if occupied.get(destination, source_path) != source_path:
        return True
    return any(p != destination and q != source_path for p, q in occupied.same_name(destination).items())


def as_video(destination: Path) -> Path:
    """`.mp4` instead of the extension of §5.1; a name like `Talk 1.2 recording` keeps its dots."""
    stem, _ = paths.split_extension(destination.name, file=True)
    return destination.with_name(stem + ".mp4")


def fit(destination: Path, base: Path) -> Path:
    """Length limit of §5.6 for a file below `base` (data/)."""
    parent = destination.parent.relative_to(base).as_posix()
    short = paths.shorten(destination.name, paths.file_budget(paths.units(parent)), file=True)
    if short is None:
        raise PathInvalid
    return destination.with_name(short)


def reserve(destination: Path, source_path: str, occupied: Occupied, *, base: Path | None = None) -> Path:
    """Collision suffix on the full name, then (with `base`) the length limit of §5.6 (review F1)."""
    name = paths.fold(destination.name)
    if name in RESERVED_NAMES or _REVIEW.fullmatch(name) \
            or (name == _ONLINE_TEXT and destination.parent.name == _MY_SUBMISSION) \
            or _taken(destination, source_path, occupied):
        destination = destination.with_name(paths.collision(destination.name, source_path))
    if base is not None:
        destination = fit(destination, base)
    if _taken(destination, source_path, occupied):
        raise PathInvalid
    occupied[destination] = source_path
    return destination


def destination_name(url: str, dir: Path, occupied: Occupied, *, video: bool = False) -> Path:
    destination = raw_destination(url, dir)
    if video:
        destination = destination.with_suffix(".mp4")
    return reserve(destination, urlsplit(url).path, occupied)
