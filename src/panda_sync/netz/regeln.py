"""request-policy.md als Daten.

Jede Zeile der Tabellen in request-policy.md §2 ist hier eine oder mehrere
`Regel`n mit derselben ID (P5 je Modultyp, P1 mit und ohne `testsession`).
Der Doku-Abgleich-Test prüft, dass die IDs hier und in der Policy gleich sind.
Was hier nicht steht, lehnt `policy.pruefe` ab.
"""

import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Callable, Mapping
from urllib.parse import parse_qsl, urlsplit

from panda_sync.ausgabe.fehler import Fehler

HOST_PANDA = "panda.uni-paderborn.de"
HOST_VIMP = "videos.uni-paderborn.de"
HOST_PAUL_DSF = "paul-dsf.uni-paderborn.de"
HOST_PAUL = "paul.uni-paderborn.de"
HOST_UNIWEB = "www.uni-paderborn.de"
HOSTS_YOUTUBE = ("www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be")
HOST_YOUTUBE_API = "www.youtube.com"
DOMAIN_GOOGLEVIDEO = "googlevideo.com"
PLATZHALTER_GOOGLEVIDEO = "*." + DOMAIN_GOOGLEVIDEO

HOSTS_EXAKT = frozenset(
    (HOST_PANDA, HOST_VIMP, HOST_PAUL_DSF, HOST_PAUL, HOST_UNIWEB, *HOSTS_YOUTUBE)
)
HOSTS_Y = frozenset(HOSTS_YOUTUBE)

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def passt_platzhalter(host: str, domain: str) -> bool:
    """`*.<domain>` passt nur auf ganze DNS-Labels vor `.<domain>` (Policy §1.1)."""
    if not host.endswith("." + domain):
        return False
    labels = host[: -len(domain) - 1].split(".")
    return all(_LABEL.fullmatch(l) for l in labels)


def host_bekannt(host: str) -> bool:
    return host in HOSTS_EXAKT or passt_platzhalter(host, DOMAIN_GOOGLEVIDEO)


def ist_y_host(host: str) -> bool:
    return host in HOSTS_Y or passt_platzhalter(host, DOMAIN_GOOGLEVIDEO)


# Werttypen für Query- und Formularparameter (Werte sind dekodierte Strings)


@dataclass(frozen=True)
class Typ:
    muster: str | None = None
    fest: str | None = None
    werte: frozenset[str] | None = None
    praefix: str | None = None
    pruefer: Callable[[str], bool] | None = None

    def passt(self, wert: str) -> bool:
        if self.fest is not None:
            return wert == self.fest
        if self.werte is not None:
            return wert in self.werte
        if self.praefix is not None:
            return wert.startswith(self.praefix) and "\n" not in wert and "\r" not in wert
        if self.pruefer is not None:
            return self.pruefer(wert)
        return re.fullmatch(self.muster, wert) is not None


def Fest(wert: str) -> Typ:
    return Typ(fest=wert)


def Aufzaehlung(*werte: str) -> Typ:
    return Typ(werte=frozenset(werte))


def Praefix(praefix: str) -> Typ:
    return Typ(praefix=praefix)


INT = Typ(muster=r"[0-9]{1,18}")
HEX40 = Typ(muster=r"[0-9a-f]{40}")
LEER = Fest("")
BELIEBIG = Typ(muster=r"[^\x00-\x1f\x7f]{0,4096}")
PAUL_ARGUMENTE = Typ(muster=r"-N[0-9]{15},-N[0-9]{6}(,[^,\x00-\x1f]{0,40}){0,8}")


@dataclass(frozen=True)
class Param:
    typ: Typ
    pflicht: bool = True


def schema(**params: Param | Typ) -> Mapping[str, Param]:
    return MappingProxyType({n: (p if isinstance(p, Param) else Param(p)) for n, p in params.items()})


def optional(typ: Typ) -> Param:
    return Param(typ, pflicht=False)


KEINE = schema()


# Bedingungen (Plan §2.2), ausgewertet in policy.py gegen den Kontext


