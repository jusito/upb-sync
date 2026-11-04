"""Only metadata extraction through yt-dlp; media bytes are loaded exclusively via Loader/Y3."""

from urllib.parse import urlsplit
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.media.download import MediaError
from upb_sync_core.net.context import Origin
from upb_sync_core.net.ytdlp import UpbSyncYoutubeDL, YtdlpLock, YoutubeNoFormat


def extract(link, environment, call):
    try:
        with UpbSyncYoutubeDL(environment.client, environment.log) as y:
            info = y.extract_info(call.start_url, download=False)
            had_y2 = y.had_y2
    except YoutubeNoFormat:
        raise MediaError(ErrorCode.YOUTUBE_NO_FORMAT) from None
    except YtdlpLock:
        raise
    except Exception:
        raise MediaError(ErrorCode.YOUTUBE_EXTRACTION) from None
    if (
        not isinstance(info, dict)
        or info.get("id") != call.video
        or info.get("_type") not in (None, "video")
        or info.get("live_status") not in (None, "not_live", "was_live")
    ):
        raise MediaError(ErrorCode.YOUTUBE_NO_FORMAT)
    spuren = info.get("requested_formats") or [info]
    if not 1 <= len(spuren) <= 2:
        raise MediaError(ErrorCode.YOUTUBE_NO_FORMAT)
    for track in spuren:
        try:
            u = urlsplit(track["url"])
        except KeyError, TypeError, ValueError:
            raise MediaError(ErrorCode.YOUTUBE_NO_FORMAT) from None
        if (
            u.scheme != "https"
            or not (u.hostname or "").endswith(".googlevideo.com")
            or u.path != "/videoplayback"
            or track.get("protocol") != "https"
            or (track.get("height") is not None and track["height"] > 1080)
        ):
            raise MediaError(ErrorCode.YOUTUBE_NO_FORMAT)
        environment.context.remember_link(
            track["url"], Origin("Y2" if had_y2 else "Y1", call=call.id, video=call.video)
        )
    return info, spuren
