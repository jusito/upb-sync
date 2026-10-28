"""PolicyClient: prüfen → senden → loggen. Weiterleitungen nur Schritt für Schritt.

Jeder Request wird gebaut, von `policy.pruefe` geprüft und nur als
`GepruefterRequest` an den Transport gegeben. Cookies hält der Client nur im
Speicher, je exaktem Host; an Y-Hosts gehen nie Cookies (Policy §1.8). Jeder
gesendete und jeder abgelehnte Request ergibt genau eine Logzeile (§1.10).
"""

import time
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister, SecretZuKurz
from panda_sync.netz import policy, regeln
from panda_sync.netz.antwort import Antwort, AntwortZuGross, AntwortZurueckgehalten, NetzFehler, netzklasse
from panda_sync.netz.kontext import Aufruf, Kontext, Ursprung, _Y3Weiterleitung
from panda_sync.netz.transport import Transport

__all__ = [
    "PolicyClient", "PolicyAbgelehnt", "NetzFehler", "AntwortZuGross", "AntwortZurueckgehalten", "Antwort",
    "KetteBeendet", "ZielNurGelesen", "ZielAbgelehnt",
]

STANDARD_TIMEOUT = {"connect": 10.0, "read": 60.0, "write": 60.0, "pool": 10.0}
MAX_SPRUENGE = 5
_REDIRECT_STATUS = (301, 302, 303, 307, 308)
_METHODEN = ("GET", "POST", "PUT", "HEAD", "DELETE", "PATCH", "OPTIONS")
_ENDZIELE = {r.id: (r.hosts[0], r.endziel) for r in regeln.REGELN if r.endziel}
_MIT_307 = {r.id for r in regeln.REGELN if r.redirect_307}


class PolicyAbgelehnt(Exception):
    """Request nicht gesendet. Trägt nur Fehlercode und Regel-ID."""

    def __init__(self, fehler: Fehler, regel: str | None) -> None:
        super().__init__(fehler.value)
        self.fehler = fehler
        self.regel = regel


@dataclass(frozen=True)
class KetteBeendet:
    """Ziel ist das Endziel der Regel (z. B. `/my/` bei P2): nicht abgerufen, kein Fehler."""

    regel: str


@dataclass(frozen=True)
class ZielNurGelesen:
    """Ziel nur als Datum (P5 `url`), nicht abgerufen."""

    url: str


@dataclass(frozen=True)
class ZielAbgelehnt:
    fehler: Fehler
    schritt: str | None = None


@dataclass(frozen=True, repr=False)
class _Y3AntwortNachweis:
    """Freigabefakten des Clients; mutable Antwortfelder stiften keine Herkunft."""

    client: object
    aufruf: Aufruf
    bindung: tuple
    headers: tuple[tuple[str, str], ...]


def _y3_bindung(a):
    return (a.methode, a.url, a.regel, a.kette, a.ursprung, a.sprung, a.status, a.kopf.get("location"))


def _timeout(timeout) -> dict:
    if timeout is None:
        return dict(STANDARD_TIMEOUT)
    if isinstance(timeout, (int, float)):
        return {k: float(timeout) for k in STANDARD_TIMEOUT}
    return {**STANDARD_TIMEOUT, **timeout}


