"""Run state against which the policy evaluates its conditions (plan §2.2).

The context holds only facts supplied by the adapters (role, A1, preferences,
origin of links, PAUL session, yt-dlp call) and what the client has sent.
It computes the P6 lock condition (policy §3.2), starts yt-dlp calls
and consumes client-bound Y3 redirect proofs against the actual request.
"""

import itertools
import re
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import parse_qs, urlsplit
from weakref import WeakKeyDictionary

import httpx

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net import rules


class Role(StrEnum):
    STUDENT = "student"
    TEACHING = "teaching"
    UNCLEAR = "unclear"


@dataclass(frozen=True)
class Origin:
    """The reply in which a link appeared."""

    rule: str | None = None
    course: int | None = None
    call: int | None = None
    video: str | None = None


@dataclass(frozen=True)
class Provenance:
    """Redirect: `rule` of the reply, `kind` location|refresh|js, `chain` = start rule."""

    rule: str
    kind: str
    chain: str
    hop: int


@dataclass(frozen=True)
class Call:
    id: int
    video: str
    course: int
    start_url: str


@dataclass(frozen=True, repr=False)
class _Y3Redirect:
    """Only for the next unchanged Y3 request in the issuing client."""

    client: object
    call: Call
    source: object
    destination: str
    provenance: Provenance
    headers: tuple[tuple[str, str], ...]


class YtDlpRejected(Exception):
    """Starting a yt-dlp call is not allowed. Carries no text."""


_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_PANDA_RULES = frozenset(f"P{i}" for i in range(1, 14)) - rules.NO_ORIGIN_RULES  # origins for `start_ytdlp`


def normalize(url: str) -> str:
    """Form in which the request is sent: `:443` is dropped, a fragment is never sent."""
    return str(httpx.URL(url).copy_with(fragment=None))


# Plan moodle-coverage §6.2 (D231): embeds without cookies; never requested, only the video ID counts
_HOSTS_NOCOOKIE = ("www.youtube-nocookie.com", "youtube-nocookie.com")


def watch_url(video: str) -> str:
    """The only start address of `yt-dlp` for a video, whatever form its link had."""
    return f"https://www.youtube.com/watch?v={video}"


