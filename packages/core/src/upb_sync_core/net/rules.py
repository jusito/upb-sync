"""request-policy.md as data.

Every row of the tables in request-policy.md §2 is one or more
`Rule`s with the same ID here (P5 per module type, P1 with and without `testsession`).
The docs reconciliation test checks that the IDs here and in the policy are equal.
Whatever is not listed here, `policy.check` rejects.
"""

import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Callable, Mapping
from urllib.parse import parse_qsl, urlsplit

from upb_sync_core.output.errors import ErrorCode

HOST_PANDA = "panda.uni-paderborn.de"
HOST_VIMP = "videos.uni-paderborn.de"
HOST_PAUL_DSF = "paul-dsf.uni-paderborn.de"
HOST_PAUL = "paul.uni-paderborn.de"
HOST_UNIWEB = "www.uni-paderborn.de"
HOSTS_YOUTUBE = ("www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be")
HOST_YOUTUBE_API = "www.youtube.com"
DOMAIN_GOOGLEVIDEO = "googlevideo.com"
PLACEHOLDER_GOOGLEVIDEO = "*." + DOMAIN_GOOGLEVIDEO

HOSTS_EXACT = frozenset(
    (HOST_PANDA, HOST_VIMP, HOST_PAUL_DSF, HOST_PAUL, HOST_UNIWEB, *HOSTS_YOUTUBE)
)
HOSTS_Y = frozenset(HOSTS_YOUTUBE)

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def matches_placeholder(host: str, domain: str) -> bool:
    """`*.<domain>` matches only whole DNS labels before `.<domain>` (policy §1.1)."""
    if not host.endswith("." + domain):
        return False
    labels = host[: -len(domain) - 1].split(".")
    return all(_LABEL.fullmatch(l) for l in labels)


def host_known(host: str) -> bool:
    return host in HOSTS_EXACT or matches_placeholder(host, DOMAIN_GOOGLEVIDEO)


def is_y_host(host: str) -> bool:
    return host in HOSTS_Y or matches_placeholder(host, DOMAIN_GOOGLEVIDEO)


# Value types for query and form parameters (values are decoded strings)


@dataclass(frozen=True)
class EventType:
    pattern: str | None = None
    fixed: str | None = None
    values: frozenset[str] | None = None
    prefix: str | None = None
    checker: Callable[[str], bool] | None = None

    def matches(self, val: str) -> bool:
        if self.fixed is not None:
            return val == self.fixed
        if self.values is not None:
            return val in self.values
        if self.prefix is not None:
            return val.startswith(self.prefix) and "\n" not in val and "\r" not in val
        if self.checker is not None:
            return self.checker(val)
        return re.fullmatch(self.pattern, val) is not None


def Fixed(val: str) -> EventType:
    return EventType(fixed=val)


def Enumeration(*values: str) -> EventType:
    return EventType(values=frozenset(values))


def Prefix(prefix: str) -> EventType:
    return EventType(prefix=prefix)


INT = EventType(pattern=r"[0-9]{1,18}")
HEX40 = EventType(pattern=r"[0-9a-f]{40}")
EMPTY = Fixed("")
ANY = EventType(pattern=r"[^\x00-\x1f\x7f]{0,4096}")
PAUL_ARGUMENTS = EventType(pattern=r"-N[0-9]{15},-N[0-9]{6}(,[^,\x00-\x1f]{0,40}){0,8}")
# C8, C9 (request-policy.md §2.4, plan paul-timetable-fallback D559): exactly the observed link forms
PAUL_C8_ARGUMENTS = EventType(pattern=r"-N[0-9]{15},-N000440,-A,-A,-N1,-N[0-9]{4,15},-N0")
PAUL_C9_ARGUMENTS = EventType(
    pattern=r"-N[0-9]{15},-N000440,-A(?:01\.[0-9]{2}\.[0-9]{4},-A|[0-9]{2}\.[0-9]{2}\.[0-9]{4},-A[NP]),-N[0-9]{4,15}")
