"""ViMP V1 → V2, Quellenwahl aus Embed-Daten; jede weitere URL durch die Policy."""

import html
import json
import re
from urllib.parse import parse_qsl, urljoin, urlsplit
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.geheim.register import SecretZuKurz
from panda_sync.medien.download import MedienFehler
from panda_sync.netz.kontext import Herkunft


def _registriere(url, register):
    u = urlsplit(url)
    if u.path.startswith("/getMedium/"):
        register.merke(u.path.rsplit("/", 1)[-1].removesuffix(".mp4"))
    for _, wert in parse_qsl(u.query, keep_blank_values=True):
        if wert:
            register.merke(wert)


def bereite_vor(link, umgebung):
    if link.cmid is None:
        raise MedienFehler(Fehler.VIMP_STRUKTUR, schritt="vimp_cmid")
    umgebung.log.ereignis(schritt="vimp_embed", ids=[link.kurs, link.cmid])
    with umgebung.client.senden("GET", link.url, kurs=link.kurs) as a:
        if a.status != 200:
            raise MedienFehler(Fehler.VIMP_STRUKTUR, schritt="vimp_embed_status")
        text = a.inhalt(2 * 1024 * 1024).decode("utf-8", "replace")
    schritt = "vimp_sources"
    defekt = False
    try:
        match = re.search(r'["\']?sources["\']?\s*:\s*(\[)', text)
        if not match:
            raise ValueError
        sources, _ = json.JSONDecoder().raw_decode(text[match.start(1) :])
        schritt = "vimp_registrierung"
        # Alle Quell-Keys/-Tokens registrieren, bevor daraus etwas persistieren könnte.
        for source in sources:
            source["src"] = urljoin(link.url, html.unescape(source["src"]))
            _registriere(source["src"], umgebung.register)

        def hoehe(source):
            if isinstance(source.get("height"), int):
                return source["height"]
            label = source.get("label", "")
            if label.upper() == "FHD":
                return 1080
            m = re.fullmatch(r"([0-9]+)p?", label)
            return int(m[1]) if m else None

        schritt = "vimp_quellenwahl"
        kleiner = [s for s in sources if hoehe(s) is not None and hoehe(s) <= 720]
        fallback = [s for s in sources if hoehe(s) is not None and hoehe(s) <= 1080]
        if kleiner:
            source = max(kleiner, key=hoehe)
        elif fallback:
            source = min(fallback, key=hoehe)
        else:
            # Unbekanntes Default-Label bleibt wie bisher zulässig; Zielgrenze erzwingt ffmpeg.
            source = next(s for s in sources if s.get("selected") is True)
        v3 = source["src"]
        schritt = "vimp_medienpfad"
        if not re.fullmatch(r"/getMedium/[^/]+\.mp4", urlsplit(v3).path):
            raise ValueError
        schritt = "vimp_playercomm"
        m = re.search(r'jQuery\.get\(\s*(["\'])(.*?)\1', text, re.S)
        if not m:
            raise ValueError
        v2 = urljoin(link.url, html.unescape(m[2].replace("\\/", "/")))
        _registriere(v2, umgebung.register)
        schritt = "vimp_dauer"
        m = re.search(r'videoDuration["\']?\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)', text)
        if not m:
            raise ValueError
        dauer = float(m[1])
    except ValueError, TypeError, KeyError, StopIteration, SecretZuKurz:
        defekt = True
    if defekt:  # keine verkettete Parserexception mit Antworttext/Quellwerten
        raise MedienFehler(Fehler.VIMP_STRUKTUR, schritt=schritt)
    umgebung.kontext.merke_link(v2, Herkunft("V1", link.kurs))
    umgebung.kontext.merke_link(v3, Herkunft("V1", link.kurs))
    umgebung.log.ereignis(schritt="vimp_playercomm_abruf", ids=[link.kurs, link.cmid])
    with umgebung.client.senden("GET", v2, kurs=link.kurs) as a:
        if a.status != 200:
            raise MedienFehler(Fehler.VIMP_STRUKTUR, schritt="vimp_playercomm_status")
    return v3, dauer
