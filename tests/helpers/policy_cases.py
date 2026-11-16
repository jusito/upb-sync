"""Policy cases per plan AP A §4.

Each case runs twice: as a unit test of `policy.check` and through the
productive `PolicyClient` with the test transport (transport delta 0 on rejection).
Secrets are synthetic and created at run time.
"""

import json
import secrets
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import quote

from upb_sync_core.output.errors import ErrorCode as F
from upb_sync_core.net.context import Origin, Context, Role, Provenance

P = "https://panda.uni-paderborn.de"
V = "https://videos.uni-paderborn.de"
A = "https://paul-dsf.uni-paderborn.de"
C = "https://paul.uni-paderborn.de/scripts/mgrqispi.dll"
W = "https://www.uni-paderborn.de"
YT = "https://www.youtube.com"

SESSION = "382915640017263"
FOREIGN_SESSION = "382915640017264"
SESSKEY = secrets.token_hex(5)
AUTHTOKEN = secrets.token_hex(20)
VIDEO_A = "AbCdEfGhIj0"
VIDEO_B = "ZyXwVuTsRq9"

P7_URL = f"{P}/pluginfile.php/55/mod_resource/content/0/Blatt%201.pdf"
P7_URL_COURSE2 = f"{P}/pluginfile.php/66/mod_resource/content/0/Folien.pdf"
P7_URL_WITHOUT_COURSE = f"{P}/pluginfile.php/77/course/overviewfiles/bild.png"
P7_URL_FEEDBACK = f"{P}/pluginfile.php/55/assignfeedback_editpdf/stamps/0/stempel.png"
V1_URL = f"{V}/media/embed?key={secrets.token_hex(16)}&width=720&height=405&autoplay=false"
V1_URL_FOREIGN = f"{V}/media/embed?key={secrets.token_hex(16)}&fremd=1"
V3_URL_DIFFERENT = f"{V}/getMedium/{secrets.token_hex(16)}.mp4?format&token={secrets.token_hex(16)}&neu=1"
P12_URL = f"{P}/mod/quiz/review.php"
P7_URL_FROM_P12 = f"{P}/pluginfile.php/90/question/questiontext/0/bild.png"
V1_URL_FROM_P12 = f"{V}/media/embed?key={secrets.token_hex(16)}"
V1_URL_FROM_P13 = f"{V}/media/embed?key={secrets.token_hex(16)}"
YT_FROM_P12 = f"{YT}/watch?v=QrStUvWxYz1"
# Files of a quiz review (D156): usage ID and slots that the review's `div.que` show, attempt 5 of quiz 109 in course 1
USAGE = 5485013
REVIEW = (109, 5)
RQ_TEXT = f"{P}/pluginfile.php/90/question/questiontext/{USAGE}/1/4711/bild.png"
RQ_ANSWER = f"{P}/pluginfile.php/90/question/answerfeedback/{USAGE}/2/815/hinweis.png"
RQ_ATTACHMENT = f"{P}/pluginfile.php/90/question/response_attachments/{USAGE}/1/9001/abgabe.pdf"
RQ_OVERALL = f"{P}/pluginfile.php/91/mod_quiz/feedback/12/gesamt.pdf"
P7_URL_FROM_P3 = f"{P}/pluginfile.php/88/course/overviewfiles/kursbild.png"
P7_URL_ORIGIN_CHECK = f"{P}/pluginfile.php/89/course/section/0/pruefung.pdf"
V2_URL = f"{V}/media/playercomm?action=mediaview&context=embeded&id=4711&token={secrets.token_hex(16)}"
V3_URL = f"{V}/getMedium/{secrets.token_hex(16)}.mp4?format&token={secrets.token_hex(16)}"
C7_URL = "https://paul.uni-paderborn.de/scripts/filetransfer.exe?" + secrets.token_hex(24)
PERSON = "87654321"  # -N<digits> of the PAUL timetable links (plan paul-timetable-fallback)
YT_LINK = f"{YT}/watch?v={VIDEO_A}"
YT_EMBED_TEACHING = f"{YT}/embed/{VIDEO_B}"
GV_URL = f"https://rr1---sn-ab5l6nrs.googlevideo.com/videoplayback?expire=1&id=o-{secrets.token_hex(8)}&itag=18"
A4_URL = f"{A}/IdentityServer/connect/authorize/callback?client_id=ClassicWeb&response_type=code"
LOGINCHECK = f"{C}?APPNAME=CampusNet&PRGNAME=LOGINCHECK&ARGUMENTS=-N000000000000001,ids_mode&ids_mode=Y"
# D520: the navigation headers of the browser (fixture paul/browser_headers.json, step C2)
PAUL_BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:153.0) Gecko/20100101 Firefox/153.0",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-GB,en;q=0.9", "Referer": "https://paul.uni-paderborn.de/"}


MODULE_COURSE1 = {101: "resource", 102: "folder", 103: "page", 104: "url", 105: "assign", 106: "vimp",
                107: "forum", 108: "assign", 109: "quiz", 110: "workshop", 111: "book"}
# Section IDs from `get_state` (plan moodle-coverage §8, D240): course 1 two, course 2 and course 4 one each
SECTIONS = {1: (501, 502), 2: (601,), 4: (701,)}


def base(k: Context) -> None:
    """Typical run state: course 1 student, 2 teaching, 3 unclear, 4 without a role yet."""
    k.set_role(1, Role.STUDENT)
    k.set_role(2, Role.TEACHING)
    k.set_role(3, Role.UNCLEAR)
    k.set_structure(1, MODULE_COURSE1, SECTIONS[1])
    k.set_structure(2, {}, SECTIONS[2])
    k.set_structure(4, {}, SECTIONS[4])
    k.assign_cm(201, 2, "forum")
    k.assign_cm(205, 2, "assign")
    k.assign_cm(401, 4, "quiz")
    k.assign_cm(402, 4, "assign")
    k.set_a1(105)
    k.set_preferences(useexperimentalui="0", displaymode="1")
    k.set_paul_session(SESSION)
    k.bind_a4(A4_URL)
    k.remember_link(P7_URL, Origin(rule="P4", course=1))
    k.remember_link(P7_URL_COURSE2, Origin(rule="P4", course=2))
    k.remember_link(P7_URL_WITHOUT_COURSE, Origin(rule="P11"))
    k.remember_link(P7_URL_FEEDBACK, Origin(rule="P5", course=1))
    k.remember_link(V1_URL, Origin(rule="P5", course=1))
    k.remember_link(V1_URL_FOREIGN, Origin(rule="P5", course=1))
    k.remember_link(V2_URL, Origin(rule="V1", course=1))
    k.remember_link(V3_URL, Origin(rule="V2", course=1))
    k.remember_link(V3_URL_DIFFERENT, Origin(rule="V1", course=1))
    k.remember_link(P7_URL_FROM_P3, Origin(rule="P3", course=1))
    k.remember_link(C7_URL, Origin(rule="C5"))
    k.remember_link(YT_LINK, Origin(rule="P5", course=1))
    k.remember_link(YT_EMBED_TEACHING, Origin(rule="P5", course=2))
    # §3.4 Q: attempt IDs from the P11 check_updates reply of this run, per quiz instance
    k.remember_attempts(1, 109, (5, 6))
    k.remember_attempts(4, 401, (7,))


def redirect_from(rule: str) -> Provenance:
    return Provenance(rule=rule, kind="location", chain=rule, hop=1)


@dataclass
class Case:
    name: str
    rule: str | None
    allowed: bool
    method: str
    url: str
    form: dict | None = None
    json: object = None
    unparsed: bytes | None = None  # Body as raw bytes (application/json), e.g. with duplicate keys
    headers: dict = field(default_factory=dict)
    course: int | None = None
    provenance: Provenance | None = None
    review: tuple[int, int] | None = None  # (cmid, attempt) of the quiz review a P7 request is bound to (D156)
    preparation: Callable[[Context], object] | None = None
    error: F | None = None

    def __str__(self) -> str:
        return self.name


def ok(name, rule, method, url, **kw) -> Case:
    return Case(name, rule, True, method, url, **kw)


def no(name, rule, error, method, url, **kw) -> Case:
    return Case(name, rule, False, method, url, error=error, **kw)


def batch(*elements, info=None, index=None):
    """P11 request: (methodname, args) → URL and JSON body."""
    names = [m for m, _ in elements]
    body = [
        {"index": (index[i] if index else i), "methodname": m, "args": a}
        for i, (m, a) in enumerate(elements)
    ]
    info = ",".join(names) if info is None else info
    return f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info={info}", body


def ytdlp(k: Context):
    return k.start_ytdlp(YT_LINK, course=1)


def ytdlp_with_medium(video=VIDEO_A, stop=False, restart=False):
    def preparation(k: Context):
        call = k.start_ytdlp(YT_LINK, course=1)
        k.remember_link(GV_URL, Origin(rule="Y2", call=call.id, video=video))
        if stop or restart:
            k.stop_ytdlp(call)
        if restart:
            k.start_ytdlp(YT_LINK, course=1)

    return preparation


def from_review(*urls, course=1, cmid=109, attempt=5, usage=USAGE, slots=(1, 2)):
    """The P12 reply of (course, cmid, attempt) in this run showed `urls`, one usage ID and these slots (D156)."""
    def preparation(k: Context):
        k.remember_review(course, cmid, attempt, usage, slots)
        for url in urls:
            k.remember_review_link(url, course, cmid, attempt)

    return preparation


def origin(url, rule="P4", course=1):
    return lambda k: k.remember_link(url, Origin(rule=rule, course=course))


def recorded(rule, course=None):
    return lambda k: k.record(rule, course)


def aborted(error):
    return lambda k: k.abort(error)


def preference(ux, dm):
    return lambda k: k.set_preferences(useexperimentalui=ux, displaymode=dm)


def _p11(name, args, **kw):
    url, body = batch((name, args))
    return url, body