# C10, C11 (request-policy.md §2.4, plan paul-modules D564): module overview without semester choice; module details
# with the opaque `-A` blob — the only exception to the 40 characters per element of PAUL_ARGUMENTS (review PM-R2)
PAUL_C10_ARGUMENTS = EventType(pattern=r"-N[0-9]{15},-N000458,")
PAUL_C11_ARGUMENTS = EventType(pattern=r"-N[0-9]{15},-N000458,-N[0-9]{15},-A[A-Za-z0-9-]{16,2048}")


@dataclass(frozen=True)
class Param:
    type: EventType
    required: bool = True


def schema(**params: Param | EventType) -> Mapping[str, Param]:
    return MappingProxyType({n: (p if isinstance(p, Param) else Param(p)) for n, p in params.items()})


def optional(type: EventType) -> Param:
    return Param(type, required=False)


NO = schema()


# Conditions (plan §2.2), evaluated in policy.py against the context


@dataclass(frozen=True)
class OnlyRedirectFrom:
    rules: frozenset[str]


@dataclass(frozen=True)
class RoleStudent:
    pass


@dataclass(frozen=True)
class OnceBeforeRole:
    """P13: once per course before the role check, afterwards only with role student."""


@dataclass(frozen=True)
class CourseId:
    """Course binding: parameter `param` == `kurs`."""

    param: str


@dataclass(frozen=True)
class CourseCm:
    """Course binding: the context assigns the cmid in `param` to the course `kurs` (and, with `module`, to that
    technical module type, plan moodle-coverage §8)."""

    param: str
    module: str | None = None


@dataclass(frozen=True)
class CourseSection:
    """Course binding: the section ID in `param` is a section of the course `kurs` from `get_state` of this run
    (plan moodle-coverage §8, D240)."""

    param: str


@dataclass(frozen=True)
class A1Fulfilled:
    param: str


@dataclass(frozen=True)
class PreferenceOk:
    pass


@dataclass(frozen=True)
class FromOrigin:
    """The URL appears as a link in a reply of these rules (None: of a rule from
    `ALLOWED_REPLY_RULES`), with course binding in the same course."""

    rules: frozenset[str] | None
    course_bound: bool = False
    ytdlp: bool = False


@dataclass(frozen=True)
class FromReview:
    """P7 with origin P12 (D156): the URL appears as a link in the P12 reply of the course, `cmid` and `attempt` that
    the request is bound to, in this run. A `question` path also needs the usage ID and one of the slots that this
    reply shows in its `div.que` IDs."""


@dataclass(frozen=True)
class FromAttempts:
    """§3.4 Q (D141): `attempt` and `cmid` are a pair that the P11 `core_course_check_updates` reply of this run
    named for this course."""

    attempt: str
    cmid: str


@dataclass(frozen=True)
class YtDlpCall:
    """Only within an open yt-dlp call; `/watch?v=` or `videoId` = video of the call."""


@dataclass(frozen=True)
class BoundA4Destination:
    """A4: exactly the URL from the ReturnUrl that A3 sent in the same run."""


@dataclass(frozen=True)
class AtMostOnce:
    pass


@dataclass(frozen=True)
class PaulSession:
    """First ARGUMENTS element is the own session, the second the menu ID (policy §2.4)."""

    menu: str | None = None
    body_field: str | None = None


Condition = (
    OnlyRedirectFrom | RoleStudent | OnceBeforeRole | CourseId | CourseCm | CourseSection | A1Fulfilled
    | PreferenceOk | FromOrigin | FromReview | FromAttempts | YtDlpCall | AtMostOnce | PaulSession | BoundA4Destination
)


@dataclass(frozen=True)
class Rule:
    id: str
    hosts: tuple[str, ...]
    method: str
    path: str | re.Pattern
    evidence: str
    query: Mapping[str, Param] | None = NO  # None: names free (Y1–Y3, A4, C7)
    body: Mapping[str, Param] | None = NO
    body_kind: str | None = None  # None | "form" | "json"
    json: str | None = None  # "p11" | "y2"
    query_names_pattern: str | None = None
    path_check: Callable[[re.Match], bool] | None = None  # further check of the path match (P7, D238)
    path_exempt: tuple[str, ...] = ()
    path_any: bool = False
    percent_in_path: bool = False
    prgname: frozenset[str] | None = None
    range: bool = False
    conditions: tuple = ()
    blocked: ErrorCode | None = None
    final_destination: str | None = None
    destination_read_only: bool = False
    equal: tuple[tuple[str, str], ...] = ()
    redirect_307: bool = False
    binds_a4: str | None = None  # Body field whose value becomes the only allowed A4 target
    redirect_final: bool = False  # a 3xx ends the fetch: the client never follows it (P12, D141)

    def matches_host(self, host: str) -> bool:
        return any(host == h or (h.startswith("*.") and matches_placeholder(host, h[2:])) for h in self.hosts)

    def matches_path(self, path: str) -> re.Match | bool:
        if self.path_any:
            return True
        if isinstance(self.path, str):
            return path == self.path
        return self.path.fullmatch(path) or False