def video_id(url: str) -> str | None:
    """Video ID of a single-video link (`watch?v=`, `/embed/<id>`, `youtu.be/<id>`, `/shorts/<id>`, and
    `/embed/<id>` on `youtube-nocookie.com`)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or host not in (*rules.HOSTS_YOUTUBE, *_HOSTS_NOCOOKIE):
        return None
    if host in _HOSTS_NOCOOKIE:
        candidate = parts.path.removeprefix("/embed/") if parts.path.startswith("/embed/") else ""
    elif host == "youtu.be":
        candidate = parts.path.removeprefix("/")
    elif parts.path.startswith("/shorts/"):
        candidate = parts.path.removeprefix("/shorts/")
    elif parts.path == "/watch":
        values = parse_qs(parts.query).get("v", [])
        candidate = values[0] if len(values) == 1 else ""
    elif parts.path.startswith("/embed/"):
        candidate = parts.path.removeprefix("/embed/")
    else:
        return None
    return candidate if _VIDEO_ID.fullmatch(candidate) else None


def request_failure_rate_exceeded(failed: int, sent: int) -> bool:
    """H4 (spec §7.2, D285): more than 10 % of the sent requests of a source failed, and at least 3."""
    return failed >= 3 and 10 * failed > sent


def _is_false(val) -> bool:
    return val is None or val is False or val in (0, "0", "")


class Context:
    def __init__(self) -> None:
        self._roles: dict[int, Role] = {}
        self._cm: dict[int, int] = {}
        self._cm_type: dict[int, str] = {}
        self._section: dict[int, int] = {}
        self._a1: set[int] = set()
        self._attempts: dict[tuple[int, int], frozenset[int]] = {}
        self._preference_ok = False
        self._links: dict[str, set[Origin]] = {}
        self._review_links: dict[str, set[tuple[int, int, int]]] = {}
        self._review_usage: dict[tuple[int, int, int], tuple[int | None, frozenset[int]]] = {}
        self._paul_session: str | None = None
        self._a4_destination: str | None = None
        self._a2_return: str | None = None
        self._call: Call | None = None
        self._call_ids = itertools.count(1)
        self._abort: ErrorCode | None = None
        self._sent: Counter = Counter()
        self._requests: Counter = Counter()  # (source, failed) → sent requests (H4, D285)
        self._y3_replies = WeakKeyDictionary()
        self._y3_redirect: _Y3Redirect | None = None
        self.connect_errors: Counter = Counter()  # host → connect errors in a row in this run (D373)

    def _consume_y3_redirect(self, client, request, course, provenance) -> bool:
        proof, self._y3_redirect = self._y3_redirect, None
        return bool(proof is not None and proof.client is client
                    and proof.call == self._call and provenance == proof.provenance
                    and not proof.source.closed
                    and (course is None or course == proof.call.course)
                    and request.method == "GET" and not request.content
                    and str(request.url) == proof.destination
                    and tuple((n, v) for n, v in request.headers.items() if n != "host") == proof.headers)

    # Role and course binding
    def set_role(self, course: int, role: Role) -> None:
        self._roles[course] = Role(role)

    def role(self, course: int | None) -> Role | None:
        return self._roles.get(course) if course is not None else None

    def assign_cm(self, cmid: int, course: int, type: str | None = None) -> None:
        """Adapter fact from `core_courseformat_get_state`: module, course and technical type (`module`)."""
        self._cm[cmid] = course
        if type is not None:
            self._cm_type[cmid] = type
        else:
            self._cm_type.pop(cmid, None)

    def set_structure(self, course: int, modules, sections) -> None:
        """Adapter facts from `get_state` of a course (plan moodle-coverage §8): every cm with its type, and the
        sections whose page P4 may load."""
        for cmid, type in modules.items():
            self.assign_cm(cmid, course, type)
        for section in sections:
            self._section[section] = course

    def course_of_section(self, section: int) -> int | None:
        return self._section.get(section)

    def course_of_cm(self, cmid: int) -> int | None:
        return self._cm.get(cmid)

    def type_of_cm(self, cmid: int) -> str | None:
        return self._cm_type.get(cmid)

    def set_a1(self, cmid: int) -> None:
        self._a1.add(cmid)

    def a1_fulfilled(self, cmid: int) -> bool:
        return cmid in self._a1

    # P12, request-policy.md §3.4 Q: attempt IDs per quiz from a valid P11 reply of this run
    def remember_attempts(self, course: int, cmid: int, ids) -> None:
        self._attempts[(course, cmid)] = frozenset(ids)

    def attempt_known(self, course: int | None, cmid: int | None, attempt: int | None) -> bool:
        return attempt in self._attempts.get((course, cmid), ())

    # P6 lock condition, request-policy.md §3.2
    def set_preferences(self, useexperimentalui, displaymode) -> None:
        ux_from = _is_false(useexperimentalui)
        dm_ok = displaymode is None or str(displaymode) != "4"
        self._preference_ok = ux_from and dm_ok

    @property
    def preference_ok(self) -> bool:
        return self._preference_ok

    # Origin of links
    def remember_link(self, url: str, subsources: Origin) -> None:
        self._links.setdefault(normalize(url), set()).add(subsources)

    def origins(self, url: str) -> tuple[Origin, ...]:
        try:
            return tuple(self._links.get(normalize(url), ()))
        except httpx.InvalidURL:
            return ()

    # Files of a quiz review (request-policy §2.1 P7 with origin P12, D156): separate from `remember_link`, so that a
    # P12 reply is never an origin for the general P7 line, V1 or yt-dlp
    def remember_review(self, course: int, cmid: int, attempt: int, usage: int | None, slots) -> None:
        """The usage ID (None: none or several) and the slots that the P12 reply of this attempt shows."""
        self._review_usage[(course, cmid, attempt)] = (usage, frozenset(slots))

    def review_usage(self, course: int, cmid: int, attempt: int) -> tuple[int | None, frozenset[int]] | None:
        return self._review_usage.get((course, cmid, attempt))

    def remember_review_link(self, url: str, course: int, cmid: int, attempt: int) -> None:
        self._review_links.setdefault(normalize(url), set()).add((course, cmid, attempt))

    def review_link_known(self, url: str, course: int, cmid: int, attempt: int) -> bool:
        try:
            return (course, cmid, attempt) in self._review_links.get(normalize(url), ())
        except httpx.InvalidURL:
            return False

    # PAUL
    def set_paul_session(self, number: str) -> None:
        if not re.fullmatch(r"[0-9]{15}", number):
            raise ValueError("session number needs 15 digits")
        self._paul_session = number

    @property
    def paul_session(self) -> str | None:
        return self._paul_session

    # PAUL login: A4 is exactly the ReturnUrl that A3 sent (policy §2.3)
    def bind_a4(self, url: str) -> None:
        self._a4_destination = normalize(url)

    @property
    def a4_destination(self) -> str | None:
        return self._a4_destination

    # D554: A3 posts to the A2 URL; its query ReturnUrl is exactly the one A2 was requested with
    def bind_a2_return(self, return_url: str) -> None:
        self._a2_return = return_url

    @property
    def a2_return(self) -> str | None:
        return self._a2_return

    # yt-dlp
    def start_ytdlp(self, start_url: str, course: int) -> Call:
        if self._call is not None or self._abort is not None:
            raise YtDlpRejected
        video = video_id(start_url)
        if video is None or self.role(course) is not Role.STUDENT:
            raise YtDlpRejected
        if not any(h.course == course and h.rule in _PANDA_RULES for h in self.origins(start_url)):
            raise YtDlpRejected
        self._call = Call(next(self._call_ids), video, course, watch_url(video))
        return self._call

    def stop_ytdlp(self, call: Call) -> None:
        for url in list(self._links):
            rest = {h for h in self._links[url] if h.call != call.id}
            if rest:
                self._links[url] = rest
            else:
                del self._links[url]
        if self._call == call:
            self._call = None
            self._y3_replies.clear()
            self._y3_redirect = None

    @property
    def current_call(self) -> Call | None:
        return self._call

    # Abort (D35, N-18)
    def abort(self, error: ErrorCode) -> None:
        if self._abort is None:
            self._abort = ErrorCode(error)

    @property
    def aborted(self) -> ErrorCode | None:
        return self._abort

    # Sent requests (login counter, P13 per course)
    def record(self, rule_id: str, course: int | None) -> None:
        self._sent[(rule_id, None)] += 1
        if course is not None:
            self._sent[(rule_id, course)] += 1

    def count_sent(self, rule_id: str, course: int | None = None) -> int:
        return self._sent[(rule_id, course)]

    # H4 (D285): a sent request failed with a network error, 429 or a status of at least 500; a policy rejection
    # sends nothing and never counts
    def record_request(self, source: str | None, *, failed: bool) -> None:
        self._requests[(source, failed)] += 1

    def request_failures(self, source: str | None) -> tuple[int, int]:
        """(failed, sent) of a source in this run."""
        failed = self._requests[(source, True)]
        return failed, failed + self._requests[(source, False)]