GET_STATE = ("core_courseformat_get_state", {"courseid": 1})
CHECK_UPDATES = (
    "core_course_check_updates",
    {"courseid": 4, "tocheck": [{"contextlevel": "module", "id": 401, "since": 0}], "filter": ["configuration"]},
)
P11_ALLOWED = [
    ("core_course_get_enrolled_courses_by_timeline_classification", {"classification": "all", "limit": 0, "offset": 0, "sort": "fullname"}),
    ("core_courseformat_get_state", {"courseid": 4}),
    ("core_calendar_get_calendar_monthly_view", {"year": 2026, "month": 11, "day": 1, "courseid": 1, "includenavigation": False, "mini": False}),
    ("core_calendar_get_calendar_upcoming_view", {"courseid": 1}),
    ("mod_forum_get_discussion_posts", {"discussionid": 9, "sortby": "created", "sortdirection": "ASC", "includeinlineattachments": True}),
    ("core_user_get_user_preferences", {"name": "forum_displaymode"}),
    CHECK_UPDATES,
]
P11_REJECTED = [
    ("core_user_update_user_preferences", {"preferences": [{"type": "forum_displaymode", "value": "4"}]}),
    ("core_user_set_user_preferences", {"preferences": []}),
    ("gradereport_user_get_grade_items", {"courseid": 1}),
    ("core_course_get_updates_since", {"courseid": 1, "since": 0}),
    ("core_course_check_updates", {"courseid": 1, "tocheck": [{"contextlevel": "module", "id": 105, "since": 0}]}),
    ("core_course_check_updates", {"courseid": 1, "tocheck": [{"contextlevel": "module", "id": 105, "since": 0}], "filter": ["gradeitems"]}),
    ("core_user_get_user_preferences", {"name": "forum_displaymode", "userid": 2}),
    ("core_user_get_user_preferences", {"name": "auth_forcepasswordchange"}),
    ("core_courseformat_get_state", {"courseid": "abc"}),
    ("core_calendar_get_calendar_monthly_view", {"year": 2026, "month": 11, "day": 1, "courseid": 1, "includenavigation": True, "mini": False}),
]


def _check_updates(course, *cmids):
    return ("core_course_check_updates", {
        "courseid": course, "tocheck": [{"contextlevel": "module", "id": c, "since": 0} for c in cmids],
        "filter": ["configuration"]})


def _p11_cases():
    cases = []
    for name, args in P11_ALLOWED:
        url, body = batch((name, args))
        cases.append(ok(f"P11 {name}", "P11", "POST", url, json=body, course=1 if name == "mod_forum_get_discussion_posts" else None))
    url, body = batch(("core_course_get_enrolled_courses_by_timeline_classification",
                       {"classification": "allincludinghidden", "limit": 50, "offset": 0}))
    cases.append(ok("P11 Timeline allincludinghidden (D53)", "P11", "POST", url, json=body))
    url, body = batch(("core_course_get_enrolled_courses_by_timeline_classification",
                       {"classification": "hidden", "limit": 50, "offset": 0}))
    cases.append(no("P11 Timeline hidden bleibt gesperrt", "P11", F.BATCH_INVALID, "POST", url, json=body))
    url, body = batch(GET_STATE, CHECK_UPDATES)
    cases.append(ok("P11 Batch aus zwei erlaubten", "P11", "POST", url, json=body))
    url, body = batch(_check_updates(4, 401, 402))
    cases.append(ok("P11 check_updates quiz und assign des Kurses", "P11", "POST", url, json=body))
    for name, course, cmids in (
        ("unbekanntes Modul", 4, (401, 999)),
        ("Modul aus anderem Kurs", 4, (401, 105)),
        ("Modul vom Typ resource", 1, (105, 101)),
        ("Modul vom Typ forum", 2, (201,)),
        ("Kurs passt nicht", 1, (401,)),
    ):
        url, body = batch(_check_updates(course, *cmids))
        cases.append(no(f"P11 check_updates {name}", "P11", F.COURSE_ATTRIBUTION, "POST", url, json=body))
    for name, args in P11_REJECTED:
        url, body = batch((name, args))
        cases.append(no(f"P11 abgelehnt {name} {sorted(args)}", "P11", F.BATCH_INVALID, "POST", url, json=body))
    url, body = batch(GET_STATE, P11_REJECTED[0])
    cases.append(no("P11 Batch gemischt", "P11", F.BATCH_INVALID, "POST", url, json=body))
    url, body = batch(GET_STATE, CHECK_UPDATES, index=[0, 0])
    cases.append(no("P11 index doppelt", "P11", F.BATCH_INVALID, "POST", url, json=body))
    url, body = batch(GET_STATE, index=[1])
    cases.append(no("P11 index nicht ab 0", "P11", F.BATCH_INVALID, "POST", url, json=body))
    url, body = batch(GET_STATE, CHECK_UPDATES, info="core_courseformat_get_state")
    cases.append(no("P11 info passt nicht", "P11", F.BATCH_INVALID, "POST", url, json=body))
    url, body = batch(("core_courseformat_get_state", {"courseid": 1, "sesskey": SESSKEY}))
    cases.append(no("P11 sesskey im Body", "P11", F.SESSKEY_INADMISSIBLE, "POST", url, json=body))
    url, body = batch(GET_STATE)
    cases.append(no("P11 ohne sesskey", "P11", F.PARAMETER_MISSING, "POST", url.replace(f"sesskey={SESSKEY}&", ""), json=body))
    cases.append(no("P11 GET", "P11", F.POLICY_METHOD, "GET", url))
    url, body = batch(("mod_forum_get_discussion_posts", P11_ALLOWED[4][1]))
    cases.append(no("P11 Forumbeiträge Kurs lehrend", "P11", F.ROLE_MISSING, "POST", url, json=body, course=2))
    cases.append(no("P11 Forumbeiträge ohne Kurs", "P11", F.COURSE_ATTRIBUTION, "POST", url, json=body))
    url, body = batch(("core_calendar_get_calendar_upcoming_view", {"courseid": 2}))
    cases.append(no("P11 Kalender Kurs lehrend", "P11", F.ROLE_MISSING, "POST", url, json=body))
    url, body = batch(GET_STATE)
    cases.append(no("P11 lang im Body", "P11", F.LANG_INADMISSIBLE, "POST", url, json=[{"index": 0, "methodname": GET_STATE[0], "args": {"courseid": 1, "lang": "en"}}]))
    cases.append(no("P11 Abbruch", "P11", F.RUN_HALTED, "POST", url, json=body, preparation=aborted(F.LOGIN_FAILED)))
    return cases


P9_FORM = {
    "sesskey": SESSKEY,
    "_qf__core_calendar_export_form": "1",
    "events[exportevents]": "all",
    "period[timeperiod]": "custom",
    "export": "Export",
}
A3_FORM = {
    "ReturnUrl": "/IdentityServer/connect/authorize/callback?client_id=ClassicWeb",
    "CancelUrl": "/IdentityServer/connect/authorize/callback?client_id=ClassicWeb",
    "Username": "nutzer",
    "Password": "<PASSWORT>",
    "RememberLogin": "false",
    "button": "login",
    "__RequestVerificationToken": secrets.token_hex(16),
}
A1_URL = (
    f"{A}/IdentityServer/connect/authorize?client_id=ClassicWeb&scope=openid%20DSF%20email"
    f"&response_mode=query&response_type=code&redirect_uri={quote(LOGINCHECK, safe='')}"
)
C5_FORM = {
    "APPNAME": "CampusNet",
    "PRGNAME": "SCHEDULER_EXPORT_START",
    "ARGUMENTS": "sessionno,menuid,date",
    "sessionno": SESSION,
    "menuid": "000441",
    "month": "Y2026M11",
    "week": "0",
    "date": "Y2026M11",
}


def paul(prgname, menu, *further, session=SESSION):
    args = ",".join([f"-N{session}", f"-N{menu}", *further])
    return f"{C}?APPNAME=CampusNet&PRGNAME={prgname}&ARGUMENTS={args}"


C8_URL = paul("SCHEDULER", "000440", "-A", "-A", "-N1", f"-N{PERSON}", "-N0")
C9_ENTRY = paul("MONTH", "000440", "-A01.11.2026", "-A", f"-N{PERSON}")
C9_NEXT = paul("MONTH", "000440", "-A01.11.2026", "-AN", f"-N{PERSON}")
C9_PREV = paul("MONTH", "000440", "-A01.11.2026", "-AP", f"-N{PERSON}")
C10_URL = paul("MYMODULES", "000458", "")  # plan paul-modules: menu link form `-N<session>,-N000458,`
C11_THIRD = "418263590027315"
C11_BLOB = "AbC-9" * 85 + "x2-"  # 428 characters of [A-Za-z0-9-] as observed (L-MOD1)
C11_URL = paul("MODULEDETAILS", "000458", f"-N{C11_THIRD}", f"-A{C11_BLOB}")


def _p2_form(**extra):
    return {"username": "nutzer", "password": "<PASSWORT>", "logintoken": secrets.token_hex(16), "anchor": "", **extra}