# P11 functions (policy §2.1, second table). JSON types are exact.


def j_int(w) -> bool:
    return type(w) is int and w >= 0


def j_bool(w) -> bool:
    return type(w) is bool


def j_fixed(val):
    return lambda w: type(w) is type(val) and w == val


def j_from(*values):
    return lambda w: isinstance(w, str) and w in values


def _tocheck(w) -> bool:
    return (
        isinstance(w, list)
        and 0 < len(w) <= 500
        and all(
            isinstance(e, dict)
            and set(e) == {"contextlevel", "id", "since"}
            and e["contextlevel"] == "module"
            and j_int(e["id"])
            and type(e["since"]) is int
            and e["since"] == 0
            for e in w
        )
    )


@dataclass(frozen=True)
class P11Function:
    args: Mapping[str, tuple[Callable, bool]]
    before_role: bool = False  # Policy §1.12: allowed before the role check
    course_arg: str | None = None  # Course ID in args (SITEID 1 = all courses)
    course_from_call: bool = False  # Course only via `kurs` in the send call
    module_from: tuple[str, str, frozenset[str]] | None = None  # (course arg, list, module types) known in the context


def _args(**a) -> Mapping[str, tuple[Callable, bool]]:
    return MappingProxyType({n: (v if isinstance(v, tuple) else (v, True)) for n, v in a.items()})


SITEID = 1

P11_FUNCTIONS: Mapping[str, P11Function] = MappingProxyType({
    "core_course_get_enrolled_courses_by_timeline_classification": P11Function(_args(
        classification=j_from("allincludinghidden", "all", "inprogress", "future", "past"),
        limit=j_int, offset=j_int, sort=(j_from("fullname", "shortname"), False),
    )),
    "core_courseformat_get_state": P11Function(_args(courseid=j_int), before_role=True),
    "core_calendar_get_calendar_monthly_view": P11Function(_args(
        year=j_int, month=j_int, day=j_int, courseid=j_int,
        includenavigation=j_fixed(False), mini=j_fixed(False),
    ), course_arg="courseid"),
    "core_calendar_get_calendar_upcoming_view": P11Function(_args(courseid=j_int), course_arg="courseid"),
    "mod_forum_get_discussion_posts": P11Function(_args(
        discussionid=j_int, sortby=j_fixed("created"), sortdirection=j_fixed("ASC"),
        includeinlineattachments=j_bool,
    ), course_from_call=True),
    "core_user_get_user_preferences": P11Function(_args(name=j_from("forum_displaymode", "forum_useexperimentalui"))),
    "core_course_check_updates": P11Function(_args(
        courseid=j_int, tocheck=_tocheck, filter=j_fixed(["configuration"]),
    ), before_role=True, module_from=("courseid", "tocheck", frozenset({"quiz", "assign"}))),
})


# A1: redirect_uri = LOGINCHECK URL from C1 without code/scope/session_state


def _is_logincheck(val: str) -> bool:
    try:
        parts = urlsplit(val)
    except ValueError:
        return False
    if (parts.scheme, parts.netloc, parts.path, parts.fragment) != ("https", HOST_PAUL, "/scripts/mgrqispi.dll", ""):
        return False
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    return sorted(pairs) == sorted([
        ("APPNAME", "CampusNet"), ("PRGNAME", "LOGINCHECK"),
        ("ARGUMENTS", "-N000000000000001,ids_mode"), ("ids_mode", "Y"),
    ])


LOGINCHECK_URL = EventType(checker=_is_logincheck)

