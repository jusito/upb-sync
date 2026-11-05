"""File name from the source path, never from Content-Disposition."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from upb_sync_core.storage import paths
from upb_sync_core.storage.storage import PathInvalid


# Spec §4 and AP B: this namespace belongs to the adapters, even before their first write.
ADAPTER_FILES = frozenset(
    {
        "kurs.json",
        "aktivitaet.json",
        "termine.json",
        "stundenplan.json",
        "anweisungen.md",
        "anweisung.md",
        "bewertung.json",
        "feedback.md",
    }
)
_REVIEW = re.compile(r"review__a[0-9]+\.md")


def raw_destination(url: str, dir: Path) -> Path:
    path = urlsplit(url).path
    teile = unquote(path).split("/")
    if any(t in (".", "..") or "\\" in t for t in teile):
        raise PathInvalid
    if "mod_folder" in teile:
        i = teile.index("mod_folder")
        if teile[i + 1 : i + 2] != ["content"] or len(teile) < i + 4:
            raise PathInvalid
        names = teile[i + 3 :]
    else:
        names = teile[-1:]
    if not all(names):
        raise PathInvalid
    return dir.joinpath(*(paths.clean(n) for n in names))


def reserve(destination: Path, quellpfad: str, occupied: dict[Path, str]) -> Path:
    if destination.name in ADAPTER_FILES or _REVIEW.fullmatch(destination.name) or (destination in occupied and occupied[destination] != quellpfad):
        destination = destination.with_name(paths.collision(destination.name, quellpfad))
    if destination in occupied and occupied[destination] != quellpfad:
        raise PathInvalid
    occupied[destination] = quellpfad
    return destination


def destination_name(url: str, dir: Path, occupied: dict[Path, str], *, video: bool = False) -> Path:
    destination = raw_destination(url, dir)
    if video:
        destination = destination.with_suffix(".mp4")
    return reserve(destination, urlsplit(url).path, occupied)
