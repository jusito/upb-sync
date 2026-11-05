"""The only yt-dlp import and request director; the audit hook is additional protection (AP E §2.5)."""

import io
import os
import sys
from contextlib import contextmanager
from contextvars import ContextVar

os.environ["YTDLP_NO_PLUGINS"] = "1"
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError, ExtractorError
from yt_dlp.networking.common import RequestDirector, RequestHandler, Response
from yt_dlp.networking.exceptions import HTTPError, RequestError

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import tame_libraries
from upb_sync_core.net.response import Reply, ResponseTooLarge, ReplyWithheld, NetError
from upb_sync_core.net.client import PolicyRejected

_ACTIVE = ContextVar("upb_sync_ytdlp_active", default=False)
_TRANSPORT = ContextVar("upb_sync_ytdlp_transport", default=False)
_PROBE = ContextVar("upb_sync_ytdlp_probe", default=False)
_INSTALLED = False


class YoutubeNoFormat(Exception):
    """The pinned extractor or the fixed format choice finds no usable format."""


class YtdlpLock(Exception):
    def __init__(self, error=ErrorCode.SUBPROCESS_BLOCKED):
        self.error = error
        super().__init__(error.value)


def _audit(event, arguments):
    if event == "upb_sync_core.lock_probe":
        _PROBE.set(True)
    if not _ACTIVE.get():
        return
    if event in ("subprocess.Popen", "os.posix_spawn", "os.system", "os.fork", "os.forkpty") or event.startswith(
        "os.exec"
    ):
        raise YtdlpLock
    if event in ("socket.connect", "socket.getaddrinfo") and not _TRANSPORT.get():
        raise YtdlpLock


def _check_lock():
    global _INSTALLED
    if not _INSTALLED:
        sys.addaudithook(_audit)
        _INSTALLED = True
    token = _PROBE.set(False)
    try:
        sys.audit("upb_sync_core.lock_probe")
        if not _PROBE.get():
            raise YtdlpLock(ErrorCode.LOCK_MISSING)
    finally:
        _PROBE.reset(token)


@contextmanager
def active_lock():
    _check_lock()
    token = _ACTIVE.set(True)
    try:
        yield
    finally:
        _ACTIVE.reset(token)


class _Logger:
    def __init__(self, log):
        self.log = log

    def debug(self, *args, **kwargs):
        pass

    def info(self, *args, **kwargs):
        pass

    def warning(self, *args, **kwargs):
        self.log.event(level="warning", error=ErrorCode.LIBRARY_LOG, location="upb_sync_core.net.ytdlp:warning")

    def error(self, *args, **kwargs):
        self.log.event(level="error", error=ErrorCode.LIBRARY_LOG, location="upb_sync_core.net.ytdlp:error")


class PolicyRH(RequestHandler):
    _SUPPORTED_URL_SCHEMES = ("https",)
    _SUPPORTED_PROXY_SCHEMES = ()
    _SUPPORTED_FEATURES = ()

    def __init__(self, client, **kwargs):
        self.client = client
        self.y2 = False
        super().__init__(**kwargs)

    def _check_extensions(self, extensions):
        super()._check_extensions(extensions)
        # The cookie jar is explicitly neither read nor sent.
        for k in ("cookiejar", "timeout", "keep_header_casing"):
            extensions.pop(k, None)

    def _send(self, request):
        reply = None
        error = False
        token = _TRANSPORT.set(True)
        try:
            if request.data is not None and not isinstance(request.data, bytes):
                raise RequestError("body_invalid")
            reply = self.client.send(
                request.method,
                request.url,
                headers=self._get_headers(request),
                content=request.data,
                timeout=self._calculate_timeout(request),
            )
            while reply.status in (301, 302, 303, 307, 308):
                old = reply
                try:
                    reply = self.client.redirect(old)
                finally:
                    old.close()
                if not isinstance(reply, Reply):
                    reply = None
                    raise RequestError("redirect_abgelehnt")
            self.y2 |= reply.rule == "Y2"
            k = {k: v for k, v in reply.head.items() if k.lower() not in ("content-encoding", "content-length")}
            response = Response(io.BytesIO(reply.content(8 * 1024 * 1024)), reply.url, k, status=reply.status)
            if reply.status >= 400:
                raise HTTPError(response)
            return response
        except PolicyRejected, NetError, ResponseTooLarge, ReplyWithheld:
            error = True
        finally:
            if reply is not None:
                reply.close()
            _TRANSPORT.reset(token)
        if error:
            raise RequestError("policy_oder_netz") from None


# No free parameters: extraction only, never downloader/postprocessor/JS/plugins.
class UpbSyncYoutubeDL(YoutubeDL):
    def __init__(self, client, log):
        self._policy_client = client
        self._upb_sync_logger = _Logger(log)
        super().__init__(
            {
                "js_runtimes": {},
                "remote_components": [],
                "extractor_args": {"youtube": {"player_client": ["visionos"], "skip": ["hls", "dash"]}},
                "allowed_extractors": ["youtube"],
                "noplaylist": True,
                "cookiefile": None,
                "cookiesfrombrowser": None,
                "username": None,
                "password": None,
                "usenetrc": False,
                "mark_watched": False,
                "cachedir": False,
                "check_formats": False,
                "ffmpeg_location": "/nonexistent",
                "proxy": "",
                "format": "bv*[protocol=https][height<=720]+ba[protocol=https]/b[protocol=https][height<=720]/bv*[protocol=https][height<=1080]+ba[protocol=https]/b[protocol=https][height<=1080]",
                "postprocessors": [],
                "bidi_workaround": False,
                "logger": self._upb_sync_logger,
                "quiet": True,
                "noprogress": True,
                "socket_timeout": 60,
            }
        )
        tame_libraries(log)

    def build_request_director(self, handlers, preferences=None):
        director = RequestDirector(logger=self._upb_sync_logger)
        director.add_handler(
            PolicyRH(
                self._policy_client,
                logger=self._upb_sync_logger,
                headers=self.params["http_headers"].copy(),
                timeout=60,
                proxies={},
            )
        )
        return director

    @property
    def had_y2(self):
        return self._request_director.handlers["Policy"].y2

    def raise_no_formats(self, info, forced=False, *, msg=None):
        raise YoutubeNoFormat

    def extract_info(self, url, *args, **kwargs):
        with active_lock():
            try:
                return super().extract_info(url, *args, **kwargs)
            except DownloadError as exc:
                original = exc.exc_info[1] if exc.exc_info else None
                if isinstance(original, ExtractorError) and original.expected:
                    raise YoutubeNoFormat from None
                raise
