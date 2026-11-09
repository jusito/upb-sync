"""One named check per environment variable (plan calendar-sync §3b, D115, D116).

`validate-env` runs every check before any service starts; the services call the same functions for their own
values as a second line (exit 4). A check gets the whole environment, because some rules span variables (the
three `DAV_*` are only valid together), and returns `None` or a fixed English rule text. It never returns or
logs a value (D114). Defaults are those of the Compose expressions (§3a): a missing variable counts as its
Compose default (`DEFAULTS`, the one table for checks and service readers, plan operator-config §4), an empty one
as empty.
"""

import base64
import binascii
import ipaddress
import re
import unicodedata
from dataclasses import dataclass
from typing import Callable, Mapping

from upb_sync_core import schedule as cron
from upb_sync_core.net.rules import DOMAIN_GOOGLEVIDEO, HOSTS_EXACT
from upb_sync_core.secret.register import MIN_LENGTH

Check = Callable[[Mapping[str, str]], "str | None"]

DAV = ("DAV_SERVER", "DAV_USER", "DAV_PASSWORD")
# The optional VPN for ViMP (plan vpn §4, D434): both empty, or the .p12 as Base64 and its import password.
VPN = ("VPN_CERTIFICATE", "VPN_CERTIFICATE_PASSWORD")
# The value Compose passes when the .env has no entry (`${NAME:-default}`); tests/test_template_env.py keeps
# template.env, Compose and this table equal (plan operator-config §4, D173).
DEFAULTS = {
    "IMT_USER": "", "IMT_PASS": "", "SYNC_SOURCE": "", "PANDA_COURSE": "", "SYNC_SEMESTERS": "1",
    "SYNC_EXTRA_COURSES": "", "SYNC_FACULTIES": "non-kw", "SYNC_SCHEDULE": "0 3 * * *", "VIDEO_PRESET": "veryslow", "VIDEO_THREADS": "auto", "SYNC_UID": "1000",
    "SYNC_GID": "1000", "DAV_SERVER": "", "DAV_USER": "", "DAV_PASSWORD": "", "SYNCTHING_DEVICES": "",
    "VPN_CERTIFICATE": "", "VPN_CERTIFICATE_PASSWORD": "",
}
# Hosts that can never be the DAV host (request-policy §2.7): every host of §2.1–§2.6 and these domains.
FORBIDDEN_DAV_DOMAINS = ("uni-paderborn.de", "upb.de", "youtube.com", "youtu.be", DOMAIN_GOOGLEVIDEO)
_NUMBER = re.compile(r"[1-9][0-9]*")
_DAV_USER = re.compile(r"[A-Za-z0-9._@-]{1,128}")
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_SEMESTERS = re.compile(r"[1-9][0-9]?", re.ASCII)
_EXTRA_COURSES = re.compile(r"[1-9][0-9]{0,17}(?:,[1-9][0-9]{0,17}){0,49}", re.ASCII)
_FACULTIES = re.compile(r"(?:non-kw|kw)(?:,(?:non-kw|kw))?")
_DEVICE_ID = re.compile(r"[A-Z2-7]{7}(?:-[A-Z2-7]{7}){7}")
_DEVICE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")
_BASE32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
MAX_DEVICES = 20
_BASE64 = re.compile(r"(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?", re.ASCII)
MAX_CERTIFICATE_BYTES = 65536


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
    return _secret_rule(env.get("IMT_USER", DEFAULTS["IMT_USER"]))


def imt_pass(env):
    return _secret_rule(env.get("IMT_PASS", DEFAULTS["IMT_PASS"]))


def sync_source(env):
    return None if env.get("SYNC_SOURCE", DEFAULTS["SYNC_SOURCE"]) in ("", "panda", "paul", "uni-web") else \
        "must be empty, panda, paul or uni-web"


def panda_course(env):
    course = env.get("PANDA_COURSE", DEFAULTS["PANDA_COURSE"])
    if not course:
        return None
    if _NUMBER.fullmatch(course) is None:
        return "must be empty or a positive number"
    if env.get("SYNC_SOURCE", DEFAULTS["SYNC_SOURCE"]) != "panda":
        return "is only allowed with SYNC_SOURCE=panda"
    return None


