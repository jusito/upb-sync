"""Nur Metadatenextraktion durch yt-dlp; Medienbytes laden ausschließlich über Lader/Y3."""

from urllib.parse import urlsplit
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.medien.download import MedienFehler
from panda_sync.netz.kontext import Herkunft
from panda_sync.netz.ytdlp import PandaYoutubeDL, YtdlpSperre, YoutubeKeinFormat


def extrahiere(link, umgebung, aufruf):
    try:
        with PandaYoutubeDL(umgebung.client, umgebung.log) as y:
            info = y.extract_info(aufruf.start_url, download=False)
            hatte_y2 = y.hatte_y2
    except YoutubeKeinFormat:
        raise MedienFehler(Fehler.YOUTUBE_KEIN_FORMAT) from None
    except YtdlpSperre:
        raise
    except Exception:
        raise MedienFehler(Fehler.YOUTUBE_EXTRAKTION) from None
    if (
        not isinstance(info, dict)
        or info.get("id") != aufruf.video
        or info.get("_type") not in (None, "video")
        or info.get("live_status") not in (None, "not_live", "was_live")
    ):
        raise MedienFehler(Fehler.YOUTUBE_KEIN_FORMAT)
    spuren = info.get("requested_formats") or [info]
    if not 1 <= len(spuren) <= 2:
        raise MedienFehler(Fehler.YOUTUBE_KEIN_FORMAT)
    for spur in spuren:
        try:
            u = urlsplit(spur["url"])
        except KeyError, TypeError, ValueError:
            raise MedienFehler(Fehler.YOUTUBE_KEIN_FORMAT) from None
        if (
            u.scheme != "https"
            or not (u.hostname or "").endswith(".googlevideo.com")
            or u.path != "/videoplayback"
            or spur.get("protocol") != "https"
            or (spur.get("height") is not None and spur["height"] > 1080)
        ):
            raise MedienFehler(Fehler.YOUTUBE_KEIN_FORMAT)
        umgebung.kontext.merke_link(
            spur["url"], Herkunft("Y2" if hatte_y2 else "Y1", aufruf=aufruf.id, video=aufruf.video)
        )
    return info, spuren
