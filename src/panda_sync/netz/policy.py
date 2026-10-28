"""Prüfung jedes Requests gegen request-policy.md, Standard ist Ablehnen.

Geprüft wird der fertig gebaute `httpx.Request` (URL-Bytes, Header, Body),
nicht die Eingaben. Nur diese Datei erzeugt `GepruefterRequest`; nur ihn nimmt
`transport.py` an. Sein Fingerabdruck sichert, dass danach nichts mehr am
Request geändert wurde.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from urllib.parse import unquote, unquote_plus, urlsplit

import httpx

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.netz import regeln as R
from panda_sync.netz.kontext import Kontext, Rolle, Ursprung, normalisiere

_PFAD_ZEICHEN = re.compile(r"(?:[A-Za-z0-9._~/-]|%[0-9A-Fa-f]{2})*")
_PAUL_ZUSATZ = re.compile(r"-A[0-9]{2}\.[0-9]{2}\.[0-9]{4}|-AN|-AP|-N[0-9]{1,15}")
_RANGE = re.compile(r"bytes=[0-9]{1,18}-(?:[0-9]{1,18})?")
_HEADER_STANDARD = frozenset(("host", "accept", "accept-encoding", "connection", "user-agent", "content-length", "content-type", "cookie"))
_Y_ANMELDUNG = ("cookie", "authorization", "password", "sapisid", "oauth")
_MAX_BATCH = 50

# Stufen, um bei mehreren Varianten einer Regel die aussagekräftigste Ablehnung zu wählen
_PFAD, _HEADER, _VERBOTEN, _NAMEN, _SCHEMA, _JSON, _BEDINGUNG = range(1, 8)


@dataclass(frozen=True)
class Abgelehnt:
    regel: str | None
    fehler: Fehler


_SIEGEL = object()


def _fingerabdruck(request: httpx.Request) -> bytes:
    h = hashlib.sha256()
    for teil in (request.method.encode(), str(request.url).encode(), repr(request.headers.raw).encode(), request.content):
        h.update(len(teil).to_bytes(8, "big"))
        h.update(teil)
    return h.digest()


class GepruefterRequest:
    """Versiegelter, geprüfter Request. Nur `policy.pruefe` erzeugt ihn."""

    __slots__ = ("_request", "_abdruck", "regel", "kurs")

    def __init__(self, siegel, request, regel: str | None = None, kurs: int | None = None):
        if siegel is not _SIEGEL or not isinstance(request, httpx.Request):
            raise TypeError("GepruefterRequest entsteht nur in policy.pruefe")
        self._request = request
        self._abdruck = _fingerabdruck(request)
        self.regel = regel
        self.kurs = kurs

    def anfrage(self) -> httpx.Request:
        if _fingerabdruck(self._request) != self._abdruck:
            raise TypeError("Request nach der Prüfung verändert")
        return self._request

    @property
    def host(self) -> str:
        return self._request.url.host


@dataclass(frozen=True)
class Erlaubt:
    regel: R.Regel
    request: GepruefterRequest
    a4_ziel: str | None = None  # bei A3: das einzige erlaubte A4-Ziel, bindet der Client beim Senden


class _Abl(Exception):
    def __init__(self, fehler: Fehler, stufe: int = 0):
        self.fehler = fehler
        self.stufe = stufe


def _parameter(roh: bytes, stufe: int) -> list[tuple[str, str | None]]:
    if not roh:
        return []
    paare = []
    try:
        for teil in roh.split(b"&"):
            if not teil:
                raise _Abl(Fehler.PARAMETER_WERT, stufe)
            name, sep, wert = teil.partition(b"=")
            paare.append((
                unquote_plus(name.decode("ascii"), errors="strict"),
                unquote_plus(wert.decode("ascii"), errors="strict") if sep else None,
            ))
    except UnicodeError:
        raise _Abl(Fehler.PARAMETER_WERT, stufe)
    return paare


def _ohne_doppelte_schluessel(paare):
    objekt = {}
    for schluessel, wert in paare:
        if schluessel in objekt:
            raise ValueError("doppelter Schlüssel")
        objekt[schluessel] = wert
    return objekt


def _keine_konstante(name):
    raise ValueError("NaN/Infinity")


def _json_streng(body: bytes):
    """JSON, wie der Server es liest, ohne Mehrdeutigkeit: keine doppelten Schlüssel, kein NaN/Infinity."""
    return json.loads(body.decode("utf-8"), object_pairs_hook=_ohne_doppelte_schluessel,
                      parse_constant=_keine_konstante)


def _json_schluessel(daten):
    if isinstance(daten, dict):
        for k, v in daten.items():
            yield str(k)
            yield from _json_schluessel(v)
    elif isinstance(daten, list):
        for v in daten:
            yield from _json_schluessel(v)


def _prgname(request: httpx.Request, pfad: str | None, query_roh: bytes) -> str | None:
    if request.url.host != R.HOST_PAUL or pfad != "/scripts/mgrqispi.dll":
        return None
    try:
        quelle = request.content if request.method == "POST" else query_roh
        werte = [w for n, w in _parameter(quelle, 0) if n == "PRGNAME"]
    except (_Abl, httpx.RequestNotRead):
        return None
    return werte[0] if len(werte) == 1 else None


def pruefe(
    request: httpx.Request,
    kontext: Kontext,
    *,
    kurs: int | None = None,
    ursprung: Ursprung | None = None,
    eingabe_url: str | None = None,
    _client=None,
) -> Erlaubt | Abgelehnt:
    y3_versuch = kontext._y3_weiterleitung is not None
    try:
        request.content
    except httpx.RequestNotRead:  # Strom: Bytes vor dem Senden nicht prüfbar
        kontext._y3_weiterleitung = None
        return Abgelehnt(None, Fehler.BODY_UNGUELTIG)
    y3_redirect = kontext._verbrauche_y3_weiterleitung(_client, request, kurs, ursprung)
    url = request.url
    host = url.host
    pfad_roh, _, query_roh = url.raw_path.partition(b"?")
    try:
        pfad = pfad_roh.decode("ascii")
    except UnicodeDecodeError:
        pfad = None
    prg = _prgname(request, pfad, query_roh)
    kandidaten = [
        r for r in R.REGELN
        if pfad is not None and r.passt_host(host) and r.passt_pfad(pfad)
        and (r.prgname is None or prg in r.prgname)
        and (not r.pfad_beliebig or r.methode == request.method)
    ]
    kandidat = kandidaten[0].id if kandidaten else None
    try:
        if kontext.abgebrochen is not None:
            raise _Abl(Fehler.LAUF_ABGEBROCHEN)
        _pruefe_url(url, eingabe_url)
        _pruefe_pfad(pfad)
        if not kandidaten:
            raise _Abl(_ohne_regel(pfad, prg))
        # Direkte Herkunft darf einen beschädigten Redirectnachweis nicht ersetzen.
        if (y3_versuch or (ursprung is not None and ursprung.regel == "Y3")) and (kandidat != "Y3" or not y3_redirect):
            raise _Abl(Fehler.HERKUNFT_FEHLT)
        for r in kandidaten:
            if r.gesperrt is not None:
                raise _Abl(r.gesperrt)
        passende = [r for r in kandidaten if r.methode == request.method]
        if request.method not in ("GET", "POST") or not passende:
            raise _Abl(Fehler.POLICY_METHODE)
    except _Abl as a:
        return Abgelehnt(kandidat, a.fehler)
    ablehnungen = []
    for r in passende:
        try:
            werte = _pruefe_regel(r, request, kontext, kurs, ursprung, pfad, query_roh, y3_redirect)
        except _Abl as a:
            ablehnungen.append((a.stufe, r.id, a.fehler))
            continue
        a4_ziel = f"https://{R.HOST_PAUL_DSF}{werte[r.bindet_a4]}" if r.bindet_a4 else None
        return Erlaubt(r, GepruefterRequest(_SIEGEL, request, r.id, kurs), a4_ziel)
    stufe = max(s for s, _, _ in ablehnungen)
    _, regel_id, fehler = next(a for a in ablehnungen if a[0] == stufe)
    return Abgelehnt(regel_id, fehler)


def _ohne_regel(pfad: str, prg: str | None) -> Fehler:
    if pfad in R.VERBOTENE_PFADE or pfad.startswith(R.VERBOTENE_PFAD_PRAEFIXE) or prg in R.VERBOTENE_PRGNAMES:
        return Fehler.POLICY_VERBOTEN
    if "%" in pfad:
        return Fehler.POLICY_PFAD
    return Fehler.POLICY_KEINE_REGEL


def _pruefe_url(url: httpx.URL, eingabe_url: str | None) -> None:
    """Policy §1.1. Ändert der URL-Parser die Eingabe (Großschreibung, `..`, IDN, Leerzeichen), im Zweifel
    ablehnen. Ein ausgeschriebenes `:443` ist gleichwertig und wird wie die Form ohne Port behandelt."""
    if eingabe_url is not None:
        try:
            netloc = urlsplit(eingabe_url).netloc
            erwartet = eingabe_url
            if netloc.endswith(":443"):
                erwartet = eingabe_url.replace("//" + netloc, "//" + netloc.removesuffix(":443"), 1)
            if str(httpx.URL(eingabe_url)) != erwartet:
                raise _Abl(Fehler.POLICY_URL)
        except (httpx.InvalidURL, ValueError):
            raise _Abl(Fehler.POLICY_URL)
    if url.scheme != "https":
        raise _Abl(Fehler.POLICY_SCHEMA)
    if url.port not in (None, 443):
        raise _Abl(Fehler.POLICY_PORT)
    if url.userinfo:  # ein Fragment wird nie gesendet und ist darum erlaubt
        raise _Abl(Fehler.POLICY_URL)
    if not R.host_bekannt(url.host):
        raise _Abl(Fehler.POLICY_HOST)


def _pruefe_pfad(pfad: str | None) -> None:
    """Policy §1.3: kein `..`, kein `//`, nur unreservierte Zeichen und Prozentkodierung."""
    if pfad is None or not pfad.startswith("/") or not _PFAD_ZEICHEN.fullmatch(pfad) or "//" in pfad:
        raise _Abl(Fehler.POLICY_PFAD)
    for segment in pfad.split("/")[1:]:
        try:
            dekodiert = unquote(segment, errors="strict")
        except UnicodeError:
            raise _Abl(Fehler.POLICY_PFAD)
        if segment in (".", "..") or dekodiert in (".", "..") or any(z in dekodiert for z in "/\\") \
                or any(ord(z) < 0x20 or ord(z) == 0x7F for z in dekodiert):
            raise _Abl(Fehler.POLICY_PFAD)


def _pruefe_regel(r: R.Regel, request, kontext: Kontext, kurs, ursprung, pfad: str, query_roh: bytes,
                  y3_redirect=False) -> None:
    # Pfaddetails der Regel
    if any(pfad.startswith(a) or pfad == a.rstrip("/") for a in r.pfad_ausgenommen):
        raise _Abl(Fehler.POLICY_PFAD, _PFAD)
    if "%" in pfad and not r.prozent_im_pfad:
        raise _Abl(Fehler.POLICY_PFAD, _PFAD)
    treffer = r.passt_pfad(pfad)
    for gruppe, werte in r.pfad_werte.items():
        if treffer.group(gruppe) not in werte:
            raise _Abl(Fehler.POLICY_PFAD, _PFAD)
    _pruefe_header(r, request)

    # Parameter (§1.4, §1.5, §1.11)
    query = _parameter(query_roh, _NAMEN)
    form, daten = [], None
    body = request.content
    if r.body_art is None:
        if body:
            raise _Abl(Fehler.BODY_UNGUELTIG, _HEADER)
    elif r.body_art == "form":
        form = _parameter(body, _NAMEN)
    else:
        try:
            daten = _json_streng(body)
        except (ValueError, UnicodeError):
            raise _Abl(Fehler.BODY_UNGUELTIG, _HEADER)
    namen_q = [n for n, _ in query]
    namen_b = [n for n, _ in form] + (list(_json_schluessel(daten)) if daten is not None else [])
    if any(n.lower() == "lang" for n in namen_q + namen_b):
        raise _Abl(Fehler.LANG_UNZULAESSIG, _VERBOTEN)
    if ("sesskey" in namen_q and r.id != "P11") or ("sesskey" in namen_b and r.id != "P9"):
        raise _Abl(Fehler.SESSKEY_UNZULAESSIG, _VERBOTEN)
    if not r.id.startswith("Y"):  # Policy §2.6: Regel 4 gilt nicht für Y1–Y3
        for namen in ([n for n, _ in query], [n for n, _ in form]):
            if len(namen) != len(set(namen)):
                raise _Abl(Fehler.PARAMETER_DOPPELT, _NAMEN)
        if set(n for n, _ in query) & set(n for n, _ in form):
            raise _Abl(Fehler.PARAMETER_KONFLIKT, _NAMEN)
        if r.query is not None:
            _pruefe_schema(r.query, query, r.query_namen_muster)
        if r.body is not None:
            _pruefe_schema(r.body, form, None)
    werte = dict(query + form)
    for a, b in r.gleich:
        if werte.get(a) != werte.get(b):
            raise _Abl(Fehler.PARAMETER_WERT, _SCHEMA)

    # JSON (§1.7 Batches, Y2)
    if r.json == "p11":
        _pruefe_batch(daten, werte.get("info"), kontext, kurs)
    elif r.json == "y2":
        if not isinstance(daten, dict) or any(s in k.lower() for k in _json_schluessel(daten) for s in _Y_ANMELDUNG):
            raise _Abl(Fehler.BODY_UNGUELTIG, _JSON)

    for bedingung in r.bedingungen:
        _pruefe_bedingung(bedingung, r, request, kontext, kurs, ursprung, werte, daten, y3_redirect)
    return werte


def _pruefe_header(r: R.Regel, request: httpx.Request) -> None:
    """Policy §1.8: Cookies nie an Y, nie `Authorization`; `Range` nur, wo die Regel es erlaubt."""
    namen = {k.lower() for k in request.headers.keys()}
    if request.headers.get_list("host") != [request.url.host]:  # Host nur aus der URL
        raise _Abl(Fehler.HEADER_UNZULAESSIG, _HEADER)
    if any("authorization" in n for n in namen):
        raise _Abl(Fehler.HEADER_UNZULAESSIG, _HEADER)
    if R.ist_y_host(request.url.host):
        if any("cookie" in n for n in namen):
            raise _Abl(Fehler.HEADER_UNZULAESSIG, _HEADER)
    elif namen - _HEADER_STANDARD - ({"range"} if r.range else set()):
        raise _Abl(Fehler.HEADER_UNZULAESSIG, _HEADER)
    if "range" in namen and (not r.range or not _RANGE.fullmatch(request.headers["range"])):
        raise _Abl(Fehler.HEADER_UNZULAESSIG, _HEADER)
    art = request.headers.get("content-type", "")
    if r.body_art == "form" and art != "application/x-www-form-urlencoded":
        raise _Abl(Fehler.BODY_UNGUELTIG, _HEADER)
    if r.body_art == "json" and art.split(";")[0].strip() != "application/json":
        raise _Abl(Fehler.BODY_UNGUELTIG, _HEADER)


def _pruefe_schema(schema, paare, namen_muster: str | None) -> None:
    for name, _ in paare:
        if name not in schema and not (namen_muster and re.fullmatch(namen_muster, name)):
            raise _Abl(Fehler.PARAMETER_UNBEKANNT, _SCHEMA)
    vorhanden = dict(paare)
    for name, param in schema.items():
        if param.pflicht and name not in vorhanden:
            raise _Abl(Fehler.PARAMETER_FEHLT, _SCHEMA)
    for name, wert in paare:
        if name in schema and not schema[name].typ.passt("" if wert is None else wert):
            raise _Abl(Fehler.PARAMETER_WERT, _SCHEMA)


def _pruefe_batch(daten, info, kontext: Kontext, kurs) -> None:
    """Policy §1.7: jedes Element einzeln; ein unzulässiges → nichts senden."""
    ungueltig = _Abl(Fehler.BATCH_UNGUELTIG, _JSON)
    if not isinstance(daten, list) or not 0 < len(daten) <= _MAX_BATCH:
        raise ungueltig
    namen = []
    for element in daten:
        if not isinstance(element, dict) or set(element) != {"index", "methodname", "args"}:
            raise ungueltig
        funktion = R.P11_FUNKTIONEN.get(element["methodname"]) if isinstance(element["methodname"], str) else None
        args = element["args"]
        if funktion is None or not isinstance(args, dict) or type(element["index"]) is not int:
            raise ungueltig
        if set(args) - set(funktion.args):
            raise ungueltig
        for name, (pruefer, pflicht) in funktion.args.items():
            if name in args:
                if not pruefer(args[name]):
                    raise ungueltig
            elif pflicht:
                raise ungueltig
        namen.append(element["methodname"])
    if sorted(e["index"] for e in daten) != list(range(len(daten))):
        raise ungueltig
    if info != ",".join(namen):
        raise ungueltig
    for element in daten:  # Policy §1.12: Rolle für kursgebundene Funktionen
        funktion = R.P11_FUNKTIONEN[element["methodname"]]
        if funktion.module_aus is not None:  # nur bekannte Module dieses Kurses und Typs
            kurs_arg, liste, typen = funktion.module_aus
            kurs_id = element["args"][kurs_arg]
            if not all(kontext.kurs_von_cm(e["id"]) == kurs_id and kontext.typ_von_cm(e["id"]) in typen
                       for e in element["args"][liste]):
                raise _Abl(Fehler.KURS_ZUORDNUNG, _BEDINGUNG)
        if funktion.vor_rolle:
            continue
        if funktion.kurs_arg is not None:
            kurs_id = element["args"][funktion.kurs_arg]
            if kurs_id != R.SITEID and kontext.rolle(kurs_id) is not Rolle.STUDIEREND:
                raise _Abl(Fehler.ROLLE_FEHLT, _BEDINGUNG)
        if funktion.kurs_aus_aufruf:
            if kurs is None:
                raise _Abl(Fehler.KURS_ZUORDNUNG, _BEDINGUNG)
            if kontext.rolle(kurs) is not Rolle.STUDIEREND:
                raise _Abl(Fehler.ROLLE_FEHLT, _BEDINGUNG)


def _ganz(wert) -> int | None:
    return int(wert) if isinstance(wert, str) and wert.isdigit() else None


def _pruefe_bedingung(b, r: R.Regel, request, kontext: Kontext, kurs, ursprung, werte: dict, daten,
                       y3_redirect=False) -> None:
    def nein(fehler: Fehler):
        raise _Abl(fehler, _BEDINGUNG)

    match b:
        case R.NurRedirectVon(regeln=quellen):
            if ursprung is None or ursprung.regel not in quellen:
                nein(Fehler.NUR_ALS_REDIRECT)
        case R.KursId(param=param):
            if kurs is None or _ganz(werte.get(param)) != kurs:
                nein(Fehler.KURS_ZUORDNUNG)
        case R.KursCm(param=param):
            cmid = _ganz(werte.get(param))
            if kurs is None or cmid is None or kontext.kurs_von_cm(cmid) != kurs:
                nein(Fehler.KURS_ZUORDNUNG)
        case R.RolleStudierend():
            if kurs is None:
                nein(Fehler.KURS_ZUORDNUNG)
            if kontext.rolle(kurs) is not Rolle.STUDIEREND:
                nein(Fehler.ROLLE_FEHLT)
        case R.VorRolleEinmal():
            rolle = kontext.rolle(kurs)
            if not (rolle is Rolle.STUDIEREND or (rolle is None and kontext.anzahl_gesendet(r.id, kurs) == 0)):
                nein(Fehler.ROLLE_FEHLT)
        case R.A1Erfuellt(param=param):
            cmid = _ganz(werte.get(param))
            if cmid is None or not kontext.a1_erfuellt(cmid):
                nein(Fehler.A1_FEHLT)
        case R.PraeferenzOk():
            if not kontext.praeferenz_ok:
                nein(Fehler.FORUM_PRAEFERENZ)
        case R.GebundenesA4Ziel():
            if kontext.a4_ziel is None or normalisiere(str(request.url)) != kontext.a4_ziel:
                nein(Fehler.HERKUNFT_FEHLT)
        case R.HoechstensEinmal():
            if kontext.anzahl_gesendet(r.id) > 0:
                nein(Fehler.LOGIN_LIMIT)
        case R.YtDlpAufruf():
            aufruf = kontext.aktueller_aufruf
            if aufruf is None:
                nein(Fehler.YTDLP_AUFRUF_FEHLT)
            video = None
            if r.id == "Y1" and request.url.path == "/watch":
                v = [w for n, w in _parameter(request.url.query, _BEDINGUNG) if n == "v"]
                video = v[0] if len(v) == 1 else ""
            elif r.id == "Y1" and request.url.host == "youtu.be":
                video = request.url.path.removeprefix("/")
            elif r.id == "Y2":
                video = daten.get("videoId")
            if video is not None and video != aufruf.video:
                nein(Fehler.YTDLP_AUFRUF_FEHLT)
        case R.AusHerkunft(regeln=quellen, kursgebunden=kursgebunden, ytdlp=ytdlp):
            if r.id == "Y3" and y3_redirect:
                return
            aufruf = kontext.aktueller_aufruf
            if not any(
                h.regel in (R.ERLAUBTE_ANTWORT_REGELN if quellen is None else quellen)
                and (not kursgebunden or (kurs is not None and h.kurs == kurs))
                and (not ytdlp or (aufruf is not None and h.aufruf == aufruf.id and h.video == aufruf.video))
                for h in kontext.herkuenfte(str(request.url))
            ):
                nein(Fehler.HERKUNFT_FEHLT)
        case R.PaulSitzung(menue=menue, body_feld=body_feld):
            sitzung = kontext.paul_sitzung
            if sitzung is None:
                nein(Fehler.PAUL_SITZUNG)
            if body_feld is not None and werte.get(body_feld) != sitzung:
                nein(Fehler.PAUL_SITZUNG)
            if menue is not None:
                teile = (werte.get("ARGUMENTS") or "").split(",")
                if len(teile) < 2 or teile[0] != f"-N{sitzung}" or teile[1] != f"-N{menue}":
                    nein(Fehler.PAUL_SITZUNG)
                zusatz_ok = all(t == "" or _PAUL_ZUSATZ.fullmatch(t) for t in teile[2:])
                aus_paul = (ursprung is not None and ursprung.regel.startswith("C")) or any(
                    (h.regel or "").startswith("C") for h in kontext.herkuenfte(str(request.url)))
                if not zusatz_ok and not aus_paul:
                    nein(Fehler.PAUL_SITZUNG)
        case _:
            raise TypeError("unbekannte Bedingung")