@dataclass(frozen=True)
class NurRedirectVon:
    regeln: frozenset[str]


@dataclass(frozen=True)
class RolleStudierend:
    pass


@dataclass(frozen=True)
class VorRolleEinmal:
    """P13: vor der Rollenprüfung einmal je Kurs, danach nur bei Rolle studierend."""


@dataclass(frozen=True)
class KursId:
    """Kursbindung: Parameter `param` == `kurs`."""

    param: str


@dataclass(frozen=True)
class KursCm:
    """Kursbindung: Kontext ordnet die cmid in `param` dem Kurs `kurs` zu."""

    param: str


@dataclass(frozen=True)
class A1Erfuellt:
    param: str


@dataclass(frozen=True)
class PraeferenzOk:
    pass


@dataclass(frozen=True)
class AusHerkunft:
    """Die URL steht als Link in einer Antwort dieser Regeln (None: einer Regel aus
    `ERLAUBTE_ANTWORT_REGELN`), bei Kursbindung im selben Kurs."""

    regeln: frozenset[str] | None
    kursgebunden: bool = False
    ytdlp: bool = False


@dataclass(frozen=True)
class YtDlpAufruf:
    """Nur in einem offenen yt-dlp-Aufruf; `/watch?v=` bzw. `videoId` = Video des Aufrufs."""


@dataclass(frozen=True)
class GebundenesA4Ziel:
    """A4: exakt die URL aus der ReturnUrl, die A3 im selben Lauf gesendet hat."""


@dataclass(frozen=True)
class HoechstensEinmal:
    pass


@dataclass(frozen=True)
class PaulSitzung:
    """Erstes ARGUMENTS-Element eigene Session, zweites die Menü-ID (Policy §2.4)."""

    menue: str | None = None
    body_feld: str | None = None


Bedingung = (
    NurRedirectVon | RolleStudierend | VorRolleEinmal | KursId | KursCm | A1Erfuellt
    | PraeferenzOk | AusHerkunft | YtDlpAufruf | HoechstensEinmal | PaulSitzung | GebundenesA4Ziel
)


@dataclass(frozen=True)
class Regel:
    id: str
    hosts: tuple[str, ...]
    methode: str
    pfad: str | re.Pattern
    beleg: str
    query: Mapping[str, Param] | None = KEINE  # None: Namen frei (Y1–Y3, A4, C7)
    body: Mapping[str, Param] | None = KEINE
    body_art: str | None = None  # None | "form" | "json"
    json: str | None = None  # "p11" | "y2"
    query_namen_muster: str | None = None
    pfad_werte: Mapping[str, frozenset[str]] = field(default_factory=dict)
    pfad_ausgenommen: tuple[str, ...] = ()
    pfad_beliebig: bool = False
    prozent_im_pfad: bool = False
    prgname: frozenset[str] | None = None
    range: bool = False
    bedingungen: tuple = ()
    gesperrt: Fehler | None = None
    endziel: str | None = None
    ziel_nur_lesen: bool = False
    gleich: tuple[tuple[str, str], ...] = ()
    redirect_307: bool = False
    bindet_a4: str | None = None  # Body-Feld, dessen Wert das einzige erlaubte A4-Ziel wird

    def passt_host(self, host: str) -> bool:
        return any(host == h or (h.startswith("*.") and passt_platzhalter(host, h[2:])) for h in self.hosts)

    def passt_pfad(self, pfad: str) -> re.Match | bool:
        if self.pfad_beliebig:
            return True
        if isinstance(self.pfad, str):
            return pfad == self.pfad
        return self.pfad.fullmatch(pfad) or False


# P11-Funktionen (Policy §2.1, zweite Tabelle). JSON-Typen sind exakt.


def j_int(w) -> bool:
    return type(w) is int and w >= 0


def j_bool(w) -> bool:
    return type(w) is bool


def j_fest(wert):
    return lambda w: type(w) is type(wert) and w == wert