class PolicyClient:
    def __init__(self, kontext: Kontext, log: Log, register: SecretRegister, transport: Transport,
                 *, quelle: str | None = None) -> None:
        self._kontext = kontext
        self._log = log
        self._register = register
        self._transport = transport
        self._quelle = quelle
        self._cookies: dict[str, dict[str, str]] = {}
        self._y3_client = object()

    def _protokolliere(self, *, methode: str, host: str | None, **felder) -> None:
        self._log.ereignis(
            quelle=self._quelle,
            methode=methode if methode in _METHODEN else None,
            host=host if host and regeln.host_bekannt(host) else None,
            **felder,
        )

    def senden(self, methode: str, url: str, *, query=None, form=None, json=None, content=None,
               headers=None, range=None, kurs=None, ursprung: Ursprung | None = None, timeout=None) -> Antwort:
        methode = methode.upper()
        kopf = dict(headers or {})
        host = None
        try:
            ziel = httpx.URL(url)
            if query:
                ziel = ziel.copy_merge_params(query)
            host = ziel.host
            if not regeln.ist_y_host(host):
                if any(k.lower() == "cookie" for k in kopf):  # Cookies setzt nur der Client (§1.8)
                    self._protokolliere(methode=methode, host=host, stufe="warnung",
                                        fehler=Fehler.HEADER_UNZULAESSIG)
                    raise PolicyAbgelehnt(Fehler.HEADER_UNZULAESSIG, None)
                if self._cookies.get(host):
                    kopf["Cookie"] = "; ".join(f"{n}={w}" for n, w in self._cookies[host].items())
            if range is not None:
                start, ende = range
                kopf["Range"] = f"bytes={start}-{'' if ende is None else ende}"
            request = httpx.Request(methode, ziel, data=form, json=json, content=content, headers=kopf,
                                    extensions={"timeout": _timeout(timeout)})
        except (httpx.InvalidURL, ValueError, TypeError):
            self._protokolliere(methode=methode, host=host, stufe="warnung", fehler=Fehler.POLICY_URL)
            raise PolicyAbgelehnt(Fehler.POLICY_URL, None) from None

        aufruf = self._kontext.aktueller_aufruf
        weiterleitung = self._kontext._y3_weiterleitung
        ergebnis = policy.pruefe(request, self._kontext, kurs=kurs, ursprung=ursprung, eingabe_url=url,
                                _client=self._y3_client)
        if isinstance(ergebnis, policy.Abgelehnt):
            self._protokolliere(methode=methode, host=host, stufe="warnung", regel=ergebnis.regel,
                                fehler=ergebnis.fehler)
            raise PolicyAbgelehnt(ergebnis.fehler, ergebnis.regel)

        regel = ergebnis.regel
        self._kontext.vermerke(regel.id, kurs)  # vor dem Senden: zählt auch bei Timeout (N-18)
        if ergebnis.a4_ziel is not None:
            self._kontext.binde_a4(ergebnis.a4_ziel)
        beginn = time.monotonic()
        art = None
        try:
            response = self._transport.sende(ergebnis.request)
        except httpx.TimeoutException as exc:
            art = "timeout"
            klasse = netzklasse(exc)
        except httpx.TransportError as exc:
            art = "netz"
            klasse = netzklasse(exc)
        dauer_ms = int((time.monotonic() - beginn) * 1000)
        if art is not None:  # außerhalb des except-Blocks: kein __context__ mit URL
            self._netzdiagnose("netz_kopf", klasse, kurs)
            self._protokolliere(methode=methode, host=host, stufe="fehler", regel=regel.id, dauer_ms=dauer_ms,
                                fehler=Fehler.NETZ_TIMEOUT if art == "timeout" else Fehler.NETZ_FEHLER)
            raise NetzFehler(art)

        if not self._uebernimm_cookies(host, response):
            # Ein Cookie-Wert unter 4 Byte ist als Secret nicht erkennbar: Antwort nicht freigeben, Lauf abbrechen
            response.close()
            self._kontext.abbrechen(Fehler.SECRET_ZU_KURZ)
            self._protokolliere(methode=methode, host=host, stufe="fehler", regel=regel.id,
                                status=response.status_code, dauer_ms=dauer_ms, fehler=Fehler.SECRET_ZU_KURZ)
            raise AntwortZurueckgehalten(Fehler.SECRET_ZU_KURZ)
        self._protokolliere(methode=methode, host=host, regel=regel.id, status=response.status_code,
                            dauer_ms=dauer_ms)
        antwort = Antwort(response, methode=methode, url=str(request.url), regel=regel.id,
                       kette=ursprung.kette if ursprung is not None else regel.id, ursprung=ursprung,
                       ziel_nur_lesen=regel.ziel_nur_lesen,
                       diagnose=lambda klasse: self._netzdiagnose("netz_body", klasse, kurs),
                       _y3=regel.id == "Y3",
                       _beim_schliessen=self._schliesse_y3_nachweis if regel.id == "Y3" else None)
        if (regel.id == "Y3" and aufruf is not None and aufruf == self._kontext.aktueller_aufruf
                and (kurs is None or kurs == aufruf.kurs) and (ursprung is None or weiterleitung is not None)):
            headers = tuple((n, v) for n, v in request.headers.items() if n in ("range", "accept-encoding"))
            self._kontext._y3_antworten[antwort] = _Y3AntwortNachweis(
                self._y3_client, aufruf, _y3_bindung(antwort), headers)
        return antwort

    def _netzdiagnose(self, schritt, klasse, kurs):
        # Keine Requestfelder: der Request wurde bereits genau einmal protokolliert.
        self._log.ereignis(quelle=self._quelle, schritt=schritt, vergleich=klasse,
                           ids=[kurs] if type(kurs) is int and kurs >= 0 else [])

    def _uebernimm_cookies(self, host: str, response: httpx.Response) -> bool:
        """Registriert und speichert Cookies; False, wenn ein Wert zu kurz zum Erkennen ist (nichts gespeichert)."""
        neue = []
        for zeile in response.headers.get_list("set-cookie"):
            paar, _, attribute = zeile.partition(";")
            name, sep, wert = paar.strip().partition("=")
            if not sep or not name:
                continue
            try:
                self._register.merke(wert)
            except SecretZuKurz:
                return False
            neue.append((name, wert, attribute))
        for name, wert, attribute in neue:
            if regeln.ist_y_host(host):
                continue  # Policy §1.8: an Y-Hosts gehen keine Cookies, also auch keine speichern
            geloescht = any(a.strip().lower() in ("max-age=0", "max-age=-1") for a in attribute.split(";"))
            jar = self._cookies.setdefault(host, {})
            if geloescht or not wert:
                jar.pop(name, None)
            else:
                jar[name] = wert
        return True

    # Weiterleitungen, Policy §1.6

    def redirect(self, antwort: Antwort, *, kurs=None):
        if antwort._y3 or antwort.regel == "Y3":
            return self._folge_y3(antwort, kurs=kurs)
        ort = antwort.kopf.get("location")
        if antwort.status not in _REDIRECT_STATUS or not ort:
            return self._abgelehnt(Fehler.REDIRECT_ZIEL_ABGELEHNT, antwort.regel)
        if antwort.status in (307, 308) and antwort.methode != "GET" and antwort.regel not in _MIT_307:
            return self._abgelehnt(Fehler.REDIRECT_ZIEL_ABGELEHNT, antwort.regel)
        return self._folge(antwort, urljoin(antwort.url, ort), "location", kurs)

    def ziel(self, url: str, *, art: str, von: Antwort, kurs=None):
        """PAUL-`refresh`-Header und JS-Weiterleitungen: neuer, voll geprüfter GET."""
        if art not in ("refresh", "js"):
            raise ValueError("art muss refresh oder js sein")
        if von._y3 or von.regel == "Y3":
            return self._y3_abgelehnt(Fehler.HERKUNFT_FEHLT, "youtube_redirect_herkunft")
        return self._folge(von, urljoin(von.url, url), art, kurs)

    def _y3_diagnose(self, schritt):
        aufruf = self._kontext.aktueller_aufruf
        self._log.ereignis(quelle=self._quelle, schritt=schritt, ids=[aufruf.kurs] if aufruf else [])

    def _schliesse_y3_nachweis(self, antwort):
        self._kontext._y3_antworten.pop(antwort, None)
        n = self._kontext._y3_weiterleitung
        if n is not None and n.quelle is antwort:
            self._kontext._y3_weiterleitung = None

    def _y3_abgelehnt(self, fehler, schritt):
        self._y3_diagnose(schritt)
        self._abgelehnt(fehler, "Y3")
        return ZielAbgelehnt(fehler, schritt)

    def _folge_y3(self, von, *, kurs):
        nachweis = self._kontext._y3_antworten.get(von)
        if nachweis is not None and nachweis.client is self._y3_client:
            self._kontext._y3_antworten.pop(von)
        if (nachweis is None or nachweis.client is not self._y3_client or von.geschlossen
                or nachweis.aufruf != self._kontext.aktueller_aufruf
                or (kurs is not None and kurs != nachweis.aufruf.kurs)
                or nachweis.bindung != _y3_bindung(von)):
            return self._y3_abgelehnt(Fehler.HERKUNFT_FEHLT, "youtube_redirect_herkunft")
        _, url, _, _, _, vorheriger_sprung, status, location = nachweis.bindung
        if status not in _REDIRECT_STATUS or not location:
            return self._y3_abgelehnt(Fehler.REDIRECT_ZIEL_ABGELEHNT, "youtube_redirect_location")
        sprung = vorheriger_sprung + 1
        if sprung > MAX_SPRUENGE:
            return self._y3_abgelehnt(Fehler.REDIRECT_LIMIT, "youtube_redirect_limit")
        ziel = None
        try:
            roh = urljoin(url, location)
            ziel = str(httpx.URL(roh))
        except (ValueError, httpx.InvalidURL):
            pass
        if ziel is None:
            return self._y3_abgelehnt(Fehler.REDIRECT_ZIEL_ABGELEHNT, "youtube_redirect_location")
        ursprung = Ursprung("Y3", "location", "Y3", sprung)
        self._kontext._y3_weiterleitung = _Y3Weiterleitung(
            self._y3_client, nachweis.aufruf, von, ziel, ursprung, nachweis.headers)
        abgelehnt = False
        try:
            antwort = self.senden("GET", roh, kurs=nachweis.aufruf.kurs,
                                  headers={n.title(): v for n, v in nachweis.headers}, ursprung=ursprung)
        except PolicyAbgelehnt:
            abgelehnt = True
        finally:
            self._kontext._y3_weiterleitung = None
        if abgelehnt:
            self._y3_diagnose("youtube_redirect_ziel")
            return ZielAbgelehnt(Fehler.REDIRECT_ZIEL_ABGELEHNT, "youtube_redirect_ziel")
        self._y3_diagnose("youtube_redirect")
        return antwort

    def _folge(self, von: Antwort, ziel: str, art: str, kurs):
        sprung = von.sprung + 1
        if sprung > MAX_SPRUENGE:
            return self._abgelehnt(Fehler.REDIRECT_LIMIT, von.regel)
        if von.kette in _ENDZIELE and self._ist_endziel(ziel, *_ENDZIELE[von.kette]):
            self._protokolliere(methode="GET", host=None, regel=von.kette, schritt="kette_beendet")
            return KetteBeendet(von.kette)
        if von.ziel_nur_lesen:
            self._protokolliere(methode="GET", host=None, regel=von.regel, schritt="ziel_nur_gelesen")
            return ZielNurGelesen(ziel)
        try:
            return self.senden("GET", ziel, kurs=kurs,
                               ursprung=Ursprung(regel=von.regel, art=art, kette=von.kette, sprung=sprung))
        except PolicyAbgelehnt:
            return ZielAbgelehnt(Fehler.REDIRECT_ZIEL_ABGELEHNT)

    @staticmethod
    def _ist_endziel(ziel: str, host: str, pfad: str) -> bool:
        try:
            u = httpx.URL(ziel)
        except httpx.InvalidURL:
            return False
        return u.scheme == "https" and u.host == host and u.path == pfad and not u.query and u.port is None

    def _abgelehnt(self, fehler: Fehler, regel: str | None) -> ZielAbgelehnt:
        self._protokolliere(methode="GET", host=None, stufe="warnung", regel=regel, fehler=fehler)
        return ZielAbgelehnt(fehler)

    def schliessen(self) -> None:
        for a, n in list(self._kontext._y3_antworten.items()):
            if n.client is self._y3_client:
                self._kontext._y3_antworten.pop(a, None)
        n = self._kontext._y3_weiterleitung
        if n is not None and n.client is self._y3_client:
            self._kontext._y3_weiterleitung = None
        self._transport.schliessen()
