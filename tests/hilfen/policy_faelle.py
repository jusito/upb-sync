"""Policy-Fälle nach Plan AP A §4.

Jeder Fall läuft zweimal: als Unit-Test von `policy.pruefe` und durch den
produktiven `PolicyClient` mit Test-Transport (Transportdelta 0 bei Ablehnung).
Secrets sind synthetisch und werden zur Laufzeit erzeugt.
"""

import json
import secrets
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import quote

from panda_sync.ausgabe.fehler import Fehler as F
from panda_sync.netz.kontext import Herkunft, Kontext, Rolle, Ursprung

P = "https://panda.uni-paderborn.de"
V = "https://videos.uni-paderborn.de"
A = "https://paul-dsf.uni-paderborn.de"
C = "https://paul.uni-paderborn.de/scripts/mgrqispi.dll"
W = "https://www.uni-paderborn.de"
YT = "https://www.youtube.com"

SITZUNG = "382915640017263"
FREMDE_SITZUNG = "382915640017264"
SESSKEY = secrets.token_hex(5)
AUTHTOKEN = secrets.token_hex(20)
VIDEO_A = "AbCdEfGhIj0"
VIDEO_B = "ZyXwVuTsRq9"

P7_URL = f"{P}/pluginfile.php/55/mod_resource/content/0/Blatt%201.pdf"
P7_URL_KURS2 = f"{P}/pluginfile.php/66/mod_resource/content/0/Folien.pdf"
P7_URL_OHNE_KURS = f"{P}/pluginfile.php/77/course/overviewfiles/bild.png"
P7_URL_FEEDBACK = f"{P}/pluginfile.php/55/assignfeedback_editpdf/stamps/0/stempel.png"
V1_URL = f"{V}/media/embed?key={secrets.token_hex(16)}&width=720&height=405&autoplay=false"
V1_URL_FREMD = f"{V}/media/embed?key={secrets.token_hex(16)}&fremd=1"
V3_URL_ANDERS = f"{V}/getMedium/{secrets.token_hex(16)}.mp4?format&token={secrets.token_hex(16)}&neu=1"
P7_URL_AUS_P3 = f"{P}/pluginfile.php/88/course/overviewfiles/kursbild.png"
P7_URL_HERKUNFT_PRUEFUNG = f"{P}/pluginfile.php/89/course/section/0/pruefung.pdf"
V2_URL = f"{V}/media/playercomm?action=mediaview&context=embeded&id=4711&token={secrets.token_hex(16)}"
V3_URL = f"{V}/getMedium/{secrets.token_hex(16)}.mp4?format&token={secrets.token_hex(16)}"
C7_URL = "https://paul.uni-paderborn.de/scripts/filetransfer.exe?" + secrets.token_hex(24)
YT_LINK = f"{YT}/watch?v={VIDEO_A}"
YT_EMBED_LEHREND = f"{YT}/embed/{VIDEO_B}"
GV_URL = f"https://rr1---sn-ab5l6nrs.googlevideo.com/videoplayback?expire=1&id=o-{secrets.token_hex(8)}&itag=18"
A4_URL = f"{A}/IdentityServer/connect/authorize/callback?client_id=ClassicWeb&response_type=code"
LOGINCHECK = f"{C}?APPNAME=CampusNet&PRGNAME=LOGINCHECK&ARGUMENTS=-N000000000000001,ids_mode&ids_mode=Y"


MODULE_KURS1 = {101: "resource", 102: "folder", 103: "page", 104: "url", 105: "assign", 106: "vimp",
                107: "forum", 108: "assign", 109: "quiz", 110: "workshop"}


def basis(k: Kontext) -> None:
    """Typischer Laufzustand: Kurs 1 studierend, 2 lehrend, 3 unklar, 4 noch ohne Rolle."""
    k.setze_rolle(1, Rolle.STUDIEREND)
    k.setze_rolle(2, Rolle.LEHREND)
    k.setze_rolle(3, Rolle.UNKLAR)
    for cmid, typ in MODULE_KURS1.items():
        k.ordne_cm_zu(cmid, 1, typ)
    k.ordne_cm_zu(201, 2, "forum")
    k.ordne_cm_zu(205, 2, "assign")
    k.ordne_cm_zu(401, 4, "quiz")
    k.ordne_cm_zu(402, 4, "assign")
    k.setze_a1(105)
    k.setze_praeferenzen(useexperimentalui="0", displaymode="1")
    k.setze_paul_sitzung(SITZUNG)
    k.binde_a4(A4_URL)
    k.merke_link(P7_URL, Herkunft(regel="P4", kurs=1))
    k.merke_link(P7_URL_KURS2, Herkunft(regel="P4", kurs=2))
    k.merke_link(P7_URL_OHNE_KURS, Herkunft(regel="P11"))
    k.merke_link(P7_URL_FEEDBACK, Herkunft(regel="P5", kurs=1))
    k.merke_link(V1_URL, Herkunft(regel="P5", kurs=1))
    k.merke_link(V1_URL_FREMD, Herkunft(regel="P5", kurs=1))
    k.merke_link(V2_URL, Herkunft(regel="V1", kurs=1))
    k.merke_link(V3_URL, Herkunft(regel="V2", kurs=1))
    k.merke_link(V3_URL_ANDERS, Herkunft(regel="V1", kurs=1))
    k.merke_link(P7_URL_AUS_P3, Herkunft(regel="P3", kurs=1))
    k.merke_link(C7_URL, Herkunft(regel="C5"))
    k.merke_link(YT_LINK, Herkunft(regel="P5", kurs=1))
    k.merke_link(YT_EMBED_LEHREND, Herkunft(regel="P5", kurs=2))


def redirect_von(regel: str) -> Ursprung:
    return Ursprung(regel=regel, art="location", kette=regel, sprung=1)


@dataclass
class Fall:
    name: str
    regel: str | None
    erlaubt: bool
    methode: str
    url: str
    form: dict | None = None
    json: object = None
    roh: bytes | None = None  # Body als Rohbytes (application/json), z. B. mit doppelten Schlüsseln
    headers: dict = field(default_factory=dict)
    kurs: int | None = None
    ursprung: Ursprung | None = None
    vorbereitung: Callable[[Kontext], object] | None = None
    fehler: F | None = None

    def __str__(self) -> str:
        return self.name


def ok(name, regel, methode, url, **kw) -> Fall:
    return Fall(name, regel, True, methode, url, **kw)


def nein(name, regel, fehler, methode, url, **kw) -> Fall:
    return Fall(name, regel, False, methode, url, fehler=fehler, **kw)


