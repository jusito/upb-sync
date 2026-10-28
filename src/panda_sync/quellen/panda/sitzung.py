"""Ein Login je Lauf; PANDA-HTML, AJAX und die rein lesende Kalenderkette."""

import json
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.geheim.register import SecretZuKurz
from panda_sync.netz.antwort import AntwortZuGross, AntwortZurueckgehalten, NetzFehler
from panda_sync.netz.client import KetteBeendet, PolicyAbgelehnt
from panda_sync.quellen.panda.seiten import PandaFehler, lese

PANDA = "https://panda.uni-paderborn.de"
HTML_LIMIT = 8 * 1024 * 1024
AJAX_LIMIT = 16 * 1024 * 1024
NETZFEHLER = (NetzFehler, AntwortZuGross, AntwortZurueckgehalten, PolicyAbgelehnt)


class Sitzung:
    def __init__(self, umgebung):
        self.u = umgebung
        self.sesskey = None
        self.profilzeitzone = ""
        self._versucht = False

    def abbrechen(self, fehler):
        self.u.kontext.abbrechen(fehler)
        raise PandaFehler(fehler)

    def login(self):
        if self._versucht or self.u.zugang is None:
            self.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)
        self._versucht = True
        try:
            with self.u.client.senden("GET", PANDA+"/login/index.php") as antwort:
                if antwort.status != 200:
                    self.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)
                soup = BeautifulSoup(antwort.inhalt(HTML_LIMIT), "html.parser")
            form = soup.select_one("form#login")
            if form is None or form.get("method", "").lower() != "post" or \
                    urljoin(PANDA, form.get("action", "")) != PANDA+"/login/index.php":
                self.abbrechen(Fehler.LOGIN_FORMULAR_UNBEKANNT)
            felder = form.select("[name]")
            namen = [f["name"] for f in felder]
            if len(namen) != len(set(namen)) or set(namen) - {"username", "password", "logintoken", "anchor"} or \
                    not {"username", "password", "logintoken"} <= set(namen):
                self.abbrechen(Fehler.LOGIN_FORMULAR_UNBEKANNT)
            token = form.select_one('[name="logintoken"]').get("value", "")
            self.u.register.merke(token)
            body = {"username": self.u.zugang.benutzer, "password": self.u.zugang.passwort, "logintoken": token}
            if "anchor" in namen:
                if form.select_one('[name="anchor"]').get("value", ""):
                    self.abbrechen(Fehler.LOGIN_FORMULAR_UNBEKANNT)
                body["anchor"] = ""
            with self.u.client.senden("POST", PANDA+"/login/index.php", form=body) as antwort:
                if antwort.status == 200:
                    self._loginseite(antwort.inhalt(HTML_LIMIT))
                else:
                    self._loginredirect(antwort)
            soup = self.seite("/my/courses.php", "courses")
            cfg = None
            for script in soup.select("script"):
                match = re.search(r"\bM\.cfg\s*=\s*(\{.*?\})\s*;", script.get_text(), re.S)
                if match:
                    cfg = json.loads(match[1])
                    break
            if not isinstance(cfg, dict) or cfg.get("wwwroot") != PANDA:
                self.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)
            self.sesskey = cfg["sesskey"]
            self.u.register.merke(self.sesskey)
            self.profilzeitzone = str(cfg.get("usertimezone", ""))
        except PandaFehler:
            raise
        except (*NETZFEHLER, ValueError, KeyError, TypeError, SecretZuKurz):
            self.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)

    def _loginredirect(self, antwort):
        naechste = self.u.client.redirect(antwort)
        if isinstance(naechste, KetteBeendet):
            return
        if not hasattr(naechste, "inhalt"):
            self.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)
        with naechste:
            ende = self.u.client.redirect(naechste)
            if not isinstance(ende, KetteBeendet):
                if hasattr(ende, "close"):
                    ende.close()
                self.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)

    def _loginseite(self, roh):
        soup = BeautifulSoup(roh, "html.parser")
        box = soup.select_one('.confirmation, .box.generalbox, [data-region="confirmation"]')
        text = box.get_text(" ", strip=True).casefold() if box else ""
        passwort = "password" in text or "kennwort" in text or "passwort" in text
        if passwort and ("has expired" in text or "ist abgelaufen" in text):
            self.abbrechen(Fehler.PASSWORT_ABGELAUFEN)
        if passwort and ("will expire in" in text or re.search(r"läuft in \d+ tagen ab", text)):
            self.u.log.ereignis(stufe="warnung", quelle="panda", fehler=Fehler.PASSWORT_LAEUFT_AB)
            return
        self.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)

    def pruefe_redirect(self, antwort):
        ziel = urlsplit(urljoin(antwort.url, antwort.kopf.get("location", "")))
        if ziel.hostname == "panda.uni-paderborn.de" and ziel.path == "/login/index.php":
            self.abbrechen(Fehler.SITZUNG_VERLOREN)

    def seite(self, pfad, typ, *, kurs=None, cmid=None):
        with self.u.client.senden("GET", urljoin(PANDA, pfad), kurs=kurs) as antwort:
            self.pruefe_redirect(antwort)
            if antwort.status != 200:
                raise PandaFehler(Fehler.SEITE_UNERKANNT)
            try:
                return lese(antwort.inhalt(HTML_LIMIT), typ, kurs=kurs, cmid=cmid)
            except PandaFehler as exc:
                if exc.fehler == Fehler.SITZUNG_VERLOREN:
                    self.abbrechen(exc.fehler)
                raise

    def ajax(self, aufrufe, *, kurs=None):
        body = [{"index": n, "methodname": name, "args": args} for n, (name, args) in enumerate(aufrufe)]
        query = {"sesskey": self.sesskey, "info": ",".join(n for n, _ in aufrufe)}
        with self.u.client.senden("POST", PANDA+"/lib/ajax/service.php", query=query, json=body, kurs=kurs) as antwort:
            self.pruefe_redirect(antwort)
            if antwort.status != 200:
                raise PandaFehler(Fehler.SEITE_UNERKANNT)
            try:
                daten = json.loads(antwort.inhalt(AJAX_LIMIT))
                if not isinstance(daten, list) or len(daten) != len(body):
                    raise ValueError
                result = []
                for item in daten:
                    if item.get("error") is not False:
                        if item.get("exception", {}).get("errorcode") in ("servicerequireslogin", "invalidsesskey"):
                            self.abbrechen(Fehler.SITZUNG_VERLOREN)
                        raise ValueError
                    result.append(item["data"])
                return result
            except (ValueError, KeyError, TypeError, AttributeError):
                raise PandaFehler(Fehler.SEITE_UNERKANNT) from None

    def kalender_ics(self):
        with self.u.client.senden("GET", PANDA+"/calendar/export.php") as antwort:
            self.pruefe_redirect(antwort)
            if antwort.status != 200:
                raise PandaFehler(Fehler.SEITE_UNERKANNT)
            soup = BeautifulSoup(antwort.inhalt(HTML_LIMIT), "html.parser")
            feld = soup.select_one('input[name="sesskey"]')
            if feld is None or feld.get("value") != self.sesskey:
                raise PandaFehler(Fehler.SEITE_UNERKANNT)
        form = {"sesskey": self.sesskey, "_qf__core_calendar_export_form": "1", "events[exportevents]": "all",
                "period[timeperiod]": "custom", "export": "Export"}
        with self.u.client.senden("POST", PANDA+"/calendar/export.php", form=form) as antwort:
            self.pruefe_redirect(antwort)
            ziel = antwort.kopf.get("location", "")
            token = parse_qs(urlsplit(ziel).query).get("authtoken", [])
            if len(token) != 1:
                raise PandaFehler(Fehler.SEITE_UNERKANNT)
            try:
                self.u.register.merke(token[0])
            except SecretZuKurz:
                raise PandaFehler(Fehler.SEITE_UNERKANNT) from None
            export = self.u.client.redirect(antwort)
            if not hasattr(export, "inhalt"):
                raise PandaFehler(Fehler.SEITE_UNERKANNT)
            with export:
                if export.status != 200 or export.regel != "P10":
                    raise PandaFehler(Fehler.SEITE_UNERKANNT)
                return export.inhalt(HTML_LIMIT)