def j_aus(*werte):
    return lambda w: isinstance(w, str) and w in werte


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
class P11Funktion:
    args: Mapping[str, tuple[Callable, bool]]
    vor_rolle: bool = False  # Policy §1.12: vor der Rollenprüfung erlaubt
    kurs_arg: str | None = None  # Kurs-ID in args (SITEID 1 = alle Kurse)
    kurs_aus_aufruf: bool = False  # Kurs nur über `kurs` im senden-Aufruf
    module_aus: tuple[str, str, frozenset[str]] | None = None  # (Kurs-Arg, Liste, Modultypen) bekannt im Kontext


def _args(**a) -> Mapping[str, tuple[Callable, bool]]:
    return MappingProxyType({n: (v if isinstance(v, tuple) else (v, True)) for n, v in a.items()})


SITEID = 1

P11_FUNKTIONEN: Mapping[str, P11Funktion] = MappingProxyType({
    "core_course_get_enrolled_courses_by_timeline_classification": P11Funktion(_args(
        classification=j_aus("allincludinghidden", "all", "inprogress", "future", "past"),
        limit=j_int, offset=j_int, sort=(j_aus("fullname", "shortname"), False),
    )),
    "core_courseformat_get_state": P11Funktion(_args(courseid=j_int), vor_rolle=True),
    "core_calendar_get_calendar_monthly_view": P11Funktion(_args(
        year=j_int, month=j_int, day=j_int, courseid=j_int,
        includenavigation=j_fest(False), mini=j_fest(False),
    ), kurs_arg="courseid"),
    "core_calendar_get_calendar_upcoming_view": P11Funktion(_args(courseid=j_int), kurs_arg="courseid"),
    "mod_forum_get_discussion_posts": P11Funktion(_args(
        discussionid=j_int, sortby=j_fest("created"), sortdirection=j_fest("ASC"),
        includeinlineattachments=j_bool,
    ), kurs_aus_aufruf=True),
    "core_user_get_user_preferences": P11Funktion(_args(name=j_aus("forum_displaymode", "forum_useexperimentalui"))),
    "core_course_check_updates": P11Funktion(_args(
        courseid=j_int, tocheck=_tocheck, filter=j_fest(["configuration"]),
    ), vor_rolle=True, module_aus=("courseid", "tocheck", frozenset({"quiz", "assign"}))),
})


# A1: redirect_uri = LOGINCHECK-URL aus C1 ohne code/scope/session_state


def _ist_logincheck(wert: str) -> bool:
    try:
        teile = urlsplit(wert)
    except ValueError:
        return False
    if (teile.scheme, teile.netloc, teile.path, teile.fragment) != ("https", HOST_PAUL, "/scripts/mgrqispi.dll", ""):
        return False
    paare = parse_qsl(teile.query, keep_blank_values=True)
    return sorted(paare) == sorted([
        ("APPNAME", "CampusNet"), ("PRGNAME", "LOGINCHECK"),
        ("ARGUMENTS", "-N000000000000001,ids_mode"), ("ids_mode", "Y"),
    ])


LOGINCHECK_URL = Typ(pruefer=_ist_logincheck)

P = (HOST_PANDA,)
_STUDIEREND = RolleStudierend()
_P5_BASIS = (KursCm("id"), _STUDIEREND)
_P7_KOMPONENTEN = frozenset((
    "course", "mod_resource", "mod_folder", "mod_page", "mod_label", "mod_assign", "mod_quiz",
    "mod_forum", "mod_workshop", "question", "grade", "assignsubmission_file", "assignsubmission_onlinetext",
))
_PAUL_PFAD = "/scripts/mgrqispi.dll"
_PAUL_GET = dict(APPNAME=Fest("CampusNet"), ARGUMENTS=PAUL_ARGUMENTE)


def _paul(id_, prgname, menue, beleg, **extra) -> "Regel":
    return Regel(
        id_, (HOST_PAUL,), "GET", _PAUL_PFAD, beleg,
        query=schema(PRGNAME=Aufzaehlung(*prgname), **_PAUL_GET),
        prgname=frozenset(prgname), bedingungen=(PaulSitzung(menue=menue),), **extra,
    )