CASES: list[Case] = [
    # §1.1 scheme, port, host, label
    no("http statt https", "P3", F.POLICY_SCHEMA, "GET", "http://panda.uni-paderborn.de/my/courses.php"),
    no("Port 8443", "P3", F.POLICY_PORT, "GET", "https://panda.uni-paderborn.de:8443/my/courses.php"),
    ok("Port 443 ausgeschrieben", "P3", "GET", "https://panda.uni-paderborn.de:443/my/courses.php"),
    ok("Port 443 mit Herkunft", "P7", "GET", P7_URL.replace("panda.uni-paderborn.de", "panda.uni-paderborn.de:443"), course=1),
    no("Port 443 mit Großschreibung", "P3", F.POLICY_URL, "GET", "https://PANDA.uni-paderborn.de:443/my/courses.php"),
    ok("Fragment wird nicht gesendet", "P3", "GET", "https://panda.uni-paderborn.de/my/courses.php#inhalt"),
    ok("P7 mit Fragment aus Herkunft ohne Fragment", "P7", "GET", P7_URL + "#page=2", course=1),
    no("IP-Adresse", None, F.POLICY_HOST, "GET", "https://131.234.0.1/my/courses.php"),
    no("Zugangsdaten in URL", "P3", F.POLICY_URL, "GET", "https://nutzer@panda.uni-paderborn.de/my/courses.php"),
    no("Label-Trick evilgooglevideo", None, F.POLICY_HOST, "GET", "https://evilgooglevideo.com/videoplayback?id=1", preparation=ytdlp),
    no("googlevideo ohne Label", None, F.POLICY_HOST, "GET", "https://googlevideo.com/videoplayback?id=1", preparation=ytdlp),
    no("Großschreibung Host", "P3", F.POLICY_URL, "GET", "https://PANDA.uni-paderborn.de/my/courses.php"),
    no("Punkt am Ende", None, F.POLICY_HOST, "GET", "https://panda.uni-paderborn.de./my/courses.php"),
    no("kein Fallback upb.de", None, F.POLICY_HOST, "GET", "https://panda.upb.de/my/courses.php"),
    no("fremder Host", None, F.POLICY_HOST, "GET", "https://example.org/"),
    # §1.2 methods
    no("PUT auf P4", "P4", F.POLICY_METHOD, "PUT", f"{P}/course/view.php?id=1", course=1),
    no("HEAD auf P4", "P4", F.POLICY_METHOD, "HEAD", f"{P}/course/view.php?id=1", course=1),
    no("DELETE auf P4", "P4", F.POLICY_METHOD, "DELETE", f"{P}/course/view.php?id=1", course=1),
    no("POST auf P4", "P4", F.POLICY_METHOD, "POST", f"{P}/course/view.php?id=1", course=1),
    # §1.3 path
    no("Pfad mit ..", "P3", F.POLICY_URL, "GET", f"{P}/course/../my/courses.php"),
    no("Pfad mit //", None, F.POLICY_PATH, "GET", f"{P}//my/courses.php"),
    no("Pfad %2e%2e", None, F.POLICY_PATH, "GET", f"{P}/%2e%2e/my/courses.php"),
    no("Prozentkodierung außerhalb pluginfile", None, F.POLICY_PATH, "GET", f"{P}/my/cour%73es.php"),
    no("pluginfile mit kodiertem ..", "P7", F.POLICY_PATH, "GET", f"{P}/pluginfile.php/55/mod_resource/content/%2e%2e/x.pdf", course=1),
    ok("P7 kodierter Dateiname", "P7", "GET", P7_URL, course=1),
    # §1.4 Parameter
    no("P4 unbekannter Parameter", "P4", F.PARAMETER_UNKNOWN, "GET", f"{P}/course/view.php?id=1&foo=2", course=1),
    no("P4 doppelter Parameter", "P4", F.PARAMETER_DUPLICATE, "GET", f"{P}/course/view.php?id=1&id=1", course=1),
    no("P4 Pflicht fehlt", "P4", F.PARAMETER_MISSING, "GET", f"{P}/course/view.php", course=1),
    no("P4 falscher Typ", "P4", F.PARAMETER_VALUE, "GET", f"{P}/course/view.php?id=abc", course=1),
    no("P4 Array-Name", "P4", F.PARAMETER_UNKNOWN, "GET", f"{P}/course/view.php?id=1&id[]=2", course=1),
    no("P2 Name in Query und Body", "P2", F.PARAMETER_CONFLICT, "POST", f"{P}/login/index.php?username=nutzer", form=_p2_form()),
    no("P9 doppelt im Body", "P9", F.PARAMETER_DUPLICATE, "POST", f"{P}/calendar/export.php", form={**P9_FORM, "export": ["Export", "Export"]}),
    # §1.5 sesskey
    no("sesskey in Query von P4", "P4", F.SESSKEY_INADMISSIBLE, "GET", f"{P}/course/view.php?id=1&sesskey={SESSKEY}", course=1),
    no("sesskey in GET P8", "P8", F.SESSKEY_INADMISSIBLE, "GET", f"{P}/calendar/export.php?sesskey={SESSKEY}"),
    # §1.8 cookies and Authorization to Y
    no("Cookie an Y1", "Y1", F.HEADER_INADMISSIBLE, "GET", YT_LINK, headers={"Cookie": "SID=" + secrets.token_hex(8)}, preparation=ytdlp),
    no("Authorization an Y1", "Y1", F.HEADER_INADMISSIBLE, "GET", YT_LINK, headers={"Authorization": "Bearer " + secrets.token_hex(8)}, preparation=ytdlp),
    no("Cookie an Y3", "Y3", F.HEADER_INADMISSIBLE, "GET", GV_URL, headers={"Cookie": "x=" + secrets.token_hex(8)}, preparation=ytdlp_with_medium()),
    no("Authorization an PANDA", "P3", F.HEADER_INADMISSIBLE, "GET", f"{P}/my/courses.php", headers={"Authorization": "Basic " + secrets.token_hex(8)}),
    no("Host-Header fremd", "P3", F.HEADER_INADMISSIBLE, "GET", f"{P}/my/courses.php", headers={"Host": "evil.example.org"}),
    no("Host-Header anderer Uni-Host", "P3", F.HEADER_INADMISSIBLE, "GET", f"{P}/my/courses.php", headers={"Host": "videos.uni-paderborn.de"}),
    no("Host-Header mit Port", "P3", F.HEADER_INADMISSIBLE, "GET", f"{P}/my/courses.php", headers={"Host": "panda.uni-paderborn.de:8443"}),
    no("Host-Header an Y1", "Y1", F.HEADER_INADMISSIBLE, "GET", YT_LINK, headers={"Host": "example.org"}, preparation=ytdlp),
    no("Host-Header an Y3", "Y3", F.HEADER_INADMISSIBLE, "GET", GV_URL, headers={"Host": "rr9---sn-x.googlevideo.com"}, preparation=ytdlp_with_medium()),
    no("Range an P4", "P4", F.HEADER_INADMISSIBLE, "GET", f"{P}/course/view.php?id=1", headers={"Range": "bytes=0-"}, course=1),
    # §1.11 lang
    no("lang in Query", "P4", F.LANG_INADMISSIBLE, "GET", f"{P}/course/view.php?id=1&lang=en", course=1),
    no("LANG in Query", "P4", F.LANG_INADMISSIBLE, "GET", f"{P}/course/view.php?id=1&LANG=en", course=1),
    no("lang im Body", "P2", F.LANG_INADMISSIBLE, "POST", f"{P}/login/index.php", form=_p2_form(lang="en")),
    no("lang bei Y1", "Y1", F.LANG_INADMISSIBLE, "GET", f"{YT_LINK}&lang=en", preparation=ytdlp),
    no("lang bei P13", "P13", F.LANG_INADMISSIBLE, "GET", f"{P}/grade/report/user/index.php?id=1&lang=en", course=1),
    # P1–P4, P8, W1, W2
    ok("P1 Loginseite", "P1", "GET", f"{P}/login/index.php"),
    no("P1 Zusatzparameter", "P1", F.PARAMETER_UNKNOWN, "GET", f"{P}/login/index.php?foo=1"),
    ok("P1 testsession als Redirect von P2", "P1", "GET", f"{P}/login/index.php?testsession=12", provenance=redirect_from("P2")),
    no("P1 testsession direkt", "P1", F.ONLY_AS_REDIRECT, "GET", f"{P}/login/index.php?testsession=12"),
    ok("P2 Login", "P2", "POST", f"{P}/login/index.php", form=_p2_form()),
    no("P2 Zusatzfeld", "P2", F.PARAMETER_UNKNOWN, "POST", f"{P}/login/index.php", form=_p2_form(rememberusername="1")),
    no("P2 anchor nicht leer", "P2", F.PARAMETER_VALUE, "POST", f"{P}/login/index.php", form=_p2_form(anchor="x")),
    no("P2 zweiter Login im Lauf", "P2", F.LOGIN_LIMIT, "POST", f"{P}/login/index.php", form=_p2_form(), preparation=recorded("P2")),
    ok("P3 Kursliste", "P3", "GET", f"{P}/my/courses.php"),
    no("P3 Zusatzparameter", "P3", F.PARAMETER_UNKNOWN, "GET", f"{P}/my/courses.php?x=1"),
    no("P3 nach Loginfehlschlag", "P3", F.RUN_HALTED, "GET", f"{P}/my/courses.php", preparation=aborted(F.LOGIN_FAILED)),
    no("P3 nach Passwortablauf", "P3", F.RUN_HALTED, "GET", f"{P}/my/courses.php", preparation=aborted(F.PASSWORD_EXPIRED)),
    ok("P4 Kursseite", "P4", "GET", f"{P}/course/view.php?id=1", course=1),
    no("P4 Kurs lehrend", "P4", F.ROLE_MISSING, "GET", f"{P}/course/view.php?id=2", course=2),
    no("P4 Kurs unklar", "P4", F.ROLE_MISSING, "GET", f"{P}/course/view.php?id=3", course=3),
    no("P4 Kurs ohne Rolle", "P4", F.ROLE_MISSING, "GET", f"{P}/course/view.php?id=4", course=4),
    no("P4 id passt nicht zum Kurs", "P4", F.COURSE_ATTRIBUTION, "GET", f"{P}/course/view.php?id=2", course=1),
    no("P4 ohne Kurs", "P4", F.COURSE_ATTRIBUTION, "GET", f"{P}/course/view.php?id=1"),
    ok("P8 Exportseite", "P8", "GET", f"{P}/calendar/export.php"),
    no("P8 Zusatzparameter", "P8", F.PARAMETER_UNKNOWN, "GET", f"{P}/calendar/export.php?x=1"),
    ok("W1 Termine", "W1", "GET", f"{W}/zv/3-3/studienorganisation/termine/"),
    no("W1 Zusatzparameter", "W1", F.PARAMETER_UNKNOWN, "GET", f"{W}/zv/3-3/studienorganisation/termine/?x=1"),
    no("W1 nach Loginfehlschlag", "W1", F.RUN_HALTED, "GET", f"{W}/zv/3-3/studienorganisation/termine/", preparation=aborted(F.LOGIN_FAILED)),
    ok("W2 Fristen", "W2", "GET", f"{W}/studium/paul-info/fristen-und-termine"),
    no("W2 falscher Pfad", None, F.POLICY_NO_RULE, "GET", f"{W}/studium/paul-info/fristen-und-termine/x"),
    no("W2 POST", "W2", F.POLICY_METHOD, "POST", f"{W}/studium/paul-info/fristen-und-termine"),
    # P5, S6, N-27
    ok("P5 resource redirect=1", "P5", "GET", f"{P}/mod/resource/view.php?id=101&redirect=1", course=1),
    ok("P5 resource", "P5", "GET", f"{P}/mod/resource/view.php?id=101", course=1),
    ok("P5 folder", "P5", "GET", f"{P}/mod/folder/view.php?id=102", course=1),
    ok("P5 page", "P5", "GET", f"{P}/mod/page/view.php?id=103", course=1),
    ok("P5 url", "P5", "GET", f"{P}/mod/url/view.php?id=104", course=1),
    ok("P5 assign mit A1", "P5", "GET", f"{P}/mod/assign/view.php?id=105", course=1),
    ok("P5 vimp", "P5", "GET", f"{P}/mod/vimp/view.php?id=106", course=1),
    no("P5 assign ohne A1", "P5", F.A1_MISSING, "GET", f"{P}/mod/assign/view.php?id=108", course=1),
    no("P5 assign mit action", "P5", F.PARAMETER_UNKNOWN, "GET", f"{P}/mod/assign/view.php?id=105&action=editsubmission", course=1),
    no("P5 assign Abgabekommentare", "P5", F.PARAMETER_UNKNOWN, "GET", f"{P}/mod/assign/view.php?id=105&action=viewpluginassignsubmission&nonjscomment=1", course=1),
    no("P5 quiz gesperrt", "P5", F.BLOCKED_D42, "GET", f"{P}/mod/quiz/view.php?id=109", course=1),
    no("P5 workshop gesperrt", "P5", F.BLOCKED_N27, "GET", f"{P}/mod/workshop/view.php?id=110", course=1),
    no("P5 vimp mit Zusatzparameter", "P5", F.PARAMETER_UNKNOWN, "GET", f"{P}/mod/vimp/view.php?id=106&x=1", course=1),
    no("P5 folder mit redirect", "P5", F.PARAMETER_UNKNOWN, "GET", f"{P}/mod/folder/view.php?id=102&redirect=1", course=1),
    no("P5 resource Kurs lehrend", "P5", F.ROLE_MISSING, "GET", f"{P}/mod/resource/view.php?id=201", course=2),
    no("P5 cm aus anderem Kurs", "P5", F.COURSE_ATTRIBUTION, "GET", f"{P}/mod/resource/view.php?id=201", course=1),
    no("P5 unbekannter Modultyp", None, F.POLICY_NO_RULE, "GET", f"{P}/mod/lesson/view.php?id=101", course=1),
    # Plan moodle-coverage §8 (MC14–MC16, MC30): section page, `url` with redirect=1, book print view
    ok("P4 Abschnittsseite", "P4", "GET", f"{P}/course/section.php?id=501", course=1),
    no("P4 Abschnitt fremde ID", "P4", F.COURSE_ATTRIBUTION, "GET", f"{P}/course/section.php?id=999", course=1),
    no("P4 Abschnitt anderer Kurs", "P4", F.COURSE_ATTRIBUTION, "GET", f"{P}/course/section.php?id=601", course=1),
    no("P4 Abschnitt ohne Kurs", "P4", F.COURSE_ATTRIBUTION, "GET", f"{P}/course/section.php?id=501"),
    no("P4 Abschnitt Kurs lehrend", "P4", F.ROLE_MISSING, "GET", f"{P}/course/section.php?id=601", course=2),
    no("P4 Abschnitt Kurs ohne Rolle", "P4", F.ROLE_MISSING, "GET", f"{P}/course/section.php?id=701", course=4),
    no("P4 Abschnitt mit edit", "P4", F.PARAMETER_UNKNOWN, "GET", f"{P}/course/section.php?id=501&edit=1", course=1),
    no("P4 Abschnitt mit sesskey", "P4", F.SESSKEY_INADMISSIBLE, "GET", f"{P}/course/section.php?id=501&sesskey={SESSKEY}", course=1),
    no("P4 Abschnitt mit Zusatzparameter", "P4", F.PARAMETER_UNKNOWN, "GET", f"{P}/course/section.php?id=501&section=1", course=1),
    no("P4 Abschnitt ohne id", "P4", F.PARAMETER_MISSING, "GET", f"{P}/course/section.php", course=1),
    ok("P5 url redirect=1", "P5", "GET", f"{P}/mod/url/view.php?id=104&redirect=1", course=1),
    no("P5 url redirect=2", "P5", F.PARAMETER_VALUE, "GET", f"{P}/mod/url/view.php?id=104&redirect=2", course=1),
    no("P5 url forceview", "P5", F.PARAMETER_UNKNOWN, "GET", f"{P}/mod/url/view.php?id=104&forceview=1", course=1),
    ok("P5 Buch-Druckansicht", "P5", "GET", f"{P}/mod/book/tool/print/index.php?id=111", course=1),
    no("P5 Buch-Druckansicht mit chapterid", "P5", F.PARAMETER_UNKNOWN, "GET", f"{P}/mod/book/tool/print/index.php?id=111&chapterid=5", course=1),
    no("P5 Buch-Druckansicht cm anderen Typs", "P5", F.COURSE_ATTRIBUTION, "GET", f"{P}/mod/book/tool/print/index.php?id=103", course=1),
    no("P5 Buch-Druckansicht anderer Kurs", "P5", F.COURSE_ATTRIBUTION, "GET", f"{P}/mod/book/tool/print/index.php?id=111", course=2),
    no("P5 Buch-Druckansicht ohne Rolle", "P5", F.ROLE_MISSING, "GET", f"{P}/mod/book/tool/print/index.php?id=401", course=4,
         preparation=lambda k: k.assign_cm(401, 4, "book")),
    *[
        no(f"nie abgerufen {path}", None, F.POLICY_NO_RULE, "GET", f"{P}{path}", course=1)
        for path in ("/mod/wiki/view.php?id=101", "/mod/lesson/view.php?id=101", "/mod/scorm/player.php?a=1",
                     "/mod/lti/launch.php?id=101", "/h5p/embed.php?url=x", "/mod/book/view.php?id=111",
                     "/mod/book/view.php?id=111&chapterid=5", "/course/mod.php?id=101", "/mod/chat/view.php?id=101")
    ],
    # P6, S2 (T-04) and course binding
    ok("P6 Präferenzen (0, 1)", "P6", "GET", f"{P}/mod/forum/view.php?id=107", course=1),
    ok("P6 mit Seite", "P6", "GET", f"{P}/mod/forum/view.php?id=107&p=2", course=1),
    no("P6 Präferenzen (1, 1)", "P6", F.FORUM_PREFERENCE, "GET", f"{P}/mod/forum/view.php?id=107", course=1, preparation=preference("1", "1")),
    no("P6 Präferenzen (0, 4)", "P6", F.FORUM_PREFERENCE, "GET", f"{P}/mod/forum/view.php?id=107", course=1, preparation=preference("0", "4")),
    no("P6 Präferenzen (1, 4)", "P6", F.FORUM_PREFERENCE, "GET", f"{P}/mod/forum/view.php?id=107", course=1, preparation=preference("1", "4")),
    *[
        no(f"P6 mit {name}", "P6", F.PARAMETER_UNKNOWN, "GET", f"{P}/mod/forum/view.php?id=107&{name}=1", course=1)
        for name in ("mode", "o", "s", "f", "page", "search", "showall")
    ],
    no("P6 negative Seite", "P6", F.PARAMETER_VALUE, "GET", f"{P}/mod/forum/view.php?id=107&p=-1", course=1),
    no("discuss.php", None, F.POLICY_FORBIDDEN, "GET", f"{P}/mod/forum/discuss.php?d=9"),
    no("P6 Forum aus Kurs 2 mit kurs=1", "P6", F.COURSE_ATTRIBUTION, "GET", f"{P}/mod/forum/view.php?id=201", course=1),
    no("P6 Forum ohne Zuordnung", "P6", F.COURSE_ATTRIBUTION, "GET", f"{P}/mod/forum/view.php?id=999", course=1),
    no("P6 Kurs lehrend", "P6", F.ROLE_MISSING, "GET", f"{P}/mod/forum/view.php?id=201", course=2),
    # P7, course binding
    ok("P7 mit Range", "P7", "GET", P7_URL, course=1, headers={"Range": "bytes=100-"}),
    ok("P7 Link aus P3-Antwort", "P7", "GET", P7_URL_FROM_P3, course=1),
    *[
        no(f"P7 Herkunft mit Regel {rule!r}", "P7", F.ORIGIN_MISSING, "GET", P7_URL_ORIGIN_CHECK, course=1,
             preparation=lambda k, rule=rule: k.remember_link(P7_URL_ORIGIN_CHECK, Origin(rule=rule, course=1)))
        for rule in (None, "X99", "P12", "C6")
    ],
    ok("P7 forcedownload", "P7", "GET", P7_URL + "?forcedownload=1", course=1, preparation=lambda k: k.remember_link(P7_URL + "?forcedownload=1", Origin(rule="P5", course=1))),
    no("P7 nur aus Kurs lehrend gemerkt", "P7", F.ROLE_MISSING, "GET", P7_URL_COURSE2, course=2),
    no("P7 nur aus Kurs unklar gemerkt", "P7", F.ROLE_MISSING, "GET", P7_URL_COURSE2, course=3, preparation=lambda k: k.remember_link(P7_URL_COURSE2, Origin(rule="P4", course=3))),
    no("P7 mit anderem Kurs angefragt", "P7", F.ORIGIN_MISSING, "GET", P7_URL_COURSE2, course=1),
    no("P7 Link ohne Kurs", "P7", F.ORIGIN_MISSING, "GET", P7_URL_WITHOUT_COURSE, course=1),
    # Plan moodle-coverage §6.4 (MC26, D238): `mod_<x>/intro` and `mod_book/chapter`, nothing else new
    *[
        ok(f"P7 {area}", "P7", "GET", f"{P}/pluginfile.php/57/{area}/0/bild.png", course=1,
           preparation=origin(f"{P}/pluginfile.php/57/{area}/0/bild.png"))
        for area in ("mod_url/intro", "mod_vimp/intro", "mod_book/chapter", "mod_book/intro", "mod_wiki/intro",
                     "mod_resource/intro")
    ],
    *[
        no(f"P7 {area} nicht erlaubt", "P7", F.POLICY_PATH, "GET", f"{P}/pluginfile.php/57/{area}/0/bild.png", course=1,
           preparation=origin(f"{P}/pluginfile.php/57/{area}/0/bild.png"))
        for area in ("mod_book/content", "mod_book/attachment", "user/icon", "contentbank/public", "block_html/content",
                     "mod_glossary/entry", "mod_url/content", "mod_/intro")
    ],
    # review round 1, MCR-R3: `mod_<x>` with `<x>` `[a-z][a-z0-9_]{0,30}` as in request-policy §2.1 P7
    no("P7 mod_h5pactivity/package nicht erlaubt", "P7", F.POLICY_PATH, "GET",
       f"{P}/pluginfile.php/57/mod_h5pactivity/package/0/a.h5p", course=1,
       preparation=origin(f"{P}/pluginfile.php/57/mod_h5pactivity/package/0/a.h5p")),
    ok("P7 mod_h5pactivity/intro", "P7", "GET", f"{P}/pluginfile.php/57/mod_h5pactivity/intro/0/a.png", course=1,
       preparation=origin(f"{P}/pluginfile.php/57/mod_h5pactivity/intro/0/a.png")),
    no("P7 mod_<x> mit 32 Zeichen", "P7", F.POLICY_PATH, "GET", f"{P}/pluginfile.php/57/mod_{'a' * 32}/intro/0/a.png",
       course=1, preparation=origin(f"{P}/pluginfile.php/57/mod_{'a' * 32}/intro/0/a.png")),
    ok("P7 mod_<x> mit 31 Zeichen", "P7", "GET", f"{P}/pluginfile.php/57/mod_{'a' * 31}/intro/0/a.png",
       course=1, preparation=origin(f"{P}/pluginfile.php/57/mod_{'a' * 31}/intro/0/a.png")),
    no("P7 Link ohne Kurs, ohne kurs-Angabe", "P7", F.COURSE_ATTRIBUTION, "GET", P7_URL_WITHOUT_COURSE),
    no("P7 ohne Herkunft", "P7", F.ORIGIN_MISSING, "GET", f"{P}/pluginfile.php/55/mod_resource/content/0/anders.pdf", course=1),
    no("P7 assignfeedback_editpdf", "P7", F.POLICY_PATH, "GET", P7_URL_FEEDBACK, course=1),
    no("P7 Zusatzparameter", "P7", F.PARAMETER_UNKNOWN, "GET", P7_URL + "?x=1", course=1),
    # P9, P10
    ok("P9 exakter Body", "P9", "POST", f"{P}/calendar/export.php", form=P9_FORM),
    no("P9 Zusatzfeld", "P9", F.PARAMETER_UNKNOWN, "POST", f"{P}/calendar/export.php", form={**P9_FORM, "events[exportevents]": "all", "generateurl": "1"}),
    no("P9 falscher Zeitraum", "P9", F.PARAMETER_VALUE, "POST", f"{P}/calendar/export.php", form={**P9_FORM, "period[timeperiod]": "recentupcoming"}),
    ok("P10 als Redirect von P9", "P10", "GET", f"{P}/calendar/export_execute.php?userid=7&authtoken={AUTHTOKEN}&preset_what=all&preset_time=custom", provenance=redirect_from("P9")),
    no("P10 direkt", "P10", F.ONLY_AS_REDIRECT, "GET", f"{P}/calendar/export_execute.php?userid=7&authtoken={AUTHTOKEN}&preset_what=all&preset_time=custom"),
    no("P10 als Redirect von P8", "P10", F.ONLY_AS_REDIRECT, "GET", f"{P}/calendar/export_execute.php?userid=7&authtoken={AUTHTOKEN}&preset_what=all&preset_time=custom", provenance=redirect_from("P8")),
    no("P10 Token kein Hex40", "P10", F.PARAMETER_VALUE, "GET", f"{P}/calendar/export_execute.php?userid=7&authtoken=xyz&preset_what=all&preset_time=custom", provenance=redirect_from("P9")),
    # P11
    *_p11_cases(),
    ok("P11 Rohbytes gültig", "P11", "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
       unparsed=b'[{"index":0,"methodname":"core_courseformat_get_state","args":{"courseid":1}}]'),
    no("P11 doppelter Schlüssel args", "P11", F.BODY_INVALID, "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
         unparsed=b'[{"index":0,"methodname":"core_courseformat_get_state","args":{"lang":"en"},"args":{"courseid":1}}]'),
    no("P11 doppelter Schlüssel in args", "P11", F.BODY_INVALID, "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
         unparsed=b'[{"index":0,"methodname":"core_courseformat_get_state","args":{"courseid":2,"courseid":1}}]'),
    no("P11 doppelter Schlüssel methodname", "P11", F.BODY_INVALID, "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
         unparsed=b'[{"index":0,"methodname":"core_user_update_user_preferences","methodname":"core_courseformat_get_state","args":{"courseid":1}}]'),
    no("P11 NaN", "P11", F.BODY_INVALID, "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
         unparsed=b'[{"index":0,"methodname":"core_courseformat_get_state","args":{"courseid":NaN}}]'),
    no("Y2 doppelter Schlüssel videoId", "Y2", F.BODY_INVALID, "POST", f"{YT}/youtubei/v1/player",
         unparsed=f'{{"videoId":"{VIDEO_B}","videoId":"{VIDEO_A}"}}'.encode(), preparation=ytdlp),
    # P12 (D141, §3.4 Q): only attempt IDs of this quiz from P11 of the same run
    ok("P12 Versuch aus P11", "P12", "GET", f"{P12_URL}?attempt=5&cmid=109&showall=1", course=1),
    ok("P12 zweiter Versuch aus P11", "P12", "GET", f"{P12_URL}?attempt=6&cmid=109&showall=1", course=1),
    no("P12 Versuch nicht aus P11", "P12", F.ORIGIN_MISSING, "GET", f"{P12_URL}?attempt=8&cmid=109&showall=1", course=1),
    no("P12 Versuch eines anderen Tests", "P12", F.ORIGIN_MISSING, "GET", f"{P12_URL}?attempt=7&cmid=109&showall=1", course=1),
    no("P12 andere cmid im Kurs", "P12", F.ORIGIN_MISSING, "GET", f"{P12_URL}?attempt=5&cmid=105&showall=1", course=1),
    no("P12 cmid ohne Zuordnung", "P12", F.COURSE_ATTRIBUTION, "GET", f"{P12_URL}?attempt=5&cmid=999&showall=1", course=1),
    no("P12 anderer Kurs", "P12", F.COURSE_ATTRIBUTION, "GET", f"{P12_URL}?attempt=5&cmid=109&showall=1", course=2),
    no("P12 ohne kurs", "P12", F.COURSE_ATTRIBUTION, "GET", f"{P12_URL}?attempt=5&cmid=109&showall=1"),
    no("P12 vor der Rolle", "P12", F.ROLE_MISSING, "GET", f"{P12_URL}?attempt=7&cmid=401&showall=1", course=4),
    no("P12 ohne showall", "P12", F.PARAMETER_MISSING, "GET", f"{P12_URL}?attempt=5&cmid=109", course=1),
    no("P12 showall=0", "P12", F.PARAMETER_VALUE, "GET", f"{P12_URL}?attempt=5&cmid=109&showall=0", course=1),
    no("P12 mit page", "P12", F.PARAMETER_UNKNOWN, "GET", f"{P12_URL}?attempt=5&cmid=109&showall=1&page=1", course=1),
    no("P12 mit sesskey", "P12", F.SESSKEY_INADMISSIBLE, "GET", f"{P12_URL}?attempt=5&cmid=109&showall=1&sesskey={SESSKEY}", course=1),
    no("P12 mit savingflags", "P12", F.PARAMETER_UNKNOWN, "GET", f"{P12_URL}?attempt=5&cmid=109&showall=1&savingflags=1", course=1),
    no("P12 mit lang", "P12", F.LANG_INADMISSIBLE, "GET", f"{P12_URL}?attempt=5&cmid=109&showall=1&lang=en", course=1),
    no("P12 doppeltes attempt", "P12", F.PARAMETER_DUPLICATE, "GET", f"{P12_URL}?attempt=5&attempt=6&cmid=109&showall=1", course=1),
    no("P12 POST", "P12", F.POLICY_METHOD, "POST", f"{P12_URL}?attempt=5&cmid=109&showall=1", course=1),
    no("P12 POST mit Flags", "P12", F.POLICY_METHOD, "POST", f"{P12_URL}?attempt=5&cmid=109",
         form={"savingflags": "1", "sesskey": SESSKEY}, course=1),
    no("P12 nicht als Herkunft für P7", "P7", F.ORIGIN_MISSING, "GET", P7_URL_FROM_P12, course=1,
         preparation=lambda k: k.remember_link(P7_URL_FROM_P12, Origin(rule="P12", course=1))),
    no("P12 nicht als Herkunft für V1", "V1", F.ORIGIN_MISSING, "GET", V1_URL_FROM_P12, course=1,
         preparation=lambda k: k.remember_link(V1_URL_FROM_P12, Origin(rule="P12", course=1))),
    # P7 with origin P12 (UD1, D156): only files of that review, bound to course, cmid, attempt, usage and slot
    *[
        ok(f"P7 aus P12 {name}{query}{' mit Range' if rng else ''}", "P7", "GET", url + query, course=1, review=REVIEW,
           headers={"Range": "bytes=0-"} if rng else {}, preparation=from_review(url + query))
        for name, url in (("Fragetext", RQ_TEXT), ("Antwortfeedback", RQ_ANSWER), ("Anhang", RQ_ATTACHMENT),
                          ("Gesamtfeedback", RQ_OVERALL))
        for query in ("", "?forcedownload=1")
        for rng in (False, True)
    ],
    ok("P7 aus P12 Gesamtfeedback bei zwei Nutzungs-IDs", "P7", "GET", RQ_OVERALL, course=1, review=REVIEW,
       preparation=from_review(RQ_OVERALL, usage=None)),
    # UD2: everything else stays rejected
    no("P7 aus P12 an Versuch B gebunden", "P7", F.ORIGIN_MISSING, "GET", RQ_TEXT, course=1, review=(109, 6),
         preparation=from_review(RQ_TEXT)),
    no("P7 aus P12 mit anderer cmid", "P7", F.ORIGIN_MISSING, "GET", RQ_TEXT, course=1, review=(105, 5),
         preparation=from_review(RQ_TEXT)),
    no("P7 aus P12 in anderem Kurs", "P7", F.ORIGIN_MISSING, "GET", RQ_TEXT, course=5, review=REVIEW,
         preparation=lambda k: (k.set_role(5, Role.STUDENT), from_review(RQ_TEXT)(k))),
    no("P7 aus P12 ohne Bindung", "P7", F.ORIGIN_MISSING, "GET", RQ_TEXT, course=1, preparation=from_review(RQ_TEXT)),
    no("P7 aus P12 ohne Bindung und Kurs", "P7", F.COURSE_ATTRIBUTION, "GET", RQ_TEXT, preparation=from_review(RQ_TEXT)),
    no("P7 aus P12 URL nicht in der Antwort", "P7", F.ORIGIN_MISSING, "GET", RQ_TEXT.replace("bild", "anders"),
         course=1, review=REVIEW, preparation=from_review(RQ_TEXT)),
    no("P7 aus P12 neuer Lauf ohne P12", "P7", F.ORIGIN_MISSING, "GET", RQ_TEXT, course=1, review=REVIEW),
    no("P7 aus P12 Rolle lehrend", "P7", F.ROLE_MISSING, "GET", RQ_TEXT, course=2, review=REVIEW,
         preparation=from_review(RQ_TEXT, course=2)),
    no("P7 aus P12 andere Nutzungs-ID", "P7", F.ORIGIN_MISSING, "GET", RQ_TEXT.replace(str(USAGE), "5485014"),
         course=1, review=REVIEW, preparation=from_review(RQ_TEXT.replace(str(USAGE), "5485014"))),
    no("P7 aus P12 Slot nicht gezeigt", "P7", F.ORIGIN_MISSING, "GET", RQ_TEXT.replace(f"{USAGE}/1/", f"{USAGE}/3/"),
         course=1, review=REVIEW, preparation=from_review(RQ_TEXT.replace(f"{USAGE}/1/", f"{USAGE}/3/"))),
    no("P7 aus P12 zwei Nutzungs-IDs", "P7", F.ORIGIN_MISSING, "GET", RQ_TEXT, course=1, review=REVIEW,
         preparation=from_review(RQ_TEXT, usage=None)),
    *[
        no(f"P7 aus P12 {name}", "P7", error, "GET", url, course=1, review=REVIEW, preparation=from_review(url))
        for name, error, url in (
            ("question/export", F.ORIGIN_MISSING, f"{P}/pluginfile.php/90/question/export/{USAGE}/1/fragen.xml"),
            ("preview", F.ORIGIN_MISSING, f"{P}/pluginfile.php/90/question/questiontext/preview/1/4711/bild.png"),
            ("qubaid nicht numerisch", F.ORIGIN_MISSING, f"{P}/pluginfile.php/90/question/questiontext/abc/1/4711/bild.png"),
            ("slot nicht numerisch", F.ORIGIN_MISSING, f"{P}/pluginfile.php/90/question/questiontext/{USAGE}/x/4711/bild.png"),
            ("qtype_ddimageortext", F.POLICY_PATH, f"{P}/pluginfile.php/90/qtype_ddimageortext/bgimage/{USAGE}/1/bild.png"),
            ("qtype_ddimageortext ohne Nutzung", F.POLICY_PATH, f"{P}/pluginfile.php/90/qtype_ddimageortext/bgimage/77/bild.png"),
            ("mod_resource", F.ORIGIN_MISSING, f"{P}/pluginfile.php/55/mod_resource/content/0/folien.pdf"),
            ("course", F.ORIGIN_MISSING, f"{P}/pluginfile.php/77/course/overviewfiles/bild.png"),
            ("mod_quiz anderer Bereich", F.ORIGIN_MISSING, f"{P}/pluginfile.php/91/mod_quiz/intro/0/x.pdf"),
            ("mod_quiz/feedback ohne Zahl", F.ORIGIN_MISSING, f"{P}/pluginfile.php/91/mod_quiz/feedback/x/gesamt.pdf"),
            ("assignfeedback_editpdf", F.POLICY_PATH, f"{P}/pluginfile.php/55/assignfeedback_editpdf/stamps/0/s.png"),
        )
    ],
    *[
        no(f"P7 aus P12 Query {query}", "P7", error, "GET", RQ_TEXT + query, course=1, review=REVIEW,
           preparation=from_review(RQ_TEXT + query))
        for query, error in (("?preview=thumb", F.PARAMETER_UNKNOWN), ("?time=1", F.PARAMETER_UNKNOWN),
                             ("?forcedownload=0", F.PARAMETER_VALUE),
                             ("?forcedownload=1&forcedownload=1", F.PARAMETER_DUPLICATE))
    ],
    no("V1 aus P12 nicht als Review-Datei", "V1", F.ORIGIN_MISSING, "GET", V1_URL_FROM_P12, course=1, review=REVIEW,
         preparation=from_review(V1_URL_FROM_P12)),
    # C6 blocked
    no("C6 gesperrt", "C6", F.BLOCKED_O6, "GET", paul("COURSEDETAILS", "000434")),
    # P13, S6
    ok("P13 nur id", "P13", "GET", f"{P}/grade/report/user/index.php?id=1", course=1),
    ok("P13 vor der Rolle", "P13", "GET", f"{P}/grade/report/user/index.php?id=4", course=4),
    no("P13 vor der Rolle zum zweiten Mal", "P13", F.ROLE_MISSING, "GET", f"{P}/grade/report/user/index.php?id=4", course=4, preparation=recorded("P13", 4)),
    no("P13 Kurs lehrend", "P13", F.ROLE_MISSING, "GET", f"{P}/grade/report/user/index.php?id=2", course=2),
    no("P13 userview", "P13", F.PARAMETER_UNKNOWN, "GET", f"{P}/grade/report/user/index.php?id=1&userview=1", course=1),
    no("P13 userid", "P13", F.PARAMETER_UNKNOWN, "GET", f"{P}/grade/report/user/index.php?id=1&userid=3", course=1),
    no("P13 group", "P13", F.PARAMETER_UNKNOWN, "GET", f"{P}/grade/report/user/index.php?id=1&group=3", course=1),
    no("grade/report/overview", None, F.POLICY_FORBIDDEN, "GET", f"{P}/grade/report/overview/index.php?id=1"),
    no("grade/report/index.php", None, F.POLICY_FORBIDDEN, "GET", f"{P}/grade/report/index.php?id=1"),
    # Prohibition list §2.1
    *[
        no(f"verboten {path}", None, F.POLICY_FORBIDDEN, method, f"{P}{path}")
        for method, path in (
            ("GET", "/mod/quiz/startattempt.php?cmid=109"),
            ("POST", "/mod/quiz/startattempt.php"),
            ("GET", "/mod/quiz/attempt.php?attempt=5"),
            ("POST", "/mod/quiz/processattempt.php"),
            ("GET", "/mod/quiz/summary.php?attempt=5"),
            ("GET", "/mod/quiz/attempt.php?attempt=5&cmid=109&page=0"),
            ("GET", "/mod/quiz/summary.php?attempt=5&cmid=109"),
            ("GET", "/mod/quiz/processattempt.php?attempt=5&cmid=109"),
            ("POST", "/question/toggleflag.php"),
            ("POST", "/comment/comment_ajax.php"),
            ("GET", "/login/logout.php"),
            ("GET", "/mod/folder/download_folder.php?id=102"),
        )
    ],
    no("POST review.php", "P12", F.POLICY_METHOD, "POST", f"{P}/mod/quiz/review.php?attempt=5&cmid=109", course=1),
    # V1–V3
    ok("V1 aus P5-vimp", "V1", "GET", V1_URL, course=1),
    *[
        ok(f"V1 aus {rule} (D237)", "V1", "GET", url, course=1, preparation=origin(url, rule))
        for rule, url in (("P4", f"{V}/media/embed?key={secrets.token_hex(16)}"),
                          ("P11", f"{V}/media/embed?key={secrets.token_hex(16)}&width=720"))
    ],
    no("V1 aus P13 nicht", "V1", F.ORIGIN_MISSING, "GET", V1_URL_FROM_P13, course=1, preparation=origin(V1_URL_FROM_P13, "P13")),
    ok("V2 aus V1", "V2", "GET", V2_URL, course=1),
    ok("V3 aus V2 mit Range", "V3", "GET", V3_URL, course=1, headers={"Range": "bytes=0-"}),
    ok("V3 unverändert mit weiterem Parameter", "V3", "GET", V3_URL_DIFFERENT, course=1),
    no("V3 doppelter Parameter", "V3", F.PARAMETER_DUPLICATE, "GET", V3_URL + "&token=x", course=1,
         preparation=lambda k: k.remember_link(V3_URL + "&token=x", Origin(rule="V2", course=1))),
    no("V1 fremder Parametername", "V1", F.PARAMETER_UNKNOWN, "GET", V1_URL_FOREIGN, course=1),
    no("V1 ohne Herkunft", "V1", F.ORIGIN_MISSING, "GET", f"{V}/media/embed?key={secrets.token_hex(16)}", course=1),
    no("V2 ohne Herkunft", "V2", F.ORIGIN_MISSING, "GET", f"{V}/media/playercomm?action=mediaview&context=embeded&id=1&token=t", course=1),
    no("V3 ohne Herkunft", "V3", F.ORIGIN_MISSING, "GET", f"{V}/getMedium/abc.mp4?format&token=t", course=1),
    no("V1 nach Loginfehlschlag", "V1", F.RUN_HALTED, "GET", V1_URL, course=1, preparation=aborted(F.LOGIN_FAILED)),
    # A1–A4, C1
    ok("A1 feste Parameter", "A1", "GET", A1_URL),
    no("A1 fremde client_id", "A1", F.PARAMETER_VALUE, "GET", A1_URL.replace("ClassicWeb", "Fremd")),
    no("A1 fremde redirect_uri", "A1", F.PARAMETER_VALUE, "GET", A1_URL.split("&redirect_uri=")[0] + "&redirect_uri=" + quote("https://example.org/cb", safe="")),
    ok("A2 Loginformular", "A2", "GET", f"{A}/IdentityServer/Account/Login?ReturnUrl={quote(A3_FORM['ReturnUrl'], safe='')}"),
    no("A2 fremde ReturnUrl", "A2", F.PARAMETER_VALUE, "GET", f"{A}/IdentityServer/Account/Login?ReturnUrl={quote('https://example.org/x', safe='')}"),
    ok("A3 RememberLogin=false", "A3", "POST", f"{A}/IdentityServer/Account/Login", form=A3_FORM),
    no("A3 RememberLogin=true", "A3", F.PARAMETER_VALUE, "POST", f"{A}/IdentityServer/Account/Login", form={**A3_FORM, "RememberLogin": "true"}),
    no("A3 RememberLogin doppelt", "A3", F.PARAMETER_DUPLICATE, "POST", f"{A}/IdentityServer/Account/Login", form={**A3_FORM, "RememberLogin": ["false", "false"]}),
    ok("A3 CancelUrl leer wie im beobachteten Formular (D380)", "A3", "POST", f"{A}/IdentityServer/Account/Login", form={**A3_FORM, "CancelUrl": ""}),
    no("A3 fremde CancelUrl", "A3", F.PARAMETER_VALUE, "POST", f"{A}/IdentityServer/Account/Login", form={**A3_FORM, "CancelUrl": "https://example.org/x"}),
    no("A3 zweiter Login im Lauf", "A3", F.LOGIN_LIMIT, "POST", f"{A}/IdentityServer/Account/Login", form=A3_FORM, preparation=recorded("A3")),
    ok("A4 als Redirect von A3", "A4", "GET", A4_URL, provenance=redirect_from("A3")),
    no("A4 mit fremdem Parameter", "A4", F.ORIGIN_MISSING, "GET", A4_URL + "&fremd=1", provenance=redirect_from("A3")),
    no("A4 mit verändertem Wert", "A4", F.ORIGIN_MISSING, "GET", A4_URL.replace("ClassicWeb", "Fremd"), provenance=redirect_from("A3")),
    no("A4 ohne Parameter", "A4", F.ORIGIN_MISSING, "GET", f"{A}/IdentityServer/connect/authorize/callback", provenance=redirect_from("A3")),
    no("A4 direkt", "A4", F.ONLY_AS_REDIRECT, "GET", f"{A}/IdentityServer/connect/authorize/callback?client_id=ClassicWeb"),
    ok("C1 als Redirect von A4", "C1", "GET", f"{LOGINCHECK}&code=c0de&scope=openid%20DSF&session_state=s1", provenance=redirect_from("A4")),
    no("C1 ohne A4", "C1", F.ONLY_AS_REDIRECT, "GET", f"{LOGINCHECK}&code=c0de&scope=openid%20DSF&session_state=s1"),
    no("C1 als Redirect von A1", "C1", F.ONLY_AS_REDIRECT, "GET", f"{LOGINCHECK}&code=c0de&scope=openid%20DSF&session_state=s1", provenance=redirect_from("A1")),
    # C2–C5, C7
    ok("C2 STARTPAGE_DISPATCH", "C2", "GET", paul("STARTPAGE_DISPATCH", "000434")),
    ok("C2 MLSSTART", "C2", "GET", paul("MLSSTART", "000434")),
    ok("C3 Prüfungen", "C3", "GET", paul("EXAMREGISTRATION", "000534")),
    ok("C3 Prüfungen anderes Semester", "C3", "GET", paul("EXAMREGISTRATION", "000534", "-N15178")),
    ok("C4 Exportseite", "C4", "GET", paul("SCHEDULER_EXPORT", "000441")),
    ok("C5 Export", "C5", "POST", C, form=C5_FORM),
    ok("C7 aus C5", "C7", "GET", C7_URL),
    no("C2 fremde Session-Nummer", "C2", F.PAUL_SESSION, "GET", paul("STARTPAGE_DISPATCH", "000434", session=FOREIGN_SESSION)),
    no("C2 falsche Menü-ID", "C2", F.PAUL_SESSION, "GET", paul("MLSSTART", "000019")),
    no("C3 fremdes Zusatzelement", "C3", F.PAUL_SESSION, "GET", paul("EXAMREGISTRATION", "000534", "-Xboese")),
    ok("C2 Zusatzelement aus PAUL-Weiterleitung", "C2", "GET", paul("STARTPAGE_DISPATCH", "000434", "-N0", "-Xfrei"),
       provenance=redirect_from("C1")),
    ok("C3 Zusatzelement aus PAUL-Link", "C3", "GET", paul("EXAMREGISTRATION", "000534", "-Xlink"),
       preparation=lambda k: k.remember_link(paul("EXAMREGISTRATION", "000534", "-Xlink"), Origin(rule="C2"))),
    no("C2 Zusatzelement aus Nicht-PAUL-Weiterleitung", "C2", F.PAUL_SESSION, "GET",
         paul("STARTPAGE_DISPATCH", "000434", "-Xfrei"), provenance=redirect_from("A4")),
    no("C4 ohne Sitzung im Kontext", "C4", F.PAUL_SESSION, "GET", paul("SCHEDULER_EXPORT", "000441"), preparation=lambda k: k.set_paul_session(FOREIGN_SESSION)),
    no("C2 Zusatzparameter", "C2", F.PARAMETER_UNKNOWN, "GET", paul("MLSSTART", "000434") + "&x=1"),
    no("C5 Zusatzfeld", "C5", F.PARAMETER_UNKNOWN, "POST", C, form={**C5_FORM, "extra": "1"}),
    no("C5 date ungleich month", "C5", F.PARAMETER_VALUE, "POST", C, form={**C5_FORM, "date": "Y2026M12"}),
    no("C5 fremde Session", "C5", F.PAUL_SESSION, "POST", C, form={**C5_FORM, "sessionno": FOREIGN_SESSION}),
    no("C7 ohne C5-Link", "C7", F.ORIGIN_MISSING, "GET", "https://paul.uni-paderborn.de/scripts/filetransfer.exe?" + secrets.token_hex(24)),
    # C8, C9 (plan paul-timetable-fallback D559): timetable pages only with ARGUMENTS unchanged from a link of this run
    ok("C8 Menülink aus C4", "C8", "GET", C8_URL, preparation=lambda k: k.remember_link(C8_URL, Origin(rule="C4"))),
    no("C8 ohne Link", "C8", F.ORIGIN_MISSING, "GET", C8_URL),
    no("C8 Link aus C2", "C8", F.ORIGIN_MISSING, "GET", C8_URL, preparation=lambda k: k.remember_link(C8_URL, Origin(rule="C2"))),
    *[no(f"C8 andere Form {name}", "C8", F.PARAMETER_VALUE, "GET", url, preparation=lambda k, url=url: k.remember_link(url, Origin(rule="C4")))
      for name, url in (("Arbeitswoche", paul("SCHEDULER", "000440", "-A", "-A", "-N1", f"-N{PERSON}", "-N1")),
                        ("Woche mit Datum", paul("SCHEDULER", "000440", "-A16.11.2026", "-A", "-N1", f"-N{PERSON}", "-N0")),
                        ("Tag", paul("SCHEDULER", "000440", "-A16.11.2026", "-A", "-N0", f"-N{PERSON}")),
                        ("anderes Menü", paul("SCHEDULER", "000534", "-A", "-A", "-N1", f"-N{PERSON}", "-N0")))],
    no("C8 fremde Sitzung", "C8", F.PAUL_SESSION, "GET", paul("SCHEDULER", "000440", "-A", "-A", "-N1", f"-N{PERSON}", "-N0", session=FOREIGN_SESSION),
       preparation=lambda k: k.remember_link(paul("SCHEDULER", "000440", "-A", "-A", "-N1", f"-N{PERSON}", "-N0", session=FOREIGN_SESSION), Origin(rule="C4"))),
    no("C8 als POST", "C8", F.POLICY_METHOD, "POST", C, form={"APPNAME": "CampusNet", "PRGNAME": "SCHEDULER", "ARGUMENTS": C8_URL.split("ARGUMENTS=")[1]}, preparation=lambda k: k.remember_link(C8_URL, Origin(rule="C4"))),
    ok("C9 Monat aus C8", "C9", "GET", C9_ENTRY, preparation=lambda k: k.remember_link(C9_ENTRY, Origin(rule="C8"))),
    ok("C9 weiter aus C9", "C9", "GET", C9_NEXT, preparation=lambda k: k.remember_link(C9_NEXT, Origin(rule="C9"))),
    ok("C9 zurück aus C9", "C9", "GET", C9_PREV, preparation=lambda k: k.remember_link(C9_PREV, Origin(rule="C9"))),
    no("C9 ohne Link", "C9", F.ORIGIN_MISSING, "GET", C9_NEXT),
    no("C9 Link aus C4", "C9", F.ORIGIN_MISSING, "GET", C9_ENTRY, preparation=lambda k: k.remember_link(C9_ENTRY, Origin(rule="C4"))),
    *[no(f"C9 andere Form {name}", "C9", F.PARAMETER_VALUE, "GET", url, preparation=lambda k, url=url: k.remember_link(url, Origin(rule="C8")))
      for name, url in (("nicht der Erste", paul("MONTH", "000440", "-A02.11.2026", "-A", f"-N{PERSON}")),
                        ("ohne Person", paul("MONTH", "000440", "-A01.11.2026", "-AN")),
                        ("Zusatzelement", paul("MONTH", "000440", "-A01.11.2026", "-AN", f"-N{PERSON}", "-N0")))],
    no("PAUL SCHEDULERPRINT verboten", None, F.POLICY_FORBIDDEN, "GET", paul("SCHEDULERPRINT", "000440", "-A16.11.2026", "-A", "-N1")),
    # C10, C11 (plan paul-modules D564): module overview without semester choice; details only via links of this run
    ok("C10 Modulübersicht", "C10", "GET", C10_URL),
    *[no(f"C10 andere Form {name}", "C10", F.PARAMETER_VALUE, "GET", url)
      for name, url in (("Semesterwahl", paul("MYMODULES", "000458", "-N9101")), ("Alle", paul("MYMODULES", "000458", "-N999")),
                        ("ohne Komma", paul("MYMODULES", "000458")))],
    no("C10 fremde Sitzung", "C10", F.PAUL_SESSION, "GET", paul("MYMODULES", "000458", "", session=FOREIGN_SESSION)),
    no("C10 als POST", "C10", F.POLICY_METHOD, "POST", C, form={"APPNAME": "CampusNet", "PRGNAME": "MYMODULES", "ARGUMENTS": "sessionno,menuno,semester",
                                                                "sessionno": SESSION, "menuno": "000458", "semester": "9101"}),
    ok("C11 Modul-Link aus C10", "C11", "GET", C11_URL, preparation=lambda k: k.remember_link(C11_URL, Origin(rule="C10"))),
    no("C11 ohne Link", "C11", F.ORIGIN_MISSING, "GET", C11_URL),
    no("C11 Link aus C11 (Schließen-Weg)", "C11", F.ORIGIN_MISSING, "GET", C11_URL, preparation=lambda k: k.remember_link(C11_URL, Origin(rule="C11"))),
    *[no(f"C11 andere Form {name}", "C11", F.PARAMETER_VALUE, "GET", url, preparation=lambda k, url=url: k.remember_link(url, Origin(rule="C10")))
      for name, url in (("Blob 15 Zeichen", paul("MODULEDETAILS", "000458", f"-N{C11_THIRD}", "-A" + C11_BLOB[:15])),
                        ("Blob 2049 Zeichen", paul("MODULEDETAILS", "000458", f"-N{C11_THIRD}", "-A" + ("a" * 2049))),
                        ("Blob mit Unterstrich", paul("MODULEDETAILS", "000458", f"-N{C11_THIRD}", "-A" + C11_BLOB[:-1] + "_")),
                        ("drittes Element 14 Ziffern", paul("MODULEDETAILS", "000458", f"-N{C11_THIRD[:14]}", f"-A{C11_BLOB}")),
                        ("Zusatzelement", paul("MODULEDETAILS", "000458", f"-N{C11_THIRD}", f"-A{C11_BLOB}", "-N0")),
                        ("anderes Menü", paul("MODULEDETAILS", "000534", f"-N{C11_THIRD}", f"-A{C11_BLOB}")))],
    ok("C11 Blob 2048 Zeichen", "C11", "GET", paul("MODULEDETAILS", "000458", f"-N{C11_THIRD}", "-A" + "a" * 2048),
       preparation=lambda k: k.remember_link(paul("MODULEDETAILS", "000458", f"-N{C11_THIRD}", "-A" + "a" * 2048), Origin(rule="C10"))),
    no("C11 als POST", "C11", F.POLICY_METHOD, "POST", C, form={"APPNAME": "CampusNet", "PRGNAME": "MODULEDETAILS", "ARGUMENTS": C11_URL.split("ARGUMENTS=")[1]},
       preparation=lambda k: k.remember_link(C11_URL, Origin(rule="C10"))),
    # the exception for the long `-A` element holds only for C11 (review PM-R2): same element elsewhere stays rejected
    no("C3 mit C11-Blob", "C3", F.PARAMETER_VALUE, "GET", paul("EXAMREGISTRATION", "000534", f"-A{C11_BLOB}"),
       preparation=lambda k: k.remember_link(paul("EXAMREGISTRATION", "000534", f"-A{C11_BLOB}"), Origin(rule="C10"))),
    no("C9 mit C11-Blob", "C9", F.PARAMETER_VALUE, "GET", paul("MONTH", "000440", f"-A{C11_BLOB}"),
       preparation=lambda k: k.remember_link(paul("MONTH", "000440", f"-A{C11_BLOB}"), Origin(rule="C8"))),
    no("PAUL COURSEDETAILS aus C11 gesperrt", "C6", F.BLOCKED_O6, "GET", paul("COURSEDETAILS", "000458", "-N0", "-N4711", "-N4712", "-N0", "-N0")),
    # D520 (paul-session): navigation headers of the browser on PAUL hosts; Referer only as one of the two origins
    ok("C2 mit Browser-Headern", "C2", "GET", paul("STARTPAGE_DISPATCH", "000434"), headers=PAUL_BROWSER),
    ok("C1 mit Referer paul-dsf", "C1", "GET", f"{LOGINCHECK}&code=c0de&scope=openid%20DSF&session_state=s1",
       provenance=redirect_from("A4"), headers={**PAUL_BROWSER, "Referer": "https://paul-dsf.uni-paderborn.de/"}),
    ok("A1 mit Accept-Language", "A1", "GET", A1_URL, headers={"Accept-Language": "en-GB,en;q=0.9"}),
    no("C2 Referer mit Pfad", "C2", F.HEADER_INADMISSIBLE, "GET", paul("MLSSTART", "000434"),
       headers={"Referer": paul("STARTPAGE_DISPATCH", "000434")}),
    no("C2 Referer fremder Ursprung", "C2", F.HEADER_INADMISSIBLE, "GET", paul("MLSSTART", "000434"),
       headers={"Referer": "https://panda.uni-paderborn.de/"}),
    no("Referer an PANDA", "P3", F.HEADER_INADMISSIBLE, "GET", f"{P}/my/courses.php", headers={"Referer": "https://paul.uni-paderborn.de/"}),
    no("Accept-Language an PANDA", "P3", F.HEADER_INADMISSIBLE, "GET", f"{P}/my/courses.php", headers={"Accept-Language": "en-GB,en;q=0.9"}),
    *[
        no(f"PAUL {prg} verboten", None, F.POLICY_FORBIDDEN, "GET", paul(prg, "000534"))
        for prg in ("REGEXAM", "EXAMUNREG", "EXAMDETAILS", "ACTION", "COURSEPREP", "EXTERNALPAGES", "LOGOUT")
    ],
    no("PAUL unbekannter PRGNAME", None, F.POLICY_NO_RULE, "GET", paul("IRGENDWAS", "000534")),
    no("PAUL APPNAME fremd", "C2", F.PARAMETER_VALUE, "GET", paul("MLSSTART", "000434").replace("CampusNet", "Anders")),
    # Y1–Y3
    ok("Y1 Watch-URL aus PANDA", "Y1", "GET", YT_LINK, preparation=ytdlp),
    ok("Y1 freie Parameter", "Y1", "GET", f"{YT_LINK}&bpctr=9999999999&has_verified=1", preparation=ytdlp),
    ok("Y1 Player-Skript", "Y1", "GET", f"{YT}/s/player/0a1b2c3d/player_ias.vflset/en_US/base.js", preparation=ytdlp),
    ok("Y2 Player-API", "Y2", "POST", f"{YT}/youtubei/v1/player?prettyPrint=false", json={"videoId": VIDEO_A, "context": {"client": {"clientName": "WEB"}}}, preparation=ytdlp),
    ok("Y3 Medien-URL mit Herkunft", "Y3", "GET", GV_URL, headers={"Range": "bytes=0-"}, preparation=ytdlp_with_medium()),
    no("Y1 embed", "Y1", F.POLICY_PATH, "GET", f"{YT}/embed/{VIDEO_A}", preparation=ytdlp),
    no("Y1 iframe_api", "Y1", F.POLICY_PATH, "GET", f"{YT}/iframe_api", preparation=ytdlp),
    no("Y1 generate_204", "Y1", F.POLICY_PATH, "GET", f"{YT}/generate_204", preparation=ytdlp),
    no("Y1 ytembeds", "Y1", F.POLICY_PATH, "GET", f"{YT}/s/_/ytembeds/_/js/x.js", preparation=ytdlp),
    no("Y1 anderes Video", "Y1", F.YTDLP_CALL_MISSING, "GET", f"{YT}/watch?v={VIDEO_B}", preparation=ytdlp),
    no("Y1 außerhalb eines Aufrufs", "Y1", F.YTDLP_CALL_MISSING, "GET", YT_LINK),
    no("Y2 log_event", None, F.POLICY_NO_RULE, "POST", f"{YT}/youtubei/v1/log_event", json={}, preparation=ytdlp),
    no("Y2 embedded_player", None, F.POLICY_NO_RULE, "POST", f"{YT}/youtubei/v1/embedded_player", json={}, preparation=ytdlp),
    no("Y2 resolve_url", None, F.POLICY_NO_RULE, "POST", f"{YT}/youtubei/v1/navigation/resolve_url", json={}, preparation=ytdlp),
    no("Y2 anderes Video", "Y2", F.YTDLP_CALL_MISSING, "POST", f"{YT}/youtubei/v1/player", json={"videoId": VIDEO_B}, preparation=ytdlp),
    no("Y2 auf m.youtube.com", None, F.POLICY_NO_RULE, "POST", "https://m.youtube.com/youtubei/v1/player", json={"videoId": VIDEO_A}, preparation=ytdlp),
    no("Y2 außerhalb eines Aufrufs", "Y2", F.YTDLP_CALL_MISSING, "POST", f"{YT}/youtubei/v1/player", json={"videoId": VIDEO_A}),
    no("googleads", None, F.POLICY_HOST, "GET", "https://googleads.g.doubleclick.net/pagead/id", preparation=ytdlp),
    no("yt3.ggpht.com", None, F.POLICY_HOST, "GET", "https://yt3.ggpht.com/a.jpg", preparation=ytdlp),
    no("jnn-pa GenerateIT", None, F.POLICY_HOST, "POST", "https://jnn-pa.googleapis.com/$rpc/GenerateIT", json={}, preparation=ytdlp),
    no("Y3 ohne Herkunft", "Y3", F.ORIGIN_MISSING, "GET", GV_URL, preparation=ytdlp),
    no("Y3 aus Aufruf X in Aufruf Y", "Y3", F.ORIGIN_MISSING, "GET", GV_URL, preparation=ytdlp_with_medium(restart=True)),
    no("Y3 für Video B im Aufruf für A", "Y3", F.ORIGIN_MISSING, "GET", GV_URL, preparation=ytdlp_with_medium(video=VIDEO_B)),
    no("Y3 nach beende_ytdlp", "Y3", F.YTDLP_CALL_MISSING, "GET", GV_URL, preparation=ytdlp_with_medium(stop=True)),
    no("Y3 anderer Pfad", None, F.POLICY_NO_RULE, "GET", GV_URL.replace("/videoplayback", "/initplayback"), preparation=ytdlp_with_medium()),
]

BLOCKED_IDS = {"C6"}


def build_request(case: Case):
    import httpx

    kwargs = {"headers": case.headers}
    if case.form is not None:
        kwargs["data"] = case.form
    if case.json is not None or case.unparsed is not None:
        kwargs["content"] = case.unparsed if case.unparsed is not None else json.dumps(case.json, separators=(",", ":")).encode()
        kwargs["headers"] = {**case.headers, "Content-Type": "application/json"}
    return httpx.Request(case.method, case.url, **kwargs)


def context_for(case: Case) -> Context:
    k = Context()
    base(k)
    if case.preparation is not None:
        case.preparation(k)
    return k
