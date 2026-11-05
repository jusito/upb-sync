"""One named check per environment variable (plan calendar-sync §3b, D115, D116).

`validate-env` runs every check before any service starts; the services call the same functions for their own
values as a second line (exit 4). A check gets the whole environment, because some rules span variables (the
three `DAV_*` are only valid together), and returns `None` or a fixed English rule text. It never returns or
logs a value (D114). Defaults are those of the Compose expressions (§3a): a missing variable counts as its
Compose default, an empty one as empty.
"""

import ipaddress
import re
import unicodedata
from dataclasses import dataclass
from typing import Callable, Mapping

from upb_sync_core.net.rules import DOMAIN_GOOGLEVIDEO, HOSTS_EXACT
from upb_sync_core.secret.register import MIN_LENGTH

Check = Callable[[Mapping[str, str]], "str | None"]

DAV = ("DAV_SERVER", "DAV_USER", "DAV_PASSWORD")
# Hosts that can never be the DAV host (request-policy §2.7): every host of §2.1–§2.6 and these domains.
FORBIDDEN_DAV_DOMAINS = ("uni-paderborn.de", "upb.de", "youtube.com", "youtu.be", DOMAIN_GOOGLEVIDEO)
_NUMBER = re.compile(r"[1-9][0-9]*")
_DAV_USER = re.compile(r"[A-Za-z0-9._@-]{1,128}")
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def has_control(value: str) -> bool:
    """Unicode category Cc (includes U+0085) and the line and paragraph separators U+2028, U+2029."""
    return any(unicodedata.category(c) == "Cc" or c in "  " for c in value)


def _secret_rule(value: str) -> str | None:
    if not value:
        return "must not be empty"
    if has_control(value):
        return "must not contain control characters"
    if len(value.encode("utf-8")) < MIN_LENGTH:
        return f"must be at least {MIN_LENGTH} bytes long"
    return None


def imt_user(env):
    return _secret_rule(env.get("IMT_USER", ""))


def imt_pass(env):
    return _secret_rule(env.get("IMT_PASS", ""))


def sync_source(env):
    return None if env.get("SYNC_SOURCE", "") in ("", "panda", "paul", "uni-web") else \
        "must be empty, panda, paul or uni-web"


def panda_course(env):
    course = env.get("PANDA_COURSE", "")
    if not course:
        return None
    if _NUMBER.fullmatch(course) is None:
        return "must be empty or a positive number"
    if env.get("SYNC_SOURCE", "") != "panda":
        return "is only allowed with SYNC_SOURCE=panda"
    return None


def sync_dry_run(env):
    return None if env.get("SYNC_DRY_RUN", "false") in ("true", "false") else "must be true or false"


def video_max_mib(env):
    return None if _NUMBER.fullmatch(env.get("VIDEO_MAX_MIB", "2048")) else "must be a positive number"


def video_preset(env):
    return None if env.get("VIDEO_PRESET", "") in ("", "veryslow", "medium") else "must be veryslow or medium"


def video_threads(env):
    return None if env.get("VIDEO_THREADS", "") in ("", "auto", "1") else "must be auto or 1"


def _id(name):
    def check(env):
        value = env.get(name, "1000")
        if _NUMBER.fullmatch(value) is None or int(value) > 4294967294:
            return "must be a number from 1 to 4294967294"
        return None
    check.__name__ = name.lower()
    return check


def _renamed(name, new):
    def check(env):  # D77: recognized, never used; ends with D88
        return f"is no longer read; use {new}" if env.get(name) else None
    check.__name__ = name.lower()
    return check


@dataclass(frozen=True)
class DavServer:
    """`DAV_SERVER` after the rules of plan calendar-sync §3: origin and start path with a final `/`."""

    host: str
    port: int
    path: str

    @property
    def origin(self) -> str:
        return f"https://{self.host}" + ("" if self.port == 443 else f":{self.port}")

    @property
    def url(self) -> str:
        return self.origin + self.path


def _dns_name(host: str) -> bool:
    if not host or len(host) > 253 or host == "localhost" or host.endswith(".localhost"):
        return False
    labels = host.split(".")
    if not all(_LABEL.fullmatch(label) for label in labels) or labels[-1].isdigit():
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def dav_forbidden_host(host: str) -> bool:
    return host in HOSTS_EXACT or any(host == d or host.endswith("." + d) for d in FORBIDDEN_DAV_DOMAINS)


def parse_dav_server(value: str) -> DavServer:
    """Raises ValueError (without the value) unless `value` follows the rules; never resolves the name."""
    match = re.fullmatch(r"https://([^/?#@\s]+?)(?::([0-9]{1,5}))?(/[^?#\s]*)?", value)
    if match is None:
        raise ValueError("form")
    host, port, path = match[1].lower(), int(match[2]) if match[2] else 443, match[3] or "/"
    if not _dns_name(host) or not 1 <= port <= 65535 or (match[2] or "").startswith("0"):
        raise ValueError("host")
    if dav_forbidden_host(host):
        raise ValueError("forbidden")
    if not path.endswith("/"):
        path += "/"
    segments = path.split("/")[1:-1]
    if any(s in ("", ".", "..") for s in segments) or "%" in path or has_control(path):
        raise ValueError("path")
    return DavServer(host, port, path)


def calendar_disabled(env) -> bool:
    """D115: all three `DAV_*` without a value (empty and missing are the same under `${VAR:-}`)."""
    return not any(env.get(name, "") for name in DAV)


def _dav_missing(env, name):
    return None if env.get(name, "") else "must be set when another DAV_* variable is set"


def dav_server(env):
    if calendar_disabled(env):
        return None
    if not env.get("DAV_SERVER", ""):
        return _dav_missing(env, "DAV_SERVER")
    try:
        parse_dav_server(env["DAV_SERVER"])
    except ValueError as invalid:
        if invalid.args == ("forbidden",):
            return "must not name a host of PANDA, PAUL, the university web or YouTube"
        return "must be https://<dns-name>[:<port>][/<path>/] without credentials, query or fragment"
    return None


def dav_user(env):
    if calendar_disabled(env):
        return None
    value = env.get("DAV_USER", "")
    if not value:
        return _dav_missing(env, "DAV_USER")
    return None if _DAV_USER.fullmatch(value) else "must be 1 to 128 characters from A-Z a-z 0-9 . _ @ -"


def dav_password(env):
    if calendar_disabled(env):
        return None
    if not env.get("DAV_PASSWORD", ""):
        return _dav_missing(env, "DAV_PASSWORD")
    return _secret_rule(env["DAV_PASSWORD"])


CHECKS: dict[str, Check] = {
    "IMT_USER": imt_user,
    "IMT_PASS": imt_pass,
    "SYNC_SOURCE": sync_source,
    "PANDA_COURSE": panda_course,
    "SYNC_DRY_RUN": sync_dry_run,
    "VIDEO_MAX_MIB": video_max_mib,
    "VIDEO_PRESET": video_preset,
    "VIDEO_THREADS": video_threads,
    "SYNC_UID": _id("SYNC_UID"),
    "SYNC_GID": _id("SYNC_GID"),
    "PANDA_QUELLE": _renamed("PANDA_QUELLE", "SYNC_SOURCE"),
    "PANDA_KURS": _renamed("PANDA_KURS", "PANDA_COURSE"),
    "DAV_SERVER": dav_server,
    "DAV_USER": dav_user,
    "DAV_PASSWORD": dav_password,
}


def failures(env, names) -> list[tuple[str, str]]:
    """The services' second line: (variable, rule) for every failed check among `names`."""
    return [(name, rule) for name in names if (rule := CHECKS[name](env)) is not None]