def batch(*elemente, info=None, index=None):
    """P11-Request: (methodname, args) → URL und JSON-Body."""
    namen = [m for m, _ in elemente]
    body = [
        {"index": (index[i] if index else i), "methodname": m, "args": a}
        for i, (m, a) in enumerate(elemente)
    ]
    info = ",".join(namen) if info is None else info
    return f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info={info}", body


def ytdlp(k: Kontext):
    return k.starte_ytdlp(YT_LINK, kurs=1)


def ytdlp_mit_medium(video=VIDEO_A, beenden=False, neu_starten=False):
    def vorbereitung(k: Kontext):
        aufruf = k.starte_ytdlp(YT_LINK, kurs=1)
        k.merke_link(GV_URL, Herkunft(regel="Y2", aufruf=aufruf.id, video=video))
        if beenden or neu_starten:
            k.beende_ytdlp(aufruf)
        if neu_starten:
            k.starte_ytdlp(YT_LINK, kurs=1)

    return vorbereitung


def vermerkt(regel, kurs=None):
    return lambda k: k.vermerke(regel, kurs)


def abgebrochen(fehler):
    return lambda k: k.abbrechen(fehler)


def praeferenz(ux, dm):
    return lambda k: k.setze_praeferenzen(useexperimentalui=ux, displaymode=dm)


def _p11(name, args, **kw):
    url, body = batch((name, args))
    return url, body


GET_STATE = ("core_courseformat_get_state", {"courseid": 1})
CHECK_UPDATES = (
    "core_course_check_updates",
    {"courseid": 4, "tocheck": [{"contextlevel": "module", "id": 401, "since": 0}], "filter": ["configuration"]},
)
P11_ERLAUBT = [
    ("core_course_get_enrolled_courses_by_timeline_classification", {"classification": "all", "limit": 0, "offset": 0, "sort": "fullname"}),
    ("core_courseformat_get_state", {"courseid": 4}),
    ("core_calendar_get_calendar_monthly_view", {"year": 2026, "month": 11, "day": 1, "courseid": 1, "includenavigation": False, "mini": False}),
    ("core_calendar_get_calendar_upcoming_view", {"courseid": 1}),
    ("mod_forum_get_discussion_posts", {"discussionid": 9, "sortby": "created", "sortdirection": "ASC", "includeinlineattachments": True}),
    ("core_user_get_user_preferences", {"name": "forum_displaymode"}),
    CHECK_UPDATES,
]
P11_ABGELEHNT = [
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


def _check_updates(kurs, *cmids):
    return ("core_course_check_updates", {
        "courseid": kurs, "tocheck": [{"contextlevel": "module", "id": c, "since": 0} for c in cmids],
        "filter": ["configuration"]})


def _p11_faelle():
    faelle = []
    for name, args in P11_ERLAUBT:
        url, body = batch((name, args))
        faelle.append(ok(f"P11 {name}", "P11", "POST", url, json=body, kurs=1 if name == "mod_forum_get_discussion_posts" else None))
    url, body = batch(("core_course_get_enrolled_courses_by_timeline_classification",
                       {"classification": "allincludinghidden", "limit": 50, "offset": 0}))
    faelle.append(ok("P11 Timeline allincludinghidden (D53)", "P11", "POST", url, json=body))
    url, body = batch(("core_course_get_enrolled_courses_by_timeline_classification",
                       {"classification": "hidden", "limit": 50, "offset": 0}))
    faelle.append(nein("P11 Timeline hidden bleibt gesperrt", "P11", F.BATCH_UNGUELTIG, "POST", url, json=body))
    url, body = batch(GET_STATE, CHECK_UPDATES)
    faelle.append(ok("P11 Batch aus zwei erlaubten", "P11", "POST", url, json=body))
    url, body = batch(_check_updates(4, 401, 402))
    faelle.append(ok("P11 check_updates quiz und assign des Kurses", "P11", "POST", url, json=body))
    for name, kurs, cmids in (
        ("unbekanntes Modul", 4, (401, 999)),
        ("Modul aus anderem Kurs", 4, (401, 105)),
        ("Modul vom Typ resource", 1, (105, 101)),
        ("Modul vom Typ forum", 2, (201,)),
        ("Kurs passt nicht", 1, (401,)),
    ):
        url, body = batch(_check_updates(kurs, *cmids))
        faelle.append(nein(f"P11 check_updates {name}", "P11", F.KURS_ZUORDNUNG, "POST", url, json=body))
    for name, args in P11_ABGELEHNT:
        url, body = batch((name, args))
        faelle.append(nein(f"P11 abgelehnt {name} {sorted(args)}", "P11", F.BATCH_UNGUELTIG, "POST", url, json=body))
    url, body = batch(GET_STATE, P11_ABGELEHNT[0])
    faelle.append(nein("P11 Batch gemischt", "P11", F.BATCH_UNGUELTIG, "POST", url, json=body))
    url, body = batch(GET_STATE, CHECK_UPDATES, index=[0, 0])
    faelle.append(nein("P11 index doppelt", "P11", F.BATCH_UNGUELTIG, "POST", url, json=body))
    url, body = batch(GET_STATE, index=[1])
    faelle.append(nein("P11 index nicht ab 0", "P11", F.BATCH_UNGUELTIG, "POST", url, json=body))
    url, body = batch(GET_STATE, CHECK_UPDATES, info="core_courseformat_get_state")
    faelle.append(nein("P11 info passt nicht", "P11", F.BATCH_UNGUELTIG, "POST", url, json=body))
    url, body = batch(("core_courseformat_get_state", {"courseid": 1, "sesskey": SESSKEY}))
    faelle.append(nein("P11 sesskey im Body", "P11", F.SESSKEY_UNZULAESSIG, "POST", url, json=body))
    url, body = batch(GET_STATE)
    faelle.append(nein("P11 ohne sesskey", "P11", F.PARAMETER_FEHLT, "POST", url.replace(f"sesskey={SESSKEY}&", ""), json=body))
    faelle.append(nein("P11 GET", "P11", F.POLICY_METHODE, "GET", url))
    url, body = batch(("mod_forum_get_discussion_posts", P11_ERLAUBT[4][1]))
    faelle.append(nein("P11 Forumbeiträge Kurs lehrend", "P11", F.ROLLE_FEHLT, "POST", url, json=body, kurs=2))
    faelle.append(nein("P11 Forumbeiträge ohne Kurs", "P11", F.KURS_ZUORDNUNG, "POST", url, json=body))
    url, body = batch(("core_calendar_get_calendar_upcoming_view", {"courseid": 2}))
    faelle.append(nein("P11 Kalender Kurs lehrend", "P11", F.ROLLE_FEHLT, "POST", url, json=body))
    url, body = batch(GET_STATE)
    faelle.append(nein("P11 lang im Body", "P11", F.LANG_UNZULAESSIG, "POST", url, json=[{"index": 0, "methodname": GET_STATE[0], "args": {"courseid": 1, "lang": "en"}}]))
    faelle.append(nein("P11 Abbruch", "P11", F.LAUF_ABGEBROCHEN, "POST", url, json=body, vorbereitung=abgebrochen(F.LOGIN_FEHLGESCHLAGEN)))
    return faelle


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
    "sessionno": SITZUNG,
    "menuid": "000441",
    "month": "Y2026M11",
    "week": "0",
    "date": "Y2026M11",
}


