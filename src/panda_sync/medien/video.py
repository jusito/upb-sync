"""Neukodierung: lokale Quelle → eigener memfd → MP4-Prüfung; geschrieben wird erst danach (Kodierdienst)."""

import os
from contextlib import contextmanager
from pathlib import Path

from panda_sync.medien.mp4info import untersuche
from panda_sync.netz.unterprozess import aufruf, ffmpeg_strom, FfmpegFehler
from panda_sync.ausgabe.fehler import Fehler


@contextmanager
def kodiere_strom(quelle, wurzel: Path, register, log, *, audio_eingabe=None, audio=None, dauer=None,
                  fortschritt=None):
    """Liefert die MP4-geprüfte Ausgabe im memfd; schreibt nichts. Eingaben nur unter state/ oder data/."""
    info = untersuche(quelle)
    ton = untersuche(audio_eingabe) if audio_eingabe is not None else info
    modus = audio or ("copy" if ton.aac else "aac")
    if modus == "copy" and not ton.aac:
        modus = "aac"
    dauer = dauer if dauer is not None else info.dauer
    timeout = 600 + dauer if dauer is not None else 14400
    try:
        max_bytes = int(os.environ.get("PANDA_VIDEO_MAX_MIB", "2048")) * 1024 * 1024
    except ValueError:
        raise FfmpegFehler(Fehler.VIDEO_ZU_GROSS) from None
    wurzeln = (Path(wurzel) / "state", Path(wurzel) / "data")
    a = aufruf(
        "ffmpeg",
        str(quelle),
        register,
        wurzeln,
        audio=modus,
        audio_eingabe=str(audio_eingabe) if audio_eingabe else None,
    )
    with ffmpeg_strom(
        a, log, register, wurzeln, timeout=timeout, max_bytes=max_bytes, fortschritt=fortschritt
    ) as strom:
        ausgabe = untersuche(strom)
        if not ausgabe.video or not ausgabe.faststart or (ausgabe.audio and not ausgabe.aac):
            raise FfmpegFehler(Fehler.FFMPEG_FEHLER)
        yield strom


def kodiere(quelle, ziel, ablage, register, log, *, audio_eingabe=None, audio=None, dauer=None, vor_ersetzen=None):
    if ablage.dry_run:
        ablage.geplant.append(("kodiere", ziel))
        return
    with kodiere_strom(quelle, ablage.wurzel, register, log, audio_eingabe=audio_eingabe, audio=audio,
                       dauer=dauer) as strom:
        ablage.schreibe_strom(ziel, strom, vor_ersetzen=vor_ersetzen)