P = (HOST_PANDA,)
_STUDENT = RoleStudent()
_P5_BASE = (CourseCm("id"), _STUDENT)
_P7_COMPONENTS = frozenset((
    "course", "mod_resource", "mod_folder", "mod_page", "mod_label", "mod_assign", "mod_quiz",
    "mod_forum", "mod_workshop", "question", "grade", "assignsubmission_file", "assignsubmission_onlinetext",
))
P7_PATH = re.compile(r"/pluginfile\.php/(?P<ctx>[0-9]{1,18})/(?P<komponente>[a-z][a-z0-9_]{0,39})/(?P<bereich>[a-z_]{1,40})/(?P<rest>.+)")
_ACTIVITY_COMPONENT = re.compile(r"mod_[a-z][a-z0-9_]{0,30}")  # request-policy §2.1 P7 (MCR-R3)


def _p7_match_allowed(match: re.Match) -> bool:
    """Plan moodle-coverage §6.4 (D238): the fixed components, `mod_book` only with the area `chapter` and the area
    `intro` of every activity component `mod_<x>`."""
    component, area = match.group("komponente"), match.group("bereich")
    return (component in _P7_COMPONENTS or (component == "mod_book" and area == "chapter")
            or (_ACTIVITY_COMPONENT.fullmatch(component) is not None and area == "intro"))


def p7_component_allowed(path: str) -> bool:
    """Whether the first P7 line allows the component and area of this `pluginfile.php` path."""
    match = P7_PATH.fullmatch(path)
    return match is not None and _p7_match_allowed(match)


# P7 with origin P12 (D156): question files of a usage and slot (never the areas `export` or `preview`) and the
# overall feedback of the quiz; no `qtype_*` files (D156 b)
REVIEW_FILE_PATH = re.compile(
    r"/pluginfile\.php/(?P<ctx>[0-9]{1,18})/(?:question/(?!export/)(?P<bereich>[a-z_]{1,40})/(?P<qubaid>[0-9]{1,18})"
    r"/(?P<slot>[0-9]{1,9})|mod_quiz/feedback/(?P<id>[0-9]{1,18}))/(?P<rest>.+)")
_PAUL_PATH = "/scripts/mgrqispi.dll"
_PAUL_GET = dict(APPNAME=Fixed("CampusNet"), ARGUMENTS=PAUL_ARGUMENTS)


def _paul(id_, prgname, menu, evidence, **extra) -> "Regel":
    return Rule(
        id_, (HOST_PAUL,), "GET", _PAUL_PATH, evidence,
        query=schema(PRGNAME=Enumeration(*prgname), **_PAUL_GET),
        prgname=frozenset(prgname), conditions=(PaulSession(menu=menu),), **extra,
    )


def _p5(type: str, **extra) -> "Regel":
    return Rule(
        "P5", P, "GET", f"/mod/{type}/view.php", "request-policy.md §2.1 P5",
        query=extra.pop("query", schema(id=INT)), conditions=extra.pop("conditions", _P5_BASE), **extra,
    )


