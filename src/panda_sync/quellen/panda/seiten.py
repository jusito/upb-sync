"""PANDA-Seiten nur nach positivem Struktur- und Identitätsnachweis lesen."""

from bs4 import BeautifulSoup

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.termine.panda import AktivitaetsDatum


class PandaFehler(Exception):
    def __init__(self, fehler):
        super().__init__(fehler.value)
        self.fehler = fehler


def lese(roh, typ, *, kurs=None, cmid=None):
    soup = BeautifulSoup(roh, "html.parser")
    body = soup.body
    if body and body.get("id") == "page-login-index":
        raise PandaFehler(Fehler.SITZUNG_VERLOREN)
    ids = {"kurs": {"page-course-view-topics", "page-course-view-section", "page-course-view-weeks"},
           "grade": {"page-grade-report-user-index"}, "courses": {"page-my-index", "page-my-courses"}}
    erlaubt = ids.get(typ, {f"page-mod-{typ}-view"})
    if body is None or body.get("id") not in erlaubt or not soup.select_one("#region-main"):
        raise PandaFehler(Fehler.SEITE_UNERKANNT)
    classes = body.get("class", [])
    if kurs is not None and f"course-{kurs}" not in classes:
        raise PandaFehler(Fehler.SEITE_UNERKANNT)
    if cmid is not None and f"cmid-{cmid}" not in classes:
        raise PandaFehler(Fehler.SEITE_UNERKANNT)
    return soup


def datumszeilen(knoten, cmid, modul, name, seite):
    result = []
    for zeile in knoten.select('.activity-dates > div'):
        strong = zeile.find('strong')
        if strong is None:
            raise PandaFehler(Fehler.SEITE_UNERKANNT)
        label = strong.get_text(' ', strip=True)
        text = zeile.get_text(' ', strip=True)
        if not label or not text.startswith(label):
            raise PandaFehler(Fehler.SEITE_UNERKANNT)
        result.append(AktivitaetsDatum(cmid, modul, seite, name, label, text[len(label):].strip()))
    return tuple(result)