def paul(prgname, menue, *weitere, sitzung=SITZUNG):
    args = ",".join([f"-N{sitzung}", f"-N{menue}", *weitere])
    return f"{C}?APPNAME=CampusNet&PRGNAME={prgname}&ARGUMENTS={args}"


def _p2_form(**extra):
    return {"username": "nutzer", "password": "<PASSWORT>", "logintoken": secrets.token_hex(16), "anchor": "", **extra}


FAELLE: list[Fall] = [
    # §1.1 Schema, Port, Host, Label
    nein("http statt https", "P3", F.POLICY_SCHEMA, "GET", "http://panda.uni-paderborn.de/my/courses.php"),
    nein("Port 8443", "P3", F.POLICY_PORT, "GET", "https://panda.uni-paderborn.de:8443/my/courses.php"),
    ok("Port 443 ausgeschrieben", "P3", "GET", "https://panda.uni-paderborn.de:443/my/courses.php"),
    ok("Port 443 mit Herkunft", "P7", "GET", P7_URL.replace("panda.uni-paderborn.de", "panda.uni-paderborn.de:443"), kurs=1),
    nein("Port 443 mit Großschreibung", "P3", F.POLICY_URL, "GET", "https://PANDA.uni-paderborn.de:443/my/courses.php"),
    ok("Fragment wird nicht gesendet", "P3", "GET", "https://panda.uni-paderborn.de/my/courses.php#inhalt"),
    ok("P7 mit Fragment aus Herkunft ohne Fragment", "P7", "GET", P7_URL + "#page=2", kurs=1),
    nein("IP-Adresse", None, F.POLICY_HOST, "GET", "https://131.234.0.1/my/courses.php"),
    nein("Zugangsdaten in URL", "P3", F.POLICY_URL, "GET", "https://nutzer@panda.uni-paderborn.de/my/courses.php"),
    nein("Label-Trick evilgooglevideo", None, F.POLICY_HOST, "GET", "https://evilgooglevideo.com/videoplayback?id=1", vorbereitung=ytdlp),
    nein("googlevideo ohne Label", None, F.POLICY_HOST, "GET", "https://googlevideo.com/videoplayback?id=1", vorbereitung=ytdlp),
    nein("Großschreibung Host", "P3", F.POLICY_URL, "GET", "https://PANDA.uni-paderborn.de/my/courses.php"),
    nein("Punkt am Ende", None, F.POLICY_HOST, "GET", "https://panda.uni-paderborn.de./my/courses.php"),
    nein("kein Fallback upb.de", None, F.POLICY_HOST, "GET", "https://panda.upb.de/my/courses.php"),
    nein("fremder Host", None, F.POLICY_HOST, "GET", "https://example.org/"),
    # §1.2 Methoden
    nein("PUT auf P4", "P4", F.POLICY_METHODE, "PUT", f"{P}/course/view.php?id=1", kurs=1),
    nein("HEAD auf P4", "P4", F.POLICY_METHODE, "HEAD", f"{P}/course/view.php?id=1", kurs=1),
    nein("DELETE auf P4", "P4", F.POLICY_METHODE, "DELETE", f"{P}/course/view.php?id=1", kurs=1),
    nein("POST auf P4", "P4", F.POLICY_METHODE, "POST", f"{P}/course/view.php?id=1", kurs=1),
    # §1.3 Pfad
    nein("Pfad mit ..", "P3", F.POLICY_URL, "GET", f"{P}/course/../my/courses.php"),
    nein("Pfad mit //", None, F.POLICY_PFAD, "GET", f"{P}//my/courses.php"),
    nein("Pfad %2e%2e", None, F.POLICY_PFAD, "GET", f"{P}/%2e%2e/my/courses.php"),
    nein("Prozentkodierung außerhalb pluginfile", None, F.POLICY_PFAD, "GET", f"{P}/my/cour%73es.php"),
    nein("pluginfile mit kodiertem ..", "P7", F.POLICY_PFAD, "GET", f"{P}/pluginfile.php/55/mod_resource/content/%2e%2e/x.pdf", kurs=1),
    ok("P7 kodierter Dateiname", "P7", "GET", P7_URL, kurs=1),
    # §1.4 Parameter
    nein("P4 unbekannter Parameter", "P4", F.PARAMETER_UNBEKANNT, "GET", f"{P}/course/view.php?id=1&foo=2", kurs=1),
    nein("P4 doppelter Parameter", "P4", F.PARAMETER_DOPPELT, "GET", f"{P}/course/view.php?id=1&id=1", kurs=1),
    nein("P4 Pflicht fehlt", "P4", F.PARAMETER_FEHLT, "GET", f"{P}/course/view.php", kurs=1),
    nein("P4 falscher Typ", "P4", F.PARAMETER_WERT, "GET", f"{P}/course/view.php?id=abc", kurs=1),
    nein("P4 Array-Name", "P4", F.PARAMETER_UNBEKANNT, "GET", f"{P}/course/view.php?id=1&id[]=2", kurs=1),
    nein("P2 Name in Query und Body", "P2", F.PARAMETER_KONFLIKT, "POST", f"{P}/login/index.php?username=nutzer", form=_p2_form()),
    nein("P9 doppelt im Body", "P9", F.PARAMETER_DOPPELT, "POST", f"{P}/calendar/export.php", form={**P9_FORM, "export": ["Export", "Export"]}),
    # §1.5 sesskey
    nein("sesskey in Query von P4", "P4", F.SESSKEY_UNZULAESSIG, "GET", f"{P}/course/view.php?id=1&sesskey={SESSKEY}", kurs=1),
    nein("sesskey in GET P8", "P8", F.SESSKEY_UNZULAESSIG, "GET", f"{P}/calendar/export.php?sesskey={SESSKEY}"),
    # §1.8 Cookies und Authorization an Y
    nein("Cookie an Y1", "Y1", F.HEADER_UNZULAESSIG, "GET", YT_LINK, headers={"Cookie": "SID=" + secrets.token_hex(8)}, vorbereitung=ytdlp),
    nein("Authorization an Y1", "Y1", F.HEADER_UNZULAESSIG, "GET", YT_LINK, headers={"Authorization": "Bearer " + secrets.token_hex(8)}, vorbereitung=ytdlp),
    nein("Cookie an Y3", "Y3", F.HEADER_UNZULAESSIG, "GET", GV_URL, headers={"Cookie": "x=" + secrets.token_hex(8)}, vorbereitung=ytdlp_mit_medium()),
    nein("Authorization an PANDA", "P3", F.HEADER_UNZULAESSIG, "GET", f"{P}/my/courses.php", headers={"Authorization": "Basic " + secrets.token_hex(8)}),
    nein("Host-Header fremd", "P3", F.HEADER_UNZULAESSIG, "GET", f"{P}/my/courses.php", headers={"Host": "evil.example.org"}),
    nein("Host-Header anderer Uni-Host", "P3", F.HEADER_UNZULAESSIG, "GET", f"{P}/my/courses.php", headers={"Host": "videos.uni-paderborn.de"}),
    nein("Host-Header mit Port", "P3", F.HEADER_UNZULAESSIG, "GET", f"{P}/my/courses.php", headers={"Host": "panda.uni-paderborn.de:8443"}),
    nein("Host-Header an Y1", "Y1", F.HEADER_UNZULAESSIG, "GET", YT_LINK, headers={"Host": "example.org"}, vorbereitung=ytdlp),
    nein("Host-Header an Y3", "Y3", F.HEADER_UNZULAESSIG, "GET", GV_URL, headers={"Host": "rr9---sn-x.googlevideo.com"}, vorbereitung=ytdlp_mit_medium()),
    nein("Range an P4", "P4", F.HEADER_UNZULAESSIG, "GET", f"{P}/course/view.php?id=1", headers={"Range": "bytes=0-"}, kurs=1),
    # §1.11 lang
    nein("lang in Query", "P4", F.LANG_UNZULAESSIG, "GET", f"{P}/course/view.php?id=1&lang=en", kurs=1),
    nein("LANG in Query", "P4", F.LANG_UNZULAESSIG, "GET", f"{P}/course/view.php?id=1&LANG=en", kurs=1),
    nein("lang im Body", "P2", F.LANG_UNZULAESSIG, "POST", f"{P}/login/index.php", form=_p2_form(lang="en")),
    nein("lang bei Y1", "Y1", F.LANG_UNZULAESSIG, "GET", f"{YT_LINK}&lang=en", vorbereitung=ytdlp),
    nein("lang bei P13", "P13", F.LANG_UNZULAESSIG, "GET", f"{P}/grade/report/user/index.php?id=1&lang=en", kurs=1),
    # P1–P4, P8, W1, W2
    ok("P1 Loginseite", "P1", "GET", f"{P}/login/index.php"),
    nein("P1 Zusatzparameter", "P1", F.PARAMETER_UNBEKANNT, "GET", f"{P}/login/index.php?foo=1"),
    ok("P1 testsession als Redirect von P2", "P1", "GET", f"{P}/login/index.php?testsession=12", ursprung=redirect_von("P2")),
    nein("P1 testsession direkt", "P1", F.NUR_ALS_REDIRECT, "GET", f"{P}/login/index.php?testsession=12"),
    ok("P2 Login", "P2", "POST", f"{P}/login/index.php", form=_p2_form()),
    nein("P2 Zusatzfeld", "P2", F.PARAMETER_UNBEKANNT, "POST", f"{P}/login/index.php", form=_p2_form(rememberusername="1")),
    nein("P2 anchor nicht leer", "P2", F.PARAMETER_WERT, "POST", f"{P}/login/index.php", form=_p2_form(anchor="x")),
    nein("P2 zweiter Login im Lauf", "P2", F.LOGIN_LIMIT, "POST", f"{P}/login/index.php", form=_p2_form(), vorbereitung=vermerkt("P2")),
    ok("P3 Kursliste", "P3", "GET", f"{P}/my/courses.php"),
    nein("P3 Zusatzparameter", "P3", F.PARAMETER_UNBEKANNT, "GET", f"{P}/my/courses.php?x=1"),
    nein("P3 nach Loginfehlschlag", "P3", F.LAUF_ABGEBROCHEN, "GET", f"{P}/my/courses.php", vorbereitung=abgebrochen(F.LOGIN_FEHLGESCHLAGEN)),
    nein("P3 nach Passwortablauf", "P3", F.LAUF_ABGEBROCHEN, "GET", f"{P}/my/courses.php", vorbereitung=abgebrochen(F.PASSWORT_ABGELAUFEN)),
    ok("P4 Kursseite", "P4", "GET", f"{P}/course/view.php?id=1", kurs=1),
    nein("P4 Kurs lehrend", "P4", F.ROLLE_FEHLT, "GET", f"{P}/course/view.php?id=2", kurs=2),
    nein("P4 Kurs unklar", "P4", F.ROLLE_FEHLT, "GET", f"{P}/course/view.php?id=3", kurs=3),
    nein("P4 Kurs ohne Rolle", "P4", F.ROLLE_FEHLT, "GET", f"{P}/course/view.php?id=4", kurs=4),
    nein("P4 id passt nicht zum Kurs", "P4", F.KURS_ZUORDNUNG, "GET", f"{P}/course/view.php?id=2", kurs=1),
    nein("P4 ohne Kurs", "P4", F.KURS_ZUORDNUNG, "GET", f"{P}/course/view.php?id=1"),
    ok("P8 Exportseite", "P8", "GET", f"{P}/calendar/export.php"),
    nein("P8 Zusatzparameter", "P8", F.PARAMETER_UNBEKANNT, "GET", f"{P}/calendar/export.php?x=1"),
    ok("W1 Termine", "W1", "GET", f"{W}/zv/3-3/studienorganisation/termine/"),
    nein("W1 Zusatzparameter", "W1", F.PARAMETER_UNBEKANNT, "GET", f"{W}/zv/3-3/studienorganisation/termine/?x=1"),
    nein("W1 nach Loginfehlschlag", "W1", F.LAUF_ABGEBROCHEN, "GET", f"{W}/zv/3-3/studienorganisation/termine/", vorbereitung=abgebrochen(F.LOGIN_FEHLGESCHLAGEN)),
    ok("W2 Fristen", "W2", "GET", f"{W}/studium/paul-info/fristen-und-termine"),
    nein("W2 falscher Pfad", None, F.POLICY_KEINE_REGEL, "GET", f"{W}/studium/paul-info/fristen-und-termine/x"),
    nein("W2 POST", "W2", F.POLICY_METHODE, "POST", f"{W}/studium/paul-info/fristen-und-termine"),
    # P5, S6, N-27
    ok("P5 resource redirect=1", "P5", "GET", f"{P}/mod/resource/view.php?id=101&redirect=1", kurs=1),
    ok("P5 resource", "P5", "GET", f"{P}/mod/resource/view.php?id=101", kurs=1),
    ok("P5 folder", "P5", "GET", f"{P}/mod/folder/view.php?id=102", kurs=1),
    ok("P5 page", "P5", "GET", f"{P}/mod/page/view.php?id=103", kurs=1),
    ok("P5 url", "P5", "GET", f"{P}/mod/url/view.php?id=104", kurs=1),
    ok("P5 assign mit A1", "P5", "GET", f"{P}/mod/assign/view.php?id=105", kurs=1),
    ok("P5 vimp", "P5", "GET", f"{P}/mod/vimp/view.php?id=106", kurs=1),
    nein("P5 assign ohne A1", "P5", F.A1_FEHLT, "GET", f"{P}/mod/assign/view.php?id=108", kurs=1),
    nein("P5 assign mit action", "P5", F.PARAMETER_UNBEKANNT, "GET", f"{P}/mod/assign/view.php?id=105&action=editsubmission", kurs=1),
    nein("P5 assign Abgabekommentare", "P5", F.PARAMETER_UNBEKANNT, "GET", f"{P}/mod/assign/view.php?id=105&action=viewpluginassignsubmission&nonjscomment=1", kurs=1),
    nein("P5 quiz gesperrt", "P5", F.GESPERRT_D42, "GET", f"{P}/mod/quiz/view.php?id=109", kurs=1),
    nein("P5 workshop gesperrt", "P5", F.GESPERRT_N27, "GET", f"{P}/mod/workshop/view.php?id=110", kurs=1),
    nein("P5 vimp mit Zusatzparameter", "P5", F.PARAMETER_UNBEKANNT, "GET", f"{P}/mod/vimp/view.php?id=106&x=1", kurs=1),
    nein("P5 folder mit redirect", "P5", F.PARAMETER_UNBEKANNT, "GET", f"{P}/mod/folder/view.php?id=102&redirect=1", kurs=1),
    nein("P5 resource Kurs lehrend", "P5", F.ROLLE_FEHLT, "GET", f"{P}/mod/resource/view.php?id=201", kurs=2),
    nein("P5 cm aus anderem Kurs", "P5", F.KURS_ZUORDNUNG, "GET", f"{P}/mod/resource/view.php?id=201", kurs=1),
    nein("P5 unbekannter Modultyp", None, F.POLICY_KEINE_REGEL, "GET", f"{P}/mod/lesson/view.php?id=101", kurs=1),
    # P6, S2 (T-04) und Kursbindung
    ok("P6 Präferenzen (0, 1)", "P6", "GET", f"{P}/mod/forum/view.php?id=107", kurs=1),
    ok("P6 mit Seite", "P6", "GET", f"{P}/mod/forum/view.php?id=107&p=2", kurs=1),
    nein("P6 Präferenzen (1, 1)", "P6", F.FORUM_PRAEFERENZ, "GET", f"{P}/mod/forum/view.php?id=107", kurs=1, vorbereitung=praeferenz("1", "1")),
    nein("P6 Präferenzen (0, 4)", "P6", F.FORUM_PRAEFERENZ, "GET", f"{P}/mod/forum/view.php?id=107", kurs=1, vorbereitung=praeferenz("0", "4")),
    nein("P6 Präferenzen (1, 4)", "P6", F.FORUM_PRAEFERENZ, "GET", f"{P}/mod/forum/view.php?id=107", kurs=1, vorbereitung=praeferenz("1", "4")),
    *[
        nein(f"P6 mit {name}", "P6", F.PARAMETER_UNBEKANNT, "GET", f"{P}/mod/forum/view.php?id=107&{name}=1", kurs=1)
        for name in ("mode", "o", "s", "f", "page", "search", "showall")
    ],
    nein("P6 negative Seite", "P6", F.PARAMETER_WERT, "GET", f"{P}/mod/forum/view.php?id=107&p=-1", kurs=1),
    nein("discuss.php", None, F.POLICY_VERBOTEN, "GET", f"{P}/mod/forum/discuss.php?d=9"),
    nein("P6 Forum aus Kurs 2 mit kurs=1", "P6", F.KURS_ZUORDNUNG, "GET", f"{P}/mod/forum/view.php?id=201", kurs=1),
    nein("P6 Forum ohne Zuordnung", "P6", F.KURS_ZUORDNUNG, "GET", f"{P}/mod/forum/view.php?id=999", kurs=1),
    nein("P6 Kurs lehrend", "P6", F.ROLLE_FEHLT, "GET", f"{P}/mod/forum/view.php?id=201", kurs=2),
    # P7, Kursbindung
    ok("P7 mit Range", "P7", "GET", P7_URL, kurs=1, headers={"Range": "bytes=100-"}),
    ok("P7 Link aus P3-Antwort", "P7", "GET", P7_URL_AUS_P3, kurs=1),
    *[
        nein(f"P7 Herkunft mit Regel {regel!r}", "P7", F.HERKUNFT_FEHLT, "GET", P7_URL_HERKUNFT_PRUEFUNG, kurs=1,
             vorbereitung=lambda k, regel=regel: k.merke_link(P7_URL_HERKUNFT_PRUEFUNG, Herkunft(regel=regel, kurs=1)))
        for regel in (None, "X99", "P12", "C6")
    ],
    ok("P7 forcedownload", "P7", "GET", P7_URL + "?forcedownload=1", kurs=1, vorbereitung=lambda k: k.merke_link(P7_URL + "?forcedownload=1", Herkunft(regel="P5", kurs=1))),
    nein("P7 nur aus Kurs lehrend gemerkt", "P7", F.ROLLE_FEHLT, "GET", P7_URL_KURS2, kurs=2),
    nein("P7 nur aus Kurs unklar gemerkt", "P7", F.ROLLE_FEHLT, "GET", P7_URL_KURS2, kurs=3, vorbereitung=lambda k: k.merke_link(P7_URL_KURS2, Herkunft(regel="P4", kurs=3))),
    nein("P7 mit anderem Kurs angefragt", "P7", F.HERKUNFT_FEHLT, "GET", P7_URL_KURS2, kurs=1),
    nein("P7 Link ohne Kurs", "P7", F.HERKUNFT_FEHLT, "GET", P7_URL_OHNE_KURS, kurs=1),
    nein("P7 Link ohne Kurs, ohne kurs-Angabe", "P7", F.KURS_ZUORDNUNG, "GET", P7_URL_OHNE_KURS),
    nein("P7 ohne Herkunft", "P7", F.HERKUNFT_FEHLT, "GET", f"{P}/pluginfile.php/55/mod_resource/content/0/anders.pdf", kurs=1),
    nein("P7 assignfeedback_editpdf", "P7", F.POLICY_PFAD, "GET", P7_URL_FEEDBACK, kurs=1),
    nein("P7 Zusatzparameter", "P7", F.PARAMETER_UNBEKANNT, "GET", P7_URL + "?x=1", kurs=1),
    # P9, P10
    ok("P9 exakter Body", "P9", "POST", f"{P}/calendar/export.php", form=P9_FORM),
    nein("P9 Zusatzfeld", "P9", F.PARAMETER_UNBEKANNT, "POST", f"{P}/calendar/export.php", form={**P9_FORM, "events[exportevents]": "all", "generateurl": "1"}),
    nein("P9 falscher Zeitraum", "P9", F.PARAMETER_WERT, "POST", f"{P}/calendar/export.php", form={**P9_FORM, "period[timeperiod]": "recentupcoming"}),
    ok("P10 als Redirect von P9", "P10", "GET", f"{P}/calendar/export_execute.php?userid=7&authtoken={AUTHTOKEN}&preset_what=all&preset_time=custom", ursprung=redirect_von("P9")),
    nein("P10 direkt", "P10", F.NUR_ALS_REDIRECT, "GET", f"{P}/calendar/export_execute.php?userid=7&authtoken={AUTHTOKEN}&preset_what=all&preset_time=custom"),
    nein("P10 als Redirect von P8", "P10", F.NUR_ALS_REDIRECT, "GET", f"{P}/calendar/export_execute.php?userid=7&authtoken={AUTHTOKEN}&preset_what=all&preset_time=custom", ursprung=redirect_von("P8")),
    nein("P10 Token kein Hex40", "P10", F.PARAMETER_WERT, "GET", f"{P}/calendar/export_execute.php?userid=7&authtoken=xyz&preset_what=all&preset_time=custom", ursprung=redirect_von("P9")),
    # P11
    *_p11_faelle(),
    ok("P11 Rohbytes gültig", "P11", "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
       roh=b'[{"index":0,"methodname":"core_courseformat_get_state","args":{"courseid":1}}]'),
    nein("P11 doppelter Schlüssel args", "P11", F.BODY_UNGUELTIG, "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
         roh=b'[{"index":0,"methodname":"core_courseformat_get_state","args":{"lang":"en"},"args":{"courseid":1}}]'),
    nein("P11 doppelter Schlüssel in args", "P11", F.BODY_UNGUELTIG, "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
         roh=b'[{"index":0,"methodname":"core_courseformat_get_state","args":{"courseid":2,"courseid":1}}]'),
    nein("P11 doppelter Schlüssel methodname", "P11", F.BODY_UNGUELTIG, "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
         roh=b'[{"index":0,"methodname":"core_user_update_user_preferences","methodname":"core_courseformat_get_state","args":{"courseid":1}}]'),
    nein("P11 NaN", "P11", F.BODY_UNGUELTIG, "POST", f"{P}/lib/ajax/service.php?sesskey={SESSKEY}&info=core_courseformat_get_state",
         roh=b'[{"index":0,"methodname":"core_courseformat_get_state","args":{"courseid":NaN}}]'),
    nein("Y2 doppelter Schlüssel videoId", "Y2", F.BODY_UNGUELTIG, "POST", f"{YT}/youtubei/v1/player",
         roh=f'{{"videoId":"{VIDEO_B}","videoId":"{VIDEO_A}"}}'.encode(), vorbereitung=ytdlp),
    # P12, C6 gesperrt
    nein("P12 gesperrt", "P12", F.GESPERRT_D42, "GET", f"{P}/mod/quiz/review.php?attempt=5&cmid=109&showall=1", kurs=1),
    nein("C6 gesperrt", "C6", F.GESPERRT_O6, "GET", paul("COURSEDETAILS", "000434")),
    # P13, S6
    ok("P13 nur id", "P13", "GET", f"{P}/grade/report/user/index.php?id=1", kurs=1),
    ok("P13 vor der Rolle", "P13", "GET", f"{P}/grade/report/user/index.php?id=4", kurs=4),
    nein("P13 vor der Rolle zum zweiten Mal", "P13", F.ROLLE_FEHLT, "GET", f"{P}/grade/report/user/index.php?id=4", kurs=4, vorbereitung=vermerkt("P13", 4)),
    nein("P13 Kurs lehrend", "P13", F.ROLLE_FEHLT, "GET", f"{P}/grade/report/user/index.php?id=2", kurs=2),
    nein("P13 userview", "P13", F.PARAMETER_UNBEKANNT, "GET", f"{P}/grade/report/user/index.php?id=1&userview=1", kurs=1),
    nein("P13 userid", "P13", F.PARAMETER_UNBEKANNT, "GET", f"{P}/grade/report/user/index.php?id=1&userid=3", kurs=1),
    nein("P13 group", "P13", F.PARAMETER_UNBEKANNT, "GET", f"{P}/grade/report/user/index.php?id=1&group=3", kurs=1),
    nein("grade/report/overview", None, F.POLICY_VERBOTEN, "GET", f"{P}/grade/report/overview/index.php?id=1"),
    nein("grade/report/index.php", None, F.POLICY_VERBOTEN, "GET", f"{P}/grade/report/index.php?id=1"),
    # Verbotsliste §2.1
    *[
        nein(f"verboten {pfad}", None, F.POLICY_VERBOTEN, methode, f"{P}{pfad}")
        for methode, pfad in (
            ("GET", "/mod/quiz/startattempt.php?cmid=109"),
            ("POST", "/mod/quiz/startattempt.php"),
            ("GET", "/mod/quiz/attempt.php?attempt=5"),
            ("POST", "/mod/quiz/processattempt.php"),
            ("GET", "/mod/quiz/summary.php?attempt=5"),
            ("POST", "/question/toggleflag.php"),
            ("POST", "/comment/comment_ajax.php"),
            ("GET", "/login/logout.php"),
            ("GET", "/mod/folder/download_folder.php?id=102"),
        )
    ],
    nein("POST review.php", "P12", F.GESPERRT_D42, "POST", f"{P}/mod/quiz/review.php?attempt=5&cmid=109"),
    # V1–V3
    ok("V1 aus P5-vimp", "V1", "GET", V1_URL, kurs=1),
    ok("V2 aus V1", "V2", "GET", V2_URL, kurs=1),
    ok("V3 aus V2 mit Range", "V3", "GET", V3_URL, kurs=1, headers={"Range": "bytes=0-"}),
    ok("V3 unverändert mit weiterem Parameter", "V3", "GET", V3_URL_ANDERS, kurs=1),
    nein("V3 doppelter Parameter", "V3", F.PARAMETER_DOPPELT, "GET", V3_URL + "&token=x", kurs=1,
         vorbereitung=lambda k: k.merke_link(V3_URL + "&token=x", Herkunft(regel="V2", kurs=1))),
    nein("V1 fremder Parametername", "V1", F.PARAMETER_UNBEKANNT, "GET", V1_URL_FREMD, kurs=1),
    nein("V1 ohne Herkunft", "V1", F.HERKUNFT_FEHLT, "GET", f"{V}/media/embed?key={secrets.token_hex(16)}", kurs=1),
    nein("V2 ohne Herkunft", "V2", F.HERKUNFT_FEHLT, "GET", f"{V}/media/playercomm?action=mediaview&context=embeded&id=1&token=t", kurs=1),
    nein("V3 ohne Herkunft", "V3", F.HERKUNFT_FEHLT, "GET", f"{V}/getMedium/abc.mp4?format&token=t", kurs=1),
    nein("V1 nach Loginfehlschlag", "V1", F.LAUF_ABGEBROCHEN, "GET", V1_URL, kurs=1, vorbereitung=abgebrochen(F.LOGIN_FEHLGESCHLAGEN)),
    # A1–A4, C1
    ok("A1 feste Parameter", "A1", "GET", A1_URL),
    nein("A1 fremde client_id", "A1", F.PARAMETER_WERT, "GET", A1_URL.replace("ClassicWeb", "Fremd")),
    nein("A1 fremde redirect_uri", "A1", F.PARAMETER_WERT, "GET", A1_URL.split("&redirect_uri=")[0] + "&redirect_uri=" + quote("https://example.org/cb", safe="")),
    ok("A2 Loginformular", "A2", "GET", f"{A}/IdentityServer/Account/Login?ReturnUrl={quote(A3_FORM['ReturnUrl'], safe='')}"),
    nein("A2 fremde ReturnUrl", "A2", F.PARAMETER_WERT, "GET", f"{A}/IdentityServer/Account/Login?ReturnUrl={quote('https://example.org/x', safe='')}"),
    ok("A3 RememberLogin=false", "A3", "POST", f"{A}/IdentityServer/Account/Login", form=A3_FORM),
    nein("A3 RememberLogin=true", "A3", F.PARAMETER_WERT, "POST", f"{A}/IdentityServer/Account/Login", form={**A3_FORM, "RememberLogin": "true"}),
    nein("A3 RememberLogin doppelt", "A3", F.PARAMETER_DOPPELT, "POST", f"{A}/IdentityServer/Account/Login", form={**A3_FORM, "RememberLogin": ["false", "false"]}),
    nein("A3 zweiter Login im Lauf", "A3", F.LOGIN_LIMIT, "POST", f"{A}/IdentityServer/Account/Login", form=A3_FORM, vorbereitung=vermerkt("A3")),
    ok("A4 als Redirect von A3", "A4", "GET", A4_URL, ursprung=redirect_von("A3")),
    nein("A4 mit fremdem Parameter", "A4", F.HERKUNFT_FEHLT, "GET", A4_URL + "&fremd=1", ursprung=redirect_von("A3")),
    nein("A4 mit verändertem Wert", "A4", F.HERKUNFT_FEHLT, "GET", A4_URL.replace("ClassicWeb", "Fremd"), ursprung=redirect_von("A3")),
    nein("A4 ohne Parameter", "A4", F.HERKUNFT_FEHLT, "GET", f"{A}/IdentityServer/connect/authorize/callback", ursprung=redirect_von("A3")),
    nein("A4 direkt", "A4", F.NUR_ALS_REDIRECT, "GET", f"{A}/IdentityServer/connect/authorize/callback?client_id=ClassicWeb"),
    ok("C1 als Redirect von A4", "C1", "GET", f"{LOGINCHECK}&code=c0de&scope=openid%20DSF&session_state=s1", ursprung=redirect_von("A4")),
    nein("C1 ohne A4", "C1", F.NUR_ALS_REDIRECT, "GET", f"{LOGINCHECK}&code=c0de&scope=openid%20DSF&session_state=s1"),
    nein("C1 als Redirect von A1", "C1", F.NUR_ALS_REDIRECT, "GET", f"{LOGINCHECK}&code=c0de&scope=openid%20DSF&session_state=s1", ursprung=redirect_von("A1")),
    # C2–C5, C7
    ok("C2 STARTPAGE_DISPATCH", "C2", "GET", paul("STARTPAGE_DISPATCH", "000434")),
    ok("C2 MLSSTART", "C2", "GET", paul("MLSSTART", "000434")),
    ok("C3 Prüfungen", "C3", "GET", paul("EXAMREGISTRATION", "000534")),
    ok("C3 Prüfungen anderes Semester", "C3", "GET", paul("EXAMREGISTRATION", "000534", "-N15178")),
    ok("C4 Exportseite", "C4", "GET", paul("SCHEDULER_EXPORT", "000441")),
    ok("C5 Export", "C5", "POST", C, form=C5_FORM),
    ok("C7 aus C5", "C7", "GET", C7_URL),
    nein("C2 fremde Session-Nummer", "C2", F.PAUL_SITZUNG, "GET", paul("STARTPAGE_DISPATCH", "000434", sitzung=FREMDE_SITZUNG)),
    nein("C2 falsche Menü-ID", "C2", F.PAUL_SITZUNG, "GET", paul("MLSSTART", "000019")),
    nein("C3 fremdes Zusatzelement", "C3", F.PAUL_SITZUNG, "GET", paul("EXAMREGISTRATION", "000534", "-Xboese")),
    ok("C2 Zusatzelement aus PAUL-Weiterleitung", "C2", "GET", paul("STARTPAGE_DISPATCH", "000434", "-N0", "-Xfrei"),
       ursprung=redirect_von("C1")),
    ok("C3 Zusatzelement aus PAUL-Link", "C3", "GET", paul("EXAMREGISTRATION", "000534", "-Xlink"),
       vorbereitung=lambda k: k.merke_link(paul("EXAMREGISTRATION", "000534", "-Xlink"), Herkunft(regel="C2"))),
    nein("C2 Zusatzelement aus Nicht-PAUL-Weiterleitung", "C2", F.PAUL_SITZUNG, "GET",
         paul("STARTPAGE_DISPATCH", "000434", "-Xfrei"), ursprung=redirect_von("A4")),
    nein("C4 ohne Sitzung im Kontext", "C4", F.PAUL_SITZUNG, "GET", paul("SCHEDULER_EXPORT", "000441"), vorbereitung=lambda k: k.setze_paul_sitzung(FREMDE_SITZUNG)),
    nein("C2 Zusatzparameter", "C2", F.PARAMETER_UNBEKANNT, "GET", paul("MLSSTART", "000434") + "&x=1"),
    nein("C5 Zusatzfeld", "C5", F.PARAMETER_UNBEKANNT, "POST", C, form={**C5_FORM, "extra": "1"}),
    nein("C5 date ungleich month", "C5", F.PARAMETER_WERT, "POST", C, form={**C5_FORM, "date": "Y2026M12"}),
    nein("C5 fremde Session", "C5", F.PAUL_SITZUNG, "POST", C, form={**C5_FORM, "sessionno": FREMDE_SITZUNG}),
    nein("C7 ohne C5-Link", "C7", F.HERKUNFT_FEHLT, "GET", "https://paul.uni-paderborn.de/scripts/filetransfer.exe?" + secrets.token_hex(24)),
    *[
        nein(f"PAUL {prg} verboten", None, F.POLICY_VERBOTEN, "GET", paul(prg, "000534"))
        for prg in ("REGEXAM", "EXAMUNREG", "EXAMDETAILS", "ACTION", "COURSEPREP", "SCHEDULER", "MONTH", "EXTERNALPAGES", "LOGOUT")
    ],
    nein("PAUL unbekannter PRGNAME", None, F.POLICY_KEINE_REGEL, "GET", paul("IRGENDWAS", "000534")),
    nein("PAUL APPNAME fremd", "C2", F.PARAMETER_WERT, "GET", paul("MLSSTART", "000434").replace("CampusNet", "Anders")),
    # Y1–Y3
    ok("Y1 Watch-URL aus PANDA", "Y1", "GET", YT_LINK, vorbereitung=ytdlp),
    ok("Y1 freie Parameter", "Y1", "GET", f"{YT_LINK}&bpctr=9999999999&has_verified=1", vorbereitung=ytdlp),
    ok("Y1 Player-Skript", "Y1", "GET", f"{YT}/s/player/0a1b2c3d/player_ias.vflset/en_US/base.js", vorbereitung=ytdlp),
    ok("Y2 Player-API", "Y2", "POST", f"{YT}/youtubei/v1/player?prettyPrint=false", json={"videoId": VIDEO_A, "context": {"client": {"clientName": "WEB"}}}, vorbereitung=ytdlp),
    ok("Y3 Medien-URL mit Herkunft", "Y3", "GET", GV_URL, headers={"Range": "bytes=0-"}, vorbereitung=ytdlp_mit_medium()),
    nein("Y1 embed", "Y1", F.POLICY_PFAD, "GET", f"{YT}/embed/{VIDEO_A}", vorbereitung=ytdlp),
    nein("Y1 iframe_api", "Y1", F.POLICY_PFAD, "GET", f"{YT}/iframe_api", vorbereitung=ytdlp),
    nein("Y1 generate_204", "Y1", F.POLICY_PFAD, "GET", f"{YT}/generate_204", vorbereitung=ytdlp),
    nein("Y1 ytembeds", "Y1", F.POLICY_PFAD, "GET", f"{YT}/s/_/ytembeds/_/js/x.js", vorbereitung=ytdlp),
    nein("Y1 anderes Video", "Y1", F.YTDLP_AUFRUF_FEHLT, "GET", f"{YT}/watch?v={VIDEO_B}", vorbereitung=ytdlp),
    nein("Y1 außerhalb eines Aufrufs", "Y1", F.YTDLP_AUFRUF_FEHLT, "GET", YT_LINK),
    nein("Y2 log_event", None, F.POLICY_KEINE_REGEL, "POST", f"{YT}/youtubei/v1/log_event", json={}, vorbereitung=ytdlp),
    nein("Y2 embedded_player", None, F.POLICY_KEINE_REGEL, "POST", f"{YT}/youtubei/v1/embedded_player", json={}, vorbereitung=ytdlp),
    nein("Y2 resolve_url", None, F.POLICY_KEINE_REGEL, "POST", f"{YT}/youtubei/v1/navigation/resolve_url", json={}, vorbereitung=ytdlp),
    nein("Y2 anderes Video", "Y2", F.YTDLP_AUFRUF_FEHLT, "POST", f"{YT}/youtubei/v1/player", json={"videoId": VIDEO_B}, vorbereitung=ytdlp),
    nein("Y2 auf m.youtube.com", None, F.POLICY_KEINE_REGEL, "POST", "https://m.youtube.com/youtubei/v1/player", json={"videoId": VIDEO_A}, vorbereitung=ytdlp),
    nein("Y2 außerhalb eines Aufrufs", "Y2", F.YTDLP_AUFRUF_FEHLT, "POST", f"{YT}/youtubei/v1/player", json={"videoId": VIDEO_A}),
    nein("googleads", None, F.POLICY_HOST, "GET", "https://googleads.g.doubleclick.net/pagead/id", vorbereitung=ytdlp),
    nein("yt3.ggpht.com", None, F.POLICY_HOST, "GET", "https://yt3.ggpht.com/a.jpg", vorbereitung=ytdlp),
    nein("jnn-pa GenerateIT", None, F.POLICY_HOST, "POST", "https://jnn-pa.googleapis.com/$rpc/GenerateIT", json={}, vorbereitung=ytdlp),
    nein("Y3 ohne Herkunft", "Y3", F.HERKUNFT_FEHLT, "GET", GV_URL, vorbereitung=ytdlp),
    nein("Y3 aus Aufruf X in Aufruf Y", "Y3", F.HERKUNFT_FEHLT, "GET", GV_URL, vorbereitung=ytdlp_mit_medium(neu_starten=True)),
    nein("Y3 für Video B im Aufruf für A", "Y3", F.HERKUNFT_FEHLT, "GET", GV_URL, vorbereitung=ytdlp_mit_medium(video=VIDEO_B)),
    nein("Y3 nach beende_ytdlp", "Y3", F.YTDLP_AUFRUF_FEHLT, "GET", GV_URL, vorbereitung=ytdlp_mit_medium(beenden=True)),
    nein("Y3 anderer Pfad", None, F.POLICY_KEINE_REGEL, "GET", GV_URL.replace("/videoplayback", "/initplayback"), vorbereitung=ytdlp_mit_medium()),
]

GESPERRTE_IDS = {"P12", "C6"}


def baue_request(fall: Fall):
    import httpx

    kwargs = {"headers": fall.headers}
    if fall.form is not None:
        kwargs["data"] = fall.form
    if fall.json is not None or fall.roh is not None:
        kwargs["content"] = fall.roh if fall.roh is not None else json.dumps(fall.json, separators=(",", ":")).encode()
        kwargs["headers"] = {**fall.headers, "Content-Type": "application/json"}
    return httpx.Request(fall.methode, fall.url, **kwargs)


def kontext_fuer(fall: Fall) -> Kontext:
    k = Kontext()
    basis(k)
    if fall.vorbereitung is not None:
        fall.vorbereitung(k)
    return k
