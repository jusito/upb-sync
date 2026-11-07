"""ViMP V1 → V2, source choice from embed data; every further URL through the policy."""

import html
import json
import re
from urllib.parse import parse_qsl, urljoin, urlsplit
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.secret.register import SecretTooShort
from upb_sync_core.media.download import MediaError
from upb_sync_core.net.context import Origin
from upb_sync_core.net.rules import HOST_VIMP


def _register(url, register):
    u = urlsplit(url)
    vimp = u.scheme == "https" and u.netloc.lower() in (HOST_VIMP, HOST_VIMP + ":443")
    medium = re.fullmatch(r"/getMedium/[^/]+\.mp4", u.path) is not None
    step = "vimp_reg_media_key"
    defective = False
    try:
        if u.path.startswith("/getMedium/"):
            key = u.path.rsplit("/", 1)[-1].removesuffix(".mp4")
            if not key:
                raise SecretTooShort
            register.remember(key)
        for name, val in parse_qsl(u.query, keep_blank_values=True):
            # Exempt the format by field role, other metadata only at the matching endpoint.
            if vimp and (
                (medium and name == "format")
                or (u.path == "/media/playercomm" and (
                    (name, val) in (("action", "mediaview"), ("context", "embeded"))
                    or (name == "id" and re.fullmatch(r"[0-9]+", val))
                ))
            ):
                continue
            step = "vimp_reg_token" if name in ("key", "token") else "vimp_reg_query"
            if name in ("key", "token") and not val:
                raise SecretTooShort
            if val:
                register.remember(val)
    except SecretTooShort:
        defective = True
    if defective:
        raise MediaError(ErrorCode.VIMP_STRUCTURE, step=step)


def _ids(link):
    """A ViMP video in a section text has no cmid (plan moodle-coverage §6.1)."""
    return [i for i in (link.course, link.cmid) if i is not None]


def prepare(link, environment):
    environment.log.event(step="vimp_embed", ids=_ids(link))
    with environment.client.send("GET", link.url, course=link.course) as a:
        if a.status != 200:
            raise MediaError(ErrorCode.VIMP_STRUCTURE, step="vimp_embed_status")
        text = a.content(2 * 1024 * 1024).decode("utf-8", "replace")
    step = "vimp_sources"
    defective = False
    try:
        match = re.search(r'["\']?sources["\']?\s*:\s*(\[)', text)
        if not match:
            raise ValueError
        sources, _ = json.JSONDecoder().raw_decode(text[match.start(1) :])
        step = "vimp_registration"
        # Register all source keys/tokens before anything derived from them could be persisted.
        for source in sources:
            source["src"] = urljoin(link.url, html.unescape(source["src"]))
            _register(source["src"], environment.register)

        def height(source):
            if isinstance(source.get("height"), int):
                return source["height"]
            label = source.get("label", "")
            if label.upper() == "FHD":
                return 1080
            m = re.fullmatch(r"([0-9]+)p?", label)
            return int(m[1]) if m else None

        step = "vimp_source_choice"
        smaller = [s for s in sources if height(s) is not None and height(s) <= 720]
        fallback = [s for s in sources if height(s) is not None and height(s) <= 1080]
        if smaller:
            source = max(smaller, key=height)
        elif fallback:
            source = min(fallback, key=height)
        else:
            # An unknown default label stays admissible as before; ffmpeg enforces the target limit.
            source = next(s for s in sources if s.get("selected") is True)
        v3 = source["src"]
        step = "vimp_media_path"
        if not re.fullmatch(r"/getMedium/[^/]+\.mp4", urlsplit(v3).path):
            raise ValueError
        step = "vimp_playercomm"
        m = re.search(r'jQuery\.get\(\s*(["\'])(.*?)\1', text, re.S)
        if not m:
            raise ValueError
        v2 = urljoin(link.url, html.unescape(m[2].replace("\\/", "/")))
        _register(v2, environment.register)
        step = "vimp_duration"
        m = re.search(r'videoDuration["\']?\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)', text)
        if not m:
            raise ValueError
        duration = float(m[1])
    except ValueError, TypeError, KeyError, StopIteration, SecretTooShort:
        defective = True
    if defective:  # no chained parser exception with reply text/source values
        raise MediaError(ErrorCode.VIMP_STRUCTURE, step=step)
    environment.context.remember_link(v2, Origin("V1", link.course))
    environment.context.remember_link(v3, Origin("V1", link.course))
    environment.log.event(step="vimp_playercomm_fetch", ids=_ids(link))
    with environment.client.send("GET", v2, course=link.course) as a:
        if a.status != 200:
            raise MediaError(ErrorCode.VIMP_STRUCTURE, step="vimp_playercomm_status")
    return v3, duration