def sync_semesters(env):
    return None if _SEMESTERS.fullmatch(env.get("SYNC_SEMESTERS", DEFAULTS["SYNC_SEMESTERS"])) else "must be a number from 1 to 99"


def sync_extra_courses(env):
    value = env.get("SYNC_EXTRA_COURSES", DEFAULTS["SYNC_EXTRA_COURSES"])
    if value and (_EXTRA_COURSES.fullmatch(value) is None or len(set(value.split(","))) != value.count(",") + 1):
        return "must be empty or up to 50 different positive course IDs separated by commas"
    return None


def course_selection(env) -> tuple[int, frozenset[int]]:
    """The checked semester window and extra courses (plan operator-config §3.1); ValueError without a value."""
    if sync_semesters(env) is not None or sync_extra_courses(env) is not None:
        raise ValueError
    extra = env.get("SYNC_EXTRA_COURSES", DEFAULTS["SYNC_EXTRA_COURSES"])
    return int(env.get("SYNC_SEMESTERS", DEFAULTS["SYNC_SEMESTERS"])), frozenset(int(i) for i in extra.split(",") if i)


def sync_faculties(env):
    """Plan calendar-tweaks §5.1 (D342, D349): non-kw, kw or both, comma-separated, each at most once."""
    value = env.get("SYNC_FACULTIES", DEFAULTS["SYNC_FACULTIES"])
    if value and (_FACULTIES.fullmatch(value) is None or len(set(value.split(","))) != value.count(",") + 1):
        return "must be non-kw, kw or both, comma-separated"
    return None


def faculties(env) -> frozenset[str]:
    """The checked faculties of the deadline rules; empty counts as the default; ValueError without a value."""
    if sync_faculties(env) is not None:
        raise ValueError
    return frozenset((env.get("SYNC_FACULTIES") or DEFAULTS["SYNC_FACULTIES"]).split(","))


def _luhn32(block: str) -> str:
    """The check character of a block of 13 (Luhn mod 32 as `luhn32` in Syncthing's lib/protocol/luhn.go)."""
    total = 0
    for position, character in enumerate(block):
        addend = _BASE32.index(character) * (2 if position % 2 else 1)
        total += addend // 32 + addend % 32
    return _BASE32[-total % 32]


def _device_id(value: str) -> bool:
    """The display form of a Syncthing device ID with its four check characters (plan device-sync §5.1)."""
    if _DEVICE_ID.fullmatch(value) is None:
        return False
    raw = value.replace("-", "")
    return all(_luhn32(raw[i:i + 13]) == raw[i + 13] for i in range(0, 56, 14))


def syncthing_devices_list(env) -> list[tuple[str | None, str]]:
    """The checked (name or None, device ID) pairs of `SYNCTHING_DEVICES` in their order (D394); ValueError
    without a value."""
    value = env.get("SYNCTHING_DEVICES", DEFAULTS["SYNCTHING_DEVICES"])
    if not value:
        return []
    pairs = []
    for entry in value.split(","):
        name, _, device = entry.rpartition("=") if "=" in entry else (None, "", entry)
        if name is not None and _DEVICE_NAME.fullmatch(name) is None or not _device_id(device):
            raise ValueError
        pairs.append((name, device))
    names = [name for name, _ in pairs if name is not None]
    if len(pairs) > MAX_DEVICES or len({d for _, d in pairs}) != len(pairs) or len(set(names)) != len(names):
        raise ValueError
    return pairs


def syncthing_devices(env):
    try:
        syncthing_devices_list(env)
    except ValueError:
        return "must be empty or up to 20 different device IDs (name=ID allowed), separated by commas"
    return None


def _schedule_text(env) -> str:
    """Empty counts as missing (plan scheduler §3.2): the default, daily 03:00 Europe/Berlin (D190)."""
    return env.get("SYNC_SCHEDULE") or DEFAULTS["SYNC_SCHEDULE"]


def sync_schedule(env):
    try:
        cron.parse(_schedule_text(env))
    except cron.ScheduleInvalid as invalid:
        return invalid.rule
    return None