RULES: tuple[Rule, ...] = (
    # PANDA, request-policy.md §2.1
    Rule("P1", P, "GET", "/login/index.php", "request-policy.md §2.1 P1"),
    Rule("P1", P, "GET", "/login/index.php", "request-policy.md §2.1 P1 (testsession nur als Redirect-Ziel)",
          query=schema(testsession=INT), conditions=(OnlyRedirectFrom(frozenset({"P2"})),)),
    Rule("P2", P, "POST", "/login/index.php", "request-policy.md §2.1 P2, §3.5 N-18",
          body=schema(**{"username": ANY, "password": ANY, "logintoken": ANY, "anchor": optional(EMPTY)}),
          body_kind="form", conditions=(AtMostOnce(),), final_destination="/my/"),
    Rule("P3", P, "GET", "/my/courses.php", "request-policy.md §2.1 P3"),
    Rule("P4", P, "GET", "/course/view.php", "request-policy.md §2.1 P4, §1.12",
          query=schema(id=INT), conditions=(CourseId("id"), _STUDENT), redirect_final=True),
    Rule("P4", P, "GET", "/course/section.php", "request-policy.md §2.1 P4 (Abschnittsseite, D240)",
          query=schema(id=INT), conditions=(CourseSection("id"), _STUDENT), redirect_final=True),
    _p5("resource", query=schema(id=INT, redirect=optional(Fixed("1")))),
    _p5("folder"),
    _p5("page"),
    _p5("url", query=schema(id=INT, redirect=optional(Fixed("1"))), destination_read_only=True),
    _p5("assign", conditions=(*_P5_BASE, A1Fulfilled("id"))),
    _p5("vimp"),
    _p5("quiz", blocked=ErrorCode.BLOCKED_D42),
    _p5("workshop", blocked=ErrorCode.BLOCKED_N27),
    Rule("P5", P, "GET", "/mod/book/tool/print/index.php", "request-policy.md §2.1 P5 (Buch-Druckansicht, D243)",
          query=schema(id=INT), conditions=(CourseCm("id", "book"), _STUDENT)),
    Rule("P6", P, "GET", "/mod/forum/view.php", "request-policy.md §2.1 P6, §3.2",
          query=schema(id=INT, p=optional(INT)), conditions=(CourseCm("id"), _STUDENT, PreferenceOk())),
    Rule("P7", P, "GET", P7_PATH, "request-policy.md §2.1 P7",
          query=schema(forcedownload=optional(Fixed("1"))), path_check=_p7_match_allowed,
          percent_in_path=True, range=True,
          conditions=(_STUDENT, FromOrigin(None, course_bound=True))),
    Rule("P7", P, "GET", REVIEW_FILE_PATH, "request-policy.md §2.1 P7 (Herkunft P12, D156)",
          query=schema(forcedownload=optional(Fixed("1"))), percent_in_path=True, range=True,
          conditions=(_STUDENT, FromReview())),
    Rule("P8", P, "GET", "/calendar/export.php", "request-policy.md §2.1 P8"),
    Rule("P9", P, "POST", "/calendar/export.php", "request-policy.md §2.1 P9",
          body=schema(**{"sesskey": ANY, "_qf__core_calendar_export_form": Fixed("1"),
                         "events[exportevents]": Fixed("all"), "period[timeperiod]": Fixed("custom"),
                         "export": Fixed("Export")}), body_kind="form"),
    Rule("P10", P, "GET", "/calendar/export_execute.php", "request-policy.md §2.1 P10",
          query=schema(userid=INT, authtoken=HEX40, preset_what=Fixed("all"), preset_time=Fixed("custom")),
          conditions=(OnlyRedirectFrom(frozenset({"P9"})),)),
    Rule("P11", P, "POST", "/lib/ajax/service.php", "request-policy.md §2.1 P11, §1.7",
          query=schema(sesskey=ANY, info=EventType(pattern=r"[a-z_,]{1,4000}")), body=None, body_kind="json", json="p11"),
    Rule("P12", P, "GET", "/mod/quiz/review.php", "request-policy.md §2.1 P12, §3.4 Q (D141)",
          query=schema(attempt=INT, cmid=INT, showall=Fixed("1")), redirect_final=True,
          conditions=(CourseCm("cmid"), _STUDENT, FromAttempts("attempt", "cmid"))),
    Rule("P13", P, "GET", "/grade/report/user/index.php", "request-policy.md §2.1 P13, §3.4 R",
          query=schema(id=INT), conditions=(CourseId("id"), OnceBeforeRole())),
    # ViMP, request-policy.md §2.2
    Rule("V1", (HOST_VIMP,), "GET", "/media/embed", "request-policy.md §2.2 V1",
          query=schema(**{n: optional(ANY) for n in (
              "key", "width", "height", "autoplay", "controls", "autolightsoff", "loop", "chapters",
              "playlist", "related", "responsive", "t", "token")}),
          conditions=(_STUDENT, FromOrigin(frozenset({"P4", "P5", "P11"}), course_bound=True))),
    Rule("V2", (HOST_VIMP,), "GET", "/media/playercomm", "request-policy.md §2.2 V2",
          query=schema(action=Fixed("mediaview"), context=Fixed("embeded"), id=ANY, token=ANY),
          conditions=(_STUDENT, FromOrigin(frozenset({"V1"}), course_bound=True))),
    Rule("V3", (HOST_VIMP,), "GET", re.compile(r"/getMedium/(?P<key>[A-Za-z0-9._~%-]{1,200})\.mp4"),
          "request-policy.md §2.2 V3",
          query=None, percent_in_path=True, range=True,
          conditions=(_STUDENT, FromOrigin(frozenset({"V1", "V2"}), course_bound=True))),
    # PAUL login, request-policy.md §2.3
    Rule("A1", (HOST_PAUL_DSF,), "GET", "/IdentityServer/connect/authorize", "request-policy.md §2.3 A1",
          query=schema(client_id=Fixed("ClassicWeb"), scope=Fixed("openid DSF email"), response_mode=Fixed("query"),
                       response_type=Fixed("code"), redirect_uri=LOGINCHECK_URL)),
    Rule("A2", (HOST_PAUL_DSF,), "GET", "/IdentityServer/Account/Login", "request-policy.md §2.3 A2",
          query=schema(ReturnUrl=Prefix("/IdentityServer/connect/authorize/callback?"))),
    Rule("A3", (HOST_PAUL_DSF,), "POST", "/IdentityServer/Account/Login", "request-policy.md §2.3 A3, Plan A-4",
          body=schema(ReturnUrl=Prefix("/IdentityServer/connect/authorize/callback?"),
                      CancelUrl=EventType(checker=lambda v: v == "" or Prefix("/IdentityServer/connect/authorize/callback?").matches(v)),
                      Username=ANY, **{"Password": ANY}, RememberLogin=Fixed("false"), button=Fixed("login"),
                      __RequestVerificationToken=ANY),
          body_kind="form", conditions=(AtMostOnce(),), binds_a4="ReturnUrl"),
    Rule("A4", (HOST_PAUL_DSF,), "GET", "/IdentityServer/connect/authorize/callback", "request-policy.md §2.3 A4",
          query=None, conditions=(OnlyRedirectFrom(frozenset({"A3"})), BoundA4Destination())),
    # PAUL, request-policy.md §2.4
    Rule("C1", (HOST_PAUL,), "GET", _PAUL_PATH, "request-policy.md §2.4 C1",
          query=schema(APPNAME=Fixed("CampusNet"), PRGNAME=Fixed("LOGINCHECK"),
                       ARGUMENTS=Fixed("-N000000000000001,ids_mode"), ids_mode=Fixed("Y"),
                       code=ANY, scope=ANY, session_state=ANY),
          prgname=frozenset({"LOGINCHECK"}), conditions=(OnlyRedirectFrom(frozenset({"A4"})),)),
    _paul("C2", ("STARTPAGE_DISPATCH", "MLSSTART"), "000434", "request-policy.md §2.4 C2"),
    _paul("C3", ("EXAMREGISTRATION",), "000534", "request-policy.md §2.4 C3 (D44)"),
    _paul("C4", ("SCHEDULER_EXPORT",), "000441", "request-policy.md §2.4 C4"),
    Rule("C5", (HOST_PAUL,), "POST", _PAUL_PATH, "request-policy.md §2.4 C5",
          body=schema(APPNAME=Fixed("CampusNet"), PRGNAME=Fixed("SCHEDULER_EXPORT_START"),
                      ARGUMENTS=Fixed("sessionno,menuid,date"), sessionno=EventType(pattern=r"[0-9]{15}"),
                      menuid=Fixed("000441"), month=EventType(pattern=r"Y[0-9]{4}M[0-9]{2}"), week=Fixed("0"),
                      date=EventType(pattern=r"Y[0-9]{4}M[0-9]{2}")),
          body_kind="form", prgname=frozenset({"SCHEDULER_EXPORT_START"}), equal=(("date", "month"),),
          conditions=(PaulSession(body_field="sessionno"),)),
    Rule("C6", (HOST_PAUL,), "*", _PAUL_PATH, "request-policy.md §2.4 C6 (O6)",
          prgname=frozenset({"COURSEDETAILS"}), blocked=ErrorCode.BLOCKED_O6),
    Rule("C7", (HOST_PAUL,), "GET", "/scripts/filetransfer.exe", "request-policy.md §2.4 C7",
          query=None, conditions=(FromOrigin(frozenset({"C5"})),)),
    Rule("C8", (HOST_PAUL,), "GET", _PAUL_PATH, "request-policy.md §2.4 C8 (D559)",
          query=schema(APPNAME=Fixed("CampusNet"), PRGNAME=Fixed("SCHEDULER"), ARGUMENTS=PAUL_C8_ARGUMENTS),
          prgname=frozenset({"SCHEDULER"}), conditions=(FromOrigin(frozenset({"C4"})), PaulSession(menu="000440"))),
    Rule("C9", (HOST_PAUL,), "GET", _PAUL_PATH, "request-policy.md §2.4 C9 (D559)",
          query=schema(APPNAME=Fixed("CampusNet"), PRGNAME=Fixed("MONTH"), ARGUMENTS=PAUL_C9_ARGUMENTS),
          prgname=frozenset({"MONTH"}), conditions=(FromOrigin(frozenset({"C8", "C9"})), PaulSession(menu="000440"))),
    Rule("C10", (HOST_PAUL,), "GET", _PAUL_PATH, "request-policy.md §2.4 C10 (D564)",
          query=schema(APPNAME=Fixed("CampusNet"), PRGNAME=Fixed("MYMODULES"), ARGUMENTS=PAUL_C10_ARGUMENTS),
          prgname=frozenset({"MYMODULES"}), conditions=(PaulSession(menu="000458"), AtMostOnce())),
    Rule("C11", (HOST_PAUL,), "GET", _PAUL_PATH, "request-policy.md §2.4 C11 (D564)",
          query=schema(APPNAME=Fixed("CampusNet"), PRGNAME=Fixed("MODULEDETAILS"), ARGUMENTS=PAUL_C11_ARGUMENTS),
          prgname=frozenset({"MODULEDETAILS"}), conditions=(FromOrigin(frozenset({"C10"})), PaulSession(menu="000458"))),
    # Uni-Web, request-policy.md §2.5
    Rule("W1", (HOST_UNIWEB,), "GET", "/zv/3-3/studienorganisation/termine/", "request-policy.md §2.5 W1"),
    Rule("W2", (HOST_UNIWEB,), "GET", "/studium/paul-info/fristen-und-termine", "request-policy.md §2.5 W2"),
    # YouTube, request-policy.md §2.6 (rule 4 does not apply)
    Rule("Y1", HOSTS_YOUTUBE, "GET", "", "request-policy.md §2.6 Y1", query=None, path_any=True,
          path_exempt=("/embed/", "/iframe_api", "/s/_/ytembeds/", "/generate_204"),
          conditions=(YtDlpCall(),)),
    Rule("Y2", (HOST_YOUTUBE_API,), "POST", "/youtubei/v1/player", "request-policy.md §2.6 Y2",
          query=None, body=None, body_kind="json", json="y2", conditions=(YtDlpCall(),)),
    Rule("Y3", (PLACEHOLDER_GOOGLEVIDEO,), "GET", "/videoplayback", "request-policy.md §2.6 Y3",
          query=None, range=True, conditions=(YtDlpCall(), FromOrigin(frozenset({"Y1", "Y2"}), ytdlp=True))),
)

