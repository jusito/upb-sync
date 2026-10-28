"""Aktivitätsseiten lesen und belegte Medienlinks an E übergeben; keine Downloads."""

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.geheim.register import SecretZuKurz
from panda_sync.medien.auftrag import Art, MedienLink
from panda_sync.netz.client import ZielNurGelesen
from panda_sync.netz.kontext import Herkunft, video_id
from panda_sync.quellen.panda.seiten import PandaFehler, datumszeilen, lese
from panda_sync.quellen.panda.sitzung import HTML_LIMIT, PANDA
from panda_sync.termine.panda import Seite


@dataclass(frozen=True)
class AktivitaetsSeite:
    html: str | None
    links: tuple[MedienLink, ...] = ()
    daten: tuple = ()
    aufgabenseite: bool = False
    status: dict | None = None


def medienlinks(html, umgebung, *, regel, kurs, ordner, cmid=None):
    soup = BeautifulSoup(html, 'html.parser')
    result = {}
    for node in soup.select('a[href], img[src], source[src], video[src], iframe[src]'):
        url = urljoin(PANDA, node.get('href') or node.get('src'))
        try:
            teile = urlsplit(url)
            query = parse_qs(teile.query, keep_blank_values=True)
        except ValueError:
            continue
        if 'lang' in query:
            continue
        if teile.scheme != 'https' or teile.username or teile.password:
            continue
        art = None
        if teile.hostname == 'panda.uni-paderborn.de' and teile.path.startswith('/pluginfile.php/'):
            if '/assignfeedback_' in teile.path:
                continue
            art = Art.VIDEO if node.name in ('video', 'source') or 'mediafallbacklink' in node.get('class', []) else Art.DATEI
        elif teile.hostname == 'videos.uni-paderborn.de' and teile.path == '/media/embed':
            for key in ('key', 'token'):
                for secret in query.get(key, []):
                    try:
                        umgebung.register.merke(secret)
                    except SecretZuKurz:
                        raise PandaFehler(Fehler.SEITE_UNERKANNT) from None
            if node.name != 'iframe':
                continue
            if regel != 'P5':
                raise PandaFehler(Fehler.SEITE_UNERKANNT)
            art = Art.VIMP
        elif video_id(url) is not None:
            art = Art.YOUTUBE
        if art is None:
            continue
        umgebung.kontext.merke_link(url, Herkunft(regel=regel, kurs=kurs))
        vorher = result.get(url)
        if vorher is None or art == Art.VIDEO:
            result[url] = MedienLink(art, url, kurs, Path(ordner), cmid)
    return tuple(result.values())


def lese_aktivitaet(sitzung, aktivitaet, kurs, ordner):
    u = sitzung.u
    cmid, typ = aktivitaet.id, aktivitaet.module
    if typ in ('quiz', 'workshop'):
        u.log.ereignis(stufe='info', quelle='panda', ids=[cmid],
                      fehler=Fehler.GESPERRT_D42 if typ == 'quiz' else Fehler.GESPERRT_N27)
        return AktivitaetsSeite(None)
    if typ not in ('resource', 'folder', 'page', 'url', 'vimp', 'assign'):
        return AktivitaetsSeite(None)
    url = PANDA+f'/mod/{typ}/view.php?id={cmid}'
    with u.client.senden('GET', url, kurs=kurs) as antwort:
        sitzung.pruefe_redirect(antwort)
        if antwort.status in (301, 302, 303, 307, 308):
            if typ == 'url':
                ziel = u.client.redirect(antwort, kurs=kurs)
                if not isinstance(ziel, ZielNurGelesen):
                    raise PandaFehler(Fehler.SEITE_UNERKANNT)
                html = '<a href="'+ziel.url.replace('&', '&amp;').replace('"', '&quot;')+'">Ziel</a>'
                links = medienlinks(html, u, regel='P5', kurs=kurs, ordner=ordner, cmid=cmid) if video_id(ziel.url) else ()
                return AktivitaetsSeite(html, links)
            ziel = urljoin(url, antwort.kopf.get('location', ''))
            teile = urlsplit(ziel)
            if typ != 'resource' or teile.hostname != 'panda.uni-paderborn.de' or not teile.path.startswith('/pluginfile.php/') or 'lang' in parse_qs(teile.query):
                raise PandaFehler(Fehler.SEITE_UNERKANNT)
            u.kontext.merke_link(ziel, Herkunft(regel='P5', kurs=kurs))
            return AktivitaetsSeite('', (MedienLink(Art.DATEI, ziel, kurs, Path(ordner), cmid),))
        if antwort.status != 200:
            raise PandaFehler(Fehler.SEITE_UNERKANNT)
        try:
            soup = lese(antwort.inhalt(HTML_LIMIT), typ, kurs=kurs, cmid=cmid)
        except PandaFehler as exc:
            if exc.fehler == Fehler.SITZUNG_VERLOREN:
                sitzung.abbrechen(exc.fehler)
            raise
    main = soup.select_one('#region-main')
    if typ == 'assign':
        intro = main.select_one('#intro, .intro, .activity-description')
        status = main.select_one('.submissionstatustable')
        if intro is None or status is None:
            raise PandaFehler(Fehler.ABGABE_UNBEKANNT)
        eigene = main.select_one('.fileuploadsubmission')
        eigene_links = medienlinks(str(eigene or ''), u, regel='P5', kurs=kurs, ordner=Path(ordner)/'eigene_abgabe', cmid=cmid)
        if eigene and eigene.select('a[href]') and not eigene_links:
            raise PandaFehler(Fehler.ABGABE_UNBEKANNT)
        links = medienlinks(str(intro), u, regel='P5', kurs=kurs, ordner=ordner, cmid=cmid)+eigene_links
        daten = datumszeilen(main, cmid, typ, aktivitaet.name, Seite.AUFGABE)
        statuswerte = {}
        for row in status.select('tr'):
            cells = row.find_all(['th', 'td'], recursive=False)
            if len(cells) == 2:
                statuswerte[cells[0].get_text(' ', strip=True)] = cells[1].get_text(' ', strip=True)
        return AktivitaetsSeite(str(intro), links, daten, True, statuswerte)
    if typ == 'folder':
        content = main.select_one('.foldertree')
    elif typ == 'page':
        content = main.select_one('.box.generalbox, .mod_pagecontent')
    elif typ == 'url':
        content = main.select_one('.urlworkaround')
    else:
        content = main
    if content is None:
        raise PandaFehler(Fehler.SEITE_UNERKANNT)
    links = medienlinks(str(content), u, regel='P5', kurs=kurs, ordner=ordner, cmid=cmid)
    if typ in ('resource', 'vimp') and not links:
        raise PandaFehler(Fehler.SEITE_UNERKANNT)
    return AktivitaetsSeite(str(content), links)
