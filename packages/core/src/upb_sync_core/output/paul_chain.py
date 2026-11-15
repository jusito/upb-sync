"""Value-free facts of the PAUL handover C1 → C2 for the log field `chain` (plan paul-c2-denied, D550).

The client keeps per reply only names from fixed lists, attribute names, deletion flags, the HTTP version class and
the connection object (for an identity comparison); never a cookie value, a raw cookie name or a header value.
"""

import time
from dataclasses import dataclass
from http.cookiejar import http2time

NAMES = ("cnsc", "idsrv", "idsrv.session")  # observed cookie names (capture paul_fresh_login_2026-11-10)
_ANTIFORGERY = "Antiforgery"  # prefix of `Antiforgery.Datenlotsen.IdentityServer_<suffix>`
NAME_CLASSES = frozenset((*NAMES, "antiforgery"))
ATTRIBUTES = frozenset(("path", "domain", "expires", "max-age", "httponly", "secure", "samesite"))
HTTP = {"HTTP/1.0": "http/1.0", "HTTP/1.1": "http/1.1", "HTTP/2": "http/2", "HTTP/3": "http/3"}
GAPS = (("below_10ms", 0.01), ("below_100ms", 0.1), ("below_500ms", 0.5), ("below_1s", 1.0), ("below_2s", 2.0),
        ("below_5s", 5.0))
REUSE = frozenset(("yes", "no", "unknown"))
KEYS = ("c1_http", "c2_http", "c1_set_cookies", "c1_cookies", "cnsc_stored", "cnsc_deletion", "c2_cookies",
        "c2_other_cookies", "connection_reused", "gap", "a3_idsrv")
A3_IDSRV = frozenset(("persistent", "session", "deletion", "none", "unknown"))
ENTRIES = 20  # at most so many `c1_cookies` entries; `c1_set_cookies` still counts all lines
_MAXIMUM = 999


@dataclass(frozen=True)
class ReplyFacts:
    set_cookies: tuple  # one entry per Set-Cookie line: {"name", "attributes", "deletion"}
    stored: tuple  # name classes in the client's jar for the host after this reply
    sent: tuple  # name classes of the cookies sent with this request
    http: str  # class of the HTTP version
    stream: object = None  # connection object of the transport, only compared by identity


def name_class(name: str) -> str:
    name = name.strip()
    if name in NAMES:
        return name
    return "antiforgery" if name.startswith(_ANTIFORGERY) else "other"


def _deletion(value: str, attributes: dict, now: float) -> bool:
    """RFC 6265 §5.3: Max-Age wins over Expires; an empty value counts as a deletion as in the client."""
    if not value.strip():
        return True
    if "max-age" in attributes:
        try:
            return int(attributes["max-age"].strip()) <= 0
        except ValueError:
            pass
    expires = http2time(attributes["expires"].strip()) if "expires" in attributes else None
    return expires is not None and expires < now


def set_cookie_facts(lines, now: float | None = None) -> tuple:
    now = time.time() if now is None else now
    result = []
    for line in lines:
        pair, *rest = line.split(";")
        name, _, value = pair.partition("=")
        attributes = {}
        for part in rest:
            key, _, val = part.partition("=")
            key = key.strip().lower()
            if key:
                attributes.setdefault(key, val)
        result.append({"name": name_class(name),
                       "attributes": sorted({k if k in ATTRIBUTES else "other" for k in attributes}),
                       "deletion": _deletion(value, attributes, now)})
    return tuple(result)


def http_class(version) -> str:
    if version is None:
        return "none"
    if isinstance(version, bytes):
        try:
            version = version.decode("ascii")
        except UnicodeDecodeError:
            return "other"
    return HTTP.get(version, "other") if isinstance(version, str) else "other"


def gap_class(seconds: float) -> str:
    return next((name for name, limit in GAPS if seconds < limit), "larger")


def _a3_idsrv(a3: ReplyFacts | None) -> str:
    """D554: `persistent` when A3 sets `idsrv` with Expires or Max-Age („Stay logged in“), `session` without."""
    if a3 is None:
        return "unknown"
    lines = [f for f in a3.set_cookies if f["name"] == "idsrv"]
    if not lines:
        return "none"
    if all(f["deletion"] for f in lines):
        return "deletion"
    lasting = any(not f["deletion"] and {"expires", "max-age"} & set(f["attributes"]) for f in lines)
    return "persistent" if lasting else "session"


def chain(c1: ReplyFacts | None, c2: ReplyFacts | None, *, gap: float, a3: ReplyFacts | None = None) -> dict:
    """C1 and the first C2 of a PAUL login; `gap`: seconds from the end of C1 to the sending of C2; `a3`: the login."""
    set_cookies = c1.set_cookies if c1 else ()
    sent = c2.sent if c2 else ()
    if c1 is None or c2 is None or c1.stream is None or c2.stream is None:
        reused = "unknown"
    else:
        reused = "yes" if c1.stream is c2.stream else "no"
    return {
        "c1_http": c1.http if c1 else "none",
        "c2_http": c2.http if c2 else "none",
        "c1_set_cookies": min(len(set_cookies), _MAXIMUM),
        "c1_cookies": [{"name": f["name"], "attributes": list(f["attributes"]), "deletion": f["deletion"]}
                       for f in set_cookies[:ENTRIES]],
        "cnsc_stored": "cnsc" in (c1.stored if c1 else ()),
        "cnsc_deletion": any(f["name"] == "cnsc" and f["deletion"] for f in set_cookies),
        "c2_cookies": sorted({n for n in sent if n in NAME_CLASSES}),
        "c2_other_cookies": min(sum(n not in NAME_CLASSES for n in sent), _MAXIMUM),
        "connection_reused": reused,
        "gap": gap_class(gap),
        "a3_idsrv": _a3_idsrv(a3),
    }


def _names(value, allowed) -> bool:
    return (isinstance(value, list) and all(isinstance(v, str) and v in allowed for v in value)
            and value == sorted(set(value)))


def _count(value) -> bool:
    return type(value) is int and 0 <= value <= _MAXIMUM


def _entry(value) -> bool:
    return (isinstance(value, dict) and tuple(value) == ("name", "attributes", "deletion")
            and isinstance(value["name"], str) and value["name"] in NAME_CLASSES | {"other"}
            and _names(value["attributes"], ATTRIBUTES | {"other"}) and type(value["deletion"]) is bool)


def valid(value) -> bool:
    """Log checker of `chain`: exactly the keys, every value from its fixed list, a bool or a count 0–999."""
    if not isinstance(value, dict) or tuple(value) != KEYS:
        return False
    http = {*HTTP.values(), "other", "none"}
    return (all(isinstance(value[k], str) and value[k] in http for k in ("c1_http", "c2_http"))
            and _count(value["c1_set_cookies"]) and _count(value["c2_other_cookies"])
            and isinstance(value["c1_cookies"], list) and len(value["c1_cookies"]) <= ENTRIES
            and all(_entry(e) for e in value["c1_cookies"])
            and type(value["cnsc_stored"]) is bool and type(value["cnsc_deletion"]) is bool
            and _names(value["c2_cookies"], NAME_CLASSES)
            and isinstance(value["connection_reused"], str) and value["connection_reused"] in REUSE
            and isinstance(value["gap"], str) and value["gap"] in {name for name, _ in GAPS} | {"larger"}
            and isinstance(value["a3_idsrv"], str) and value["a3_idsrv"] in A3_IDSRV)
