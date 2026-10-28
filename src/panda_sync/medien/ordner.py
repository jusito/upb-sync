"""Dateiname aus dem Quellpfad, niemals aus Content-Disposition."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from panda_sync.ablage import pfade
from panda_sync.ablage.ablage import PfadUngueltig


# Spec §4 und AP B: Dieser Namensraum gehört den Adaptern, auch vor deren erstem Schreiben.
ADAPTERDATEIEN = frozenset(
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


def rohziel(url: str, ordner: Path) -> Path:
    pfad = urlsplit(url).path
    teile = unquote(pfad).split("/")
    if any(t in (".", "..") or "\\" in t for t in teile):
        raise PfadUngueltig
    if "mod_folder" in teile:
        i = teile.index("mod_folder")
        if teile[i + 1 : i + 2] != ["content"] or len(teile) < i + 4:
            raise PfadUngueltig
        namen = teile[i + 3 :]
    else:
        namen = teile[-1:]
    if not all(namen):
        raise PfadUngueltig
    return ordner.joinpath(*(pfade.bereinige(n) for n in namen))


def reserviere(ziel: Path, quellpfad: str, belegt: dict[Path, str]) -> Path:
    if ziel.name in ADAPTERDATEIEN or _REVIEW.fullmatch(ziel.name) or (ziel in belegt and belegt[ziel] != quellpfad):
        ziel = ziel.with_name(pfade.kollision(ziel.name, quellpfad))
    if ziel in belegt and belegt[ziel] != quellpfad:
        raise PfadUngueltig
    belegt[ziel] = quellpfad
    return ziel


def zielname(url: str, ordner: Path, belegt: dict[Path, str], *, video: bool = False) -> Path:
    ziel = rohziel(url, ordner)
    if video:
        ziel = ziel.with_suffix(".mp4")
    return reserviere(ziel, urlsplit(url).path, belegt)