# Rules whose replies are never the origin of a link under `FromOrigin` (request-policy.md §2.1 P12, D143, D156):
# links in a quiz review lead to no general P7, V1 or yt-dlp request; only `FromReview` allows its own files.
NO_ORIGIN_RULES = frozenset({"P12"})

# Rule IDs whose reply may be the origin of a link: at least one variant is not blocked (i.e. without C6), and not
# in NO_ORIGIN_RULES
ALLOWED_REPLY_RULES = frozenset(r.id for r in RULES if r.blocked is None) - NO_ORIGIN_RULES

# Explicitly forbidden (request-policy.md §2.1, §2.4); only for the error code
FORBIDDEN_PATHS = frozenset((
    "/mod/forum/discuss.php", "/login/logout.php", "/mod/folder/download_folder.php",
    "/comment/comment_ajax.php", "/mod/quiz/startattempt.php", "/mod/quiz/attempt.php",
    "/mod/quiz/processattempt.php", "/mod/quiz/summary.php", "/question/toggleflag.php",
    "/grade/report/overview/index.php", "/grade/report/index.php",
))
FORBIDDEN_PATH_PREFIXES = ("/grade/report/grader/",)
FORBIDDEN_PRGNAMES = frozenset((
    "REGEXAM", "EXAMUNREG", "EXAMDETAILS", "ACTION", "COURSEPREP", "SCHEDULER", "MONTH", "SCHEDULERPRINT",
    "EXTERNALPAGES", "LOGOUT",
))


