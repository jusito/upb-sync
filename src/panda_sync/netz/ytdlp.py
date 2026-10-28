"""Einziger yt-dlp-Import und Request-Director; Audit ist ergänzender Schutz (AP E §2.5)."""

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

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import zaehme_bibliotheken
from panda_sync.netz.antwort import Antwort, AntwortZuGross, AntwortZurueckgehalten, NetzFehler
from panda_sync.netz.client import PolicyAbgelehnt

_AKTIV = ContextVar("panda_ytdlp_aktiv", default=False)
_TRANSPORT = ContextVar("panda_ytdlp_transport", default=False)
_PROBE = ContextVar("panda_ytdlp_probe", default=False)
_INSTALLIERT = False


class YoutubeKeinFormat(Exception):
    """Der gepinnte Extraktor oder die feste Formatwahl findet kein verwendbares Format."""


class YtdlpSperre(Exception):
    def __init__(self, fehler=Fehler.UNTERPROZESS_GESPERRT):
        self.fehler = fehler
        super().__init__(fehler.value)


def _audit(ereignis, argumente):
    if ereignis == "panda_sync.sperre_probe":
        _PROBE.set(True)
    if not _AKTIV.get():
        return
    if ereignis in ("subprocess.Popen", "os.posix_spawn", "os.system", "os.fork", "os.forkpty") or ereignis.startswith(
        "os.exec"
    ):
        raise YtdlpSperre
    if ereignis in ("socket.connect", "socket.getaddrinfo") and not _TRANSPORT.get():
        raise YtdlpSperre


def _pruefe_sperre():
    global _INSTALLIERT
    if not _INSTALLIERT:
        sys.addaudithook(_audit)
        _INSTALLIERT = True
    token = _PROBE.set(False)
    try:
        sys.audit("panda_sync.sperre_probe")
        if not _PROBE.get():
            raise YtdlpSperre(Fehler.SPERRE_FEHLT)
    finally:
        _PROBE.reset(token)


@contextmanager
def aktive_sperre():
    _pruefe_sperre()
    token = _AKTIV.set(True)
    try:
        yield
    finally:
        _AKTIV.reset(token)


class _Logger:
    def __init__(self, log):
        self.log = log

    def debug(self, *args, **kwargs):
        pass

    def info(self, *args, **kwargs):
        pass

    def warning(self, *args, **kwargs):
        self.log.ereignis(stufe="warnung", fehler=Fehler.BIBLIOTHEK_LOG, ort="panda_sync.netz.ytdlp:warning")

    def error(self, *args, **kwargs):
        self.log.ereignis(stufe="fehler", fehler=Fehler.BIBLIOTHEK_LOG, ort="panda_sync.netz.ytdlp:error")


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
        # Das Cookie-Jar wird ausdrücklich nicht gelesen oder gesendet.
        for k in ("cookiejar", "timeout", "keep_header_casing"):
            extensions.pop(k, None)

    def _send(self, request):
        antwort = None
        fehler = False
        token = _TRANSPORT.set(True)
        try:
            if request.data is not None and not isinstance(request.data, bytes):
                raise RequestError("body_ungueltig")
            antwort = self.client.senden(
                request.method,
                request.url,
                headers=self._get_headers(request),
                content=request.data,
                timeout=self._calculate_timeout(request),
            )
            while antwort.status in (301, 302, 303, 307, 308):
                alt = antwort
                try:
                    antwort = self.client.redirect(alt)
                finally:
                    alt.close()
                if not isinstance(antwort, Antwort):
                    antwort = None
                    raise RequestError("redirect_abgelehnt")
            self.y2 |= antwort.regel == "Y2"
            k = {k: v for k, v in antwort.kopf.items() if k.lower() not in ("content-encoding", "content-length")}
            response = Response(io.BytesIO(antwort.inhalt(8 * 1024 * 1024)), antwort.url, k, status=antwort.status)
            if antwort.status >= 400:
                raise HTTPError(response)
            return response
        except PolicyAbgelehnt, NetzFehler, AntwortZuGross, AntwortZurueckgehalten:
            fehler = True
        finally:
            if antwort is not None:
                antwort.close()
            _TRANSPORT.reset(token)
        if fehler:
            raise RequestError("policy_oder_netz") from None


# Keine freien Parameter: nur Extraktion, niemals Downloader/Postprozessor/JS/Plugins.
class PandaYoutubeDL(YoutubeDL):
    def __init__(self, client, log):
        self._policy_client = client
        self._panda_logger = _Logger(log)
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
                "logger": self._panda_logger,
                "quiet": True,
                "noprogress": True,
                "socket_timeout": 60,
            }
        )
        zaehme_bibliotheken(log)

    def build_request_director(self, handlers, preferences=None):
        director = RequestDirector(logger=self._panda_logger)
        director.add_handler(
            PolicyRH(
                self._policy_client,
                logger=self._panda_logger,
                headers=self.params["http_headers"].copy(),
                timeout=60,
                proxies={},
            )
        )
        return director

    @property
    def hatte_y2(self):
        return self._request_director.handlers["Policy"].y2

    def raise_no_formats(self, info, forced=False, *, msg=None):
        raise YoutubeKeinFormat

    def extract_info(self, url, *args, **kwargs):
        with aktive_sperre():
            try:
                return super().extract_info(url, *args, **kwargs)
            except DownloadError as exc:
                original = exc.exc_info[1] if exc.exc_info else None
                if isinstance(original, ExtractorError) and original.expected:
                    raise YoutubeKeinFormat from None
                raise