def schedule(env) -> cron.Schedule:
    """The checked schedule of the scheduler; `ScheduleInvalid` with the rule, never the value."""
    return cron.parse(_schedule_text(env))


def video_preset(env):
    return None if env.get("VIDEO_PRESET", DEFAULTS["VIDEO_PRESET"]) in ("", "veryslow", "medium") else "must be veryslow or medium"


def video_threads(env):
    return None if env.get("VIDEO_THREADS", DEFAULTS["VIDEO_THREADS"]) in ("", "auto", "1") else "must be auto or 1"


def _id(name):
    def check(env):
        value = env.get(name, DEFAULTS[name])
        if _NUMBER.fullmatch(value) is None or int(value) > 4294967294:
            return "must be a number from 1 to 4294967294"
        return None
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
    return not any(env.get(name, DEFAULTS[name]) for name in DAV)


def _dav_missing(env, name):
    return None if env.get(name, DEFAULTS[name]) else "must be set when another DAV_* variable is set"


def dav_server(env):
    if calendar_disabled(env):
        return None
    if not env.get("DAV_SERVER", DEFAULTS["DAV_SERVER"]):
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
    value = env.get("DAV_USER", DEFAULTS["DAV_USER"])
    if not value:
        return _dav_missing(env, "DAV_USER")
    return None if _DAV_USER.fullmatch(value) else "must be 1 to 128 characters from A-Z a-z 0-9 . _ @ -"


def dav_password(env):
    if calendar_disabled(env):
        return None
    if not env.get("DAV_PASSWORD", DEFAULTS["DAV_PASSWORD"]):
        return _dav_missing(env, "DAV_PASSWORD")
    return _secret_rule(env["DAV_PASSWORD"])


def _vpn_missing(env, name):
    """D434: both VPN values empty is valid (VPN not set up); one of them set needs the other."""
    if env.get(name, DEFAULTS[name]) or not any(env.get(n, DEFAULTS[n]) for n in VPN):
        return None
    return "must be set when another VPN_* variable is set"


def vpn_certificate(env):
    """The .p12 as one line of standard Base64; decoded 1 to 65536 bytes, starting like a DER sequence (0x30)."""
    value = env.get("VPN_CERTIFICATE", DEFAULTS["VPN_CERTIFICATE"])
    if not value:
        return _vpn_missing(env, "VPN_CERTIFICATE")
    try:
        raw = base64.b64decode(value, validate=True) if _BASE64.fullmatch(value) else b""
    except binascii.Error:
        raw = b""
    if not 1 <= len(raw) <= MAX_CERTIFICATE_BYTES or raw[0] != 0x30:
        return "must be the network certificate (.p12) as one line of standard Base64, 1 to 65536 bytes"
    return None


def vpn_certificate_password(env):
    value = env.get("VPN_CERTIFICATE_PASSWORD", DEFAULTS["VPN_CERTIFICATE_PASSWORD"])
    if not value:
        return _vpn_missing(env, "VPN_CERTIFICATE_PASSWORD")
    return _secret_rule(value)


CHECKS: dict[str, Check] = {
    "IMT_USER": imt_user,
    "IMT_PASS": imt_pass,
    "SYNC_SOURCE": sync_source,
    "PANDA_COURSE": panda_course,
    "SYNC_SEMESTERS": sync_semesters,
    "SYNC_EXTRA_COURSES": sync_extra_courses,
    "SYNC_FACULTIES": sync_faculties,
    "SYNC_SCHEDULE": sync_schedule,
    "VIDEO_PRESET": video_preset,
    "VIDEO_THREADS": video_threads,
    "SYNC_UID": _id("SYNC_UID"),
    "SYNC_GID": _id("SYNC_GID"),
    "DAV_SERVER": dav_server,
    "DAV_USER": dav_user,
    "DAV_PASSWORD": dav_password,
    "SYNCTHING_DEVICES": syncthing_devices,
    "VPN_CERTIFICATE": vpn_certificate,
    "VPN_CERTIFICATE_PASSWORD": vpn_certificate_password,
}


def failures(env, names) -> list[tuple[str, str]]:
    """The services' second line: (variable, rule) for every failed check among `names`."""
    return [(name, rule) for name in names if (rule := CHECKS[name](env)) is not None]