# request-policy.md §2.7: the DAV rule set K1–K6 of the calendar service (D108, K6: D592). It is disjoint from the rule
# set above: `RULES` knows no K rule and `host_known` no DAV host, so the sync never reaches the DAV host; the
# calendar client checks only against `DavRules`, built at runtime from DAV_SERVER, so it reaches nothing else.

DAV_RULES = ("K1", "K2", "K3", "K4", "K5", "K6")
DAV_METHODS = {"K1": "PROPFIND", "K2": "MKCALENDAR", "K3": "PROPFIND", "K4": "PUT", "K5": "DELETE", "K6": "GET"}
DAV_HEADERS = frozenset(("host", "authorization", "depth", "content-type", "content-length", "if-match",
                         "if-none-match", "accept", "accept-encoding", "user-agent"))
DAV_MAX_PUT = 64 * 1024
WELL_KNOWN_CALDAV = "/.well-known/caldav"
DAV_ITEM = re.compile(r"[0-9a-f]{32}\.ics")
_DAV_ETAG = re.compile(r'(?:W/)?"[\x21\x23-\x7e]*"')
K1_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>\n<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
    '<D:prop><D:current-user-principal/><C:calendar-home-set/><D:resourcetype/><C:supported-calendar-component-set/>'
    '<D:displayname/></D:prop></D:propfind>\n').encode()
