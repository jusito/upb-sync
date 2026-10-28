"""P13-Zeilen lesen; fehlende Bewertungen berechtigen zu keiner Entfernung alter Exporte."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.quellen.panda.seiten import PandaFehler


@dataclass(frozen=True)
class Bewertung:
    cmid: int
    werte: dict[str, str]
    feedback: str
    unbewertet: bool


def lese_bewertungen(soup, module):
    tabelle = soup.select_one("table.user-grade")
    if tabelle is None:
        raise PandaFehler(Fehler.BEWERTUNG_UNBEKANNT)
    result = {}
    for row in tabelle.select("tr"):
        cmids = set()
        for link in row.select('.column-itemname a[href]'):
            url = urlsplit(link["href"])
            match = re.fullmatch(r"/mod/([a-z_]+)/view\.php", url.path)
            ids = parse_qs(url.query).get("id", [])
            if url.hostname == "panda.uni-paderborn.de" and match and len(ids) == 1 and ids[0].isdigit():
                cmid = int(ids[0])
                if module.get(cmid) == match[1]:
                    cmids.add(cmid)
        if not cmids:
            continue
        if len(cmids) != 1:
            raise PandaFehler(Fehler.BEWERTUNG_UNBEKANNT)
        cmid = cmids.pop()
        if cmid in result:
            raise PandaFehler(Fehler.BEWERTUNG_UNBEKANNT)
        werte = {name: cell.get_text(" ", strip=True) for name in ('grade', 'range', 'percentage', 'lettergrade', 'rank', 'weight')
                 if (cell := row.select_one('.column-'+name)) is not None}
        feedback = row.select_one('.column-feedback')
        grade = row.select_one('.column-grade')
        unbewertet = werte.get('grade') == '-' and grade is not None and not grade.select('.dimmed_text, .hidden') and \
            not set(grade.get('class', [])) & {'dimmed_text', 'hidden', 'gradingerror'}
        result[cmid] = Bewertung(cmid, werte, feedback.decode_contents() if feedback else "", unbewertet)
    return result