def _p5(typ: str, **extra) -> "Regel":
    return Regel(
        "P5", P, "GET", f"/mod/{typ}/view.php", "request-policy.md §2.1 P5",
        query=extra.pop("query", schema(id=INT)), bedingungen=extra.pop("bedingungen", _P5_BASIS), **extra,
    )


REGELN: tuple[Regel, ...] = (
    # PANDA, request-policy.md §2.1
    Regel("P1", P, "GET", "/login/index.php", "request-policy.md §2.1 P1"),
    Regel("P1", P, "GET", "/login/index.php", "request-policy.md §2.1 P1 (testsession nur als Redirect-Ziel)",
          query=schema(testsession=INT), bedingungen=(NurRedirectVon(frozenset({"P2"})),)),
    Regel("P2", P, "POST", "/login/index.php", "request-policy.md §2.1 P2, §3.5 N-18",
          body=schema(**{"username": BELIEBIG, "password": BELIEBIG, "logintoken": BELIEBIG, "anchor": optional(LEER)}),
          body_art="form", bedingungen=(HoechstensEinmal(),), endziel="/my/"),
    Regel("P3", P, "GET", "/my/courses.php", "request-policy.md §2.1 P3"),
    Regel("P4", P, "GET", "/course/view.php", "request-policy.md §2.1 P4, §1.12",
          query=schema(id=INT), bedingungen=(KursId("id"), _STUDIEREND)),
    _p5("resource", query=schema(id=INT, redirect=optional(Fest("1")))),
    _p5("folder"),
    _p5("page"),
    _p5("url", ziel_nur_lesen=True),
    _p5("assign", bedingungen=(*_P5_BASIS, A1Erfuellt("id"))),
    _p5("vimp"),
    _p5("quiz", gesperrt=Fehler.GESPERRT_D42),
    _p5("workshop", gesperrt=Fehler.GESPERRT_N27),
    Regel("P6", P, "GET", "/mod/forum/view.php", "request-policy.md §2.1 P6, §3.2",
          query=schema(id=INT, p=optional(INT)), bedingungen=(KursCm("id"), _STUDIEREND, PraeferenzOk())),
    Regel("P7", P, "GET",
          re.compile(r"/pluginfile\.php/(?P<ctx>[0-9]{1,18})/(?P<komponente>[a-z_]{1,40})/(?P<bereich>[a-z_]{1,40})/(?P<rest>.+)"),
          "request-policy.md §2.1 P7",
          query=schema(forcedownload=optional(Fest("1"))), pfad_werte={"komponente": _P7_KOMPONENTEN},
          prozent_im_pfad=True, range=True,
          bedingungen=(_STUDIEREND, AusHerkunft(None, kursgebunden=True))),
    Regel("P8", P, "GET", "/calendar/export.php", "request-policy.md §2.1 P8"),
    Regel("P9", P, "POST", "/calendar/export.php", "request-policy.md §2.1 P9",
          body=schema(**{"sesskey": BELIEBIG, "_qf__core_calendar_export_form": Fest("1"),
                         "events[exportevents]": Fest("all"), "period[timeperiod]": Fest("custom"),
                         "export": Fest("Export")}), body_art="form"),
    Regel("P10", P, "GET", "/calendar/export_execute.php", "request-policy.md §2.1 P10",
          query=schema(userid=INT, authtoken=HEX40, preset_what=Fest("all"), preset_time=Fest("custom")),
          bedingungen=(NurRedirectVon(frozenset({"P9"})),)),
    Regel("P11", P, "POST", "/lib/ajax/service.php", "request-policy.md §2.1 P11, §1.7",
          query=schema(sesskey=BELIEBIG, info=Typ(muster=r"[a-z_,]{1,4000}")), body=None, body_art="json", json="p11"),
    Regel("P12", P, "GET", "/mod/quiz/review.php", "request-policy.md §2.1 P12 (D42)",
          query=schema(attempt=INT, cmid=INT, showall=Fest("1")), gesperrt=Fehler.GESPERRT_D42),
    Regel("P13", P, "GET", "/grade/report/user/index.php", "request-policy.md §2.1 P13, §3.4 R",
          query=schema(id=INT), bedingungen=(KursId("id"), VorRolleEinmal())),
    # ViMP, request-policy.md §2.2
    Regel("V1", (HOST_VIMP,), "GET", "/media/embed", "request-policy.md §2.2 V1",
          query=schema(**{n: optional(BELIEBIG) for n in (
              "key", "width", "height", "autoplay", "controls", "autolightsoff", "loop", "chapters",
              "playlist", "related", "responsive", "t", "token")}),
          bedingungen=(_STUDIEREND, AusHerkunft(frozenset({"P5"}), kursgebunden=True))),
    Regel("V2", (HOST_VIMP,), "GET", "/media/playercomm", "request-policy.md §2.2 V2",
          query=schema(action=Fest("mediaview"), context=Fest("embeded"), id=BELIEBIG, token=BELIEBIG),
          bedingungen=(_STUDIEREND, AusHerkunft(frozenset({"V1"}), kursgebunden=True))),
    Regel("V3", (HOST_VIMP,), "GET", re.compile(r"/getMedium/(?P<key>[A-Za-z0-9._~%-]{1,200})\.mp4"),
          "request-policy.md §2.2 V3",
          query=None, prozent_im_pfad=True, range=True,
          bedingungen=(_STUDIEREND, AusHerkunft(frozenset({"V1", "V2"}), kursgebunden=True))),
    # PAUL-Login, request-policy.md §2.3
    Regel("A1", (HOST_PAUL_DSF,), "GET", "/IdentityServer/connect/authorize", "request-policy.md §2.3 A1",
          query=schema(client_id=Fest("ClassicWeb"), scope=Fest("openid DSF email"), response_mode=Fest("query"),
                       response_type=Fest("code"), redirect_uri=LOGINCHECK_URL)),
    Regel("A2", (HOST_PAUL_DSF,), "GET", "/IdentityServer/Account/Login", "request-policy.md §2.3 A2",
          query=schema(ReturnUrl=Praefix("/IdentityServer/connect/authorize/callback?"))),
    Regel("A3", (HOST_PAUL_DSF,), "POST", "/IdentityServer/Account/Login", "request-policy.md §2.3 A3, Plan A-4",
          body=schema(ReturnUrl=Praefix("/IdentityServer/connect/authorize/callback?"),
                      CancelUrl=Praefix("/IdentityServer/connect/authorize/callback?"),
                      Username=BELIEBIG, **{"Password": BELIEBIG}, RememberLogin=Fest("false"), button=Fest("login"),
                      __RequestVerificationToken=BELIEBIG),
          body_art="form", bedingungen=(HoechstensEinmal(),), bindet_a4="ReturnUrl"),
    Regel("A4", (HOST_PAUL_DSF,), "GET", "/IdentityServer/connect/authorize/callback", "request-policy.md §2.3 A4",
          query=None, bedingungen=(NurRedirectVon(frozenset({"A3"})), GebundenesA4Ziel())),
    # PAUL, request-policy.md §2.4
    Regel("C1", (HOST_PAUL,), "GET", _PAUL_PFAD, "request-policy.md §2.4 C1",
          query=schema(APPNAME=Fest("CampusNet"), PRGNAME=Fest("LOGINCHECK"),
                       ARGUMENTS=Fest("-N000000000000001,ids_mode"), ids_mode=Fest("Y"),
                       code=BELIEBIG, scope=BELIEBIG, session_state=BELIEBIG),
          prgname=frozenset({"LOGINCHECK"}), bedingungen=(NurRedirectVon(frozenset({"A4"})),)),
    _paul("C2", ("STARTPAGE_DISPATCH", "MLSSTART"), "000434", "request-policy.md §2.4 C2"),
    _paul("C3", ("EXAMREGISTRATION",), "000534", "request-policy.md §2.4 C3 (D44)"),
    _paul("C4", ("SCHEDULER_EXPORT",), "000441", "request-policy.md §2.4 C4"),
    Regel("C5", (HOST_PAUL,), "POST", _PAUL_PFAD, "request-policy.md §2.4 C5",
          body=schema(APPNAME=Fest("CampusNet"), PRGNAME=Fest("SCHEDULER_EXPORT_START"),
                      ARGUMENTS=Fest("sessionno,menuid,date"), sessionno=Typ(muster=r"[0-9]{15}"),
                      menuid=Fest("000441"), month=Typ(muster=r"Y[0-9]{4}M[0-9]{2}"), week=Fest("0"),
                      date=Typ(muster=r"Y[0-9]{4}M[0-9]{2}")),
          body_art="form", prgname=frozenset({"SCHEDULER_EXPORT_START"}), gleich=(("date", "month"),),
          bedingungen=(PaulSitzung(body_feld="sessionno"),)),
    Regel("C6", (HOST_PAUL,), "*", _PAUL_PFAD, "request-policy.md §2.4 C6 (O6)",
          prgname=frozenset({"COURSEDETAILS"}), gesperrt=Fehler.GESPERRT_O6),
    Regel("C7", (HOST_PAUL,), "GET", "/scripts/filetransfer.exe", "request-policy.md §2.4 C7",
          query=None, bedingungen=(AusHerkunft(frozenset({"C5"})),)),
    # Uni-Web, request-policy.md §2.5
    Regel("W1", (HOST_UNIWEB,), "GET", "/zv/3-3/studienorganisation/termine/", "request-policy.md §2.5 W1"),
    Regel("W2", (HOST_UNIWEB,), "GET", "/studium/paul-info/fristen-und-termine", "request-policy.md §2.5 W2"),
    # YouTube, request-policy.md §2.6 (Regel 4 gilt nicht)
    Regel("Y1", HOSTS_YOUTUBE, "GET", "", "request-policy.md §2.6 Y1", query=None, pfad_beliebig=True,
          pfad_ausgenommen=("/embed/", "/iframe_api", "/s/_/ytembeds/", "/generate_204"),
          bedingungen=(YtDlpAufruf(),)),
    Regel("Y2", (HOST_YOUTUBE_API,), "POST", "/youtubei/v1/player", "request-policy.md §2.6 Y2",
          query=None, body=None, body_art="json", json="y2", bedingungen=(YtDlpAufruf(),)),
    Regel("Y3", (PLATZHALTER_GOOGLEVIDEO,), "GET", "/videoplayback", "request-policy.md §2.6 Y3",
          query=None, range=True, bedingungen=(YtDlpAufruf(), AusHerkunft(frozenset({"Y1", "Y2"}), ytdlp=True))),
)

# Regel-IDs, deren Antwort erlaubt sein kann: mindestens eine Variante ist nicht gesperrt (also ohne P12, C6)
ERLAUBTE_ANTWORT_REGELN = frozenset(r.id for r in REGELN if r.gesperrt is None)

# Ausdrücklich verboten (request-policy.md §2.1, §2.4); nur für den Fehlercode
VERBOTENE_PFADE = frozenset((
    "/mod/forum/discuss.php", "/login/logout.php", "/mod/folder/download_folder.php",
    "/comment/comment_ajax.php", "/mod/quiz/startattempt.php", "/mod/quiz/attempt.php",
    "/mod/quiz/processattempt.php", "/mod/quiz/summary.php", "/question/toggleflag.php",
    "/grade/report/overview/index.php", "/grade/report/index.php",
))
VERBOTENE_PFAD_PRAEFIXE = ("/grade/report/grader/",)
VERBOTENE_PRGNAMES = frozenset((
    "REGEXAM", "EXAMUNREG", "EXAMDETAILS", "ACTION", "COURSEPREP", "SCHEDULER", "MONTH", "EXTERNALPAGES", "LOGOUT",
))