K3_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>\n<D:propfind xmlns:D="DAV:">'
    '<D:prop><D:getetag/><D:resourcetype/><D:getcontenttype/></D:prop></D:propfind>\n').encode()


def dav_etag_valid(etag: str | None) -> bool:
    """Plan calendar-sync §6.4: `"…"` or `W/"…"` from visible ASCII, at most 256 characters."""
    return isinstance(etag, str) and len(etag) <= 256 and _DAV_ETAG.fullmatch(etag) is not None


@dataclass
class DavRules:
    """The facts K1–K6 depend on (request-policy §2.7). Origin, start path and the K2 bodies are fixed at start;
    principal, home, calendar, task list and their listings are learned from responses of the same origin by the
    service. The task list `<auf>` (plan calendar-confirmation §6.6, D324) has the same rules as the calendar."""

    host: str
    port: int
    start: str
    k2_body: bytes
    k2_tasks_body: bytes | None = None
    k1_paths: set = field(default_factory=set)
    calendar: str | None = None
    mkcalendar_allowed: bool = False
    listing: dict = field(default_factory=dict)  # path → (etag or None, is_collection) of the last K3
    tasks: str | None = None
    tasks_mkcalendar_allowed: bool = False
    tasks_listing: dict = field(default_factory=dict)  # the same for the last K3 of the task list

    def __post_init__(self):
        self.begin_discovery()

    def begin_discovery(self) -> None:
        """A new discovery forgets everything learned (plan §4 item 6)."""
        self.k1_paths = {self.start, WELL_KNOWN_CALDAV}
        self.calendar = None
        self.mkcalendar_allowed = False
        self.listing = {}
        self.tasks = None
        self.tasks_mkcalendar_allowed = False
        self.tasks_listing = {}

    def learn_k1(self, path: str) -> None:
        """Principal or home from a K1 response, or a same-origin K1 redirect target."""
        self.k1_paths.add(path)

    def learn_calendar(self, path: str) -> None:
        self.calendar = path
        self.k1_paths.add(path)

    def learn_tasks(self, path: str) -> None:
        self.tasks = path
        self.k1_paths.add(path)

    def calendar_missing(self) -> None:
        """K1 on exactly the calendar path gave 404 in this discovery: K2 may create it."""
        self.mkcalendar_allowed = True

    def tasks_missing(self) -> None:
        """K1 on exactly the task list path gave 404 in this discovery: K2 may create it."""
        self.tasks_mkcalendar_allowed = True

    def learn_listing(self, children: dict, *, tasks: bool = False) -> None:
        if tasks:
            self.tasks_listing = dict(children)
        else:
            self.listing = dict(children)
