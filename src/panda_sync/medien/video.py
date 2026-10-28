"""Neukodierung: lokale Quelle → eigener memfd → MP4-Prüfung → Secret-Prüfer → Ablage."""

import os
from panda_sync.medien.mp4info import untersuche
from panda_sync.netz.unterprozess import aufruf, ffmpeg_strom, FfmpegFehler
from panda_sync.ausgabe.fehler import Fehler


def kodiere(quelle, ziel, ablage, register, log, *, audio_eingabe=None, audio=None, dauer=None, vor_ersetzen=None):
    if ablage.dry_run:
        ablage.geplant.append(("kodiere", ziel))
        return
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
    a = aufruf(
        "ffmpeg",
        str(quelle),
        register,
        (ablage.wurzel / "state", ablage.wurzel / "data"),
        audio=modus,
        audio_eingabe=str(audio_eingabe) if audio_eingabe else None,
    )
    with ffmpeg_strom(
        a, log, register, (ablage.wurzel / "state", ablage.wurzel / "data"), timeout=timeout, max_bytes=max_bytes
    ) as strom:
        ausgabe = untersuche(strom)
        if not ausgabe.video or not ausgabe.faststart or (ausgabe.audio and not ausgabe.aac):
            raise FfmpegFehler(Fehler.FFMPEG_FEHLER)
        ablage.schreibe_strom(ziel, strom, vor_ersetzen=vor_ersetzen)
