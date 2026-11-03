"""Migration ohne eigenen Schritt (Plan Medien-zweistufig §4.5; M19).

Ausgangsstand wie 131b068 nach einem Encoderfehler: vollständiger ViMP-Quellcache in `teile`, kein Auftrag,
kein Kodierdienststand. Der erste neue Lauf übernimmt ihn ohne ViMP-Body und reiht ein; der Dienst kodiert.
"""

import json
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from hilfen.kodierdienst import kodiere_auftraege
from hilfen.medien_routen import range_route
from hilfen.policy_faelle import V, V1_URL
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import lade
from panda_sync.medien import Art, MedienLink, verarbeite
from panda_sync.medien.download import Lader
from panda_sync.netz.antwort import Antwort
from panda_sync.netz.kontext import Herkunft
from panda_sync.quellen.basis import Umgebung


def test_cache_nach_encoderfehler_im_alten_format_wird_eingereiht(netz, tmp_path, clips, monkeypatch):
    a = Ablage(tmp_path, netz.register, netz.log)
    vorlage = (Path(__file__).parents[1] / "fixtures/vimp/embed.html").read_text()
    key = secrets.token_hex(16)
    netz.register.merke(key)
    body = clips["aac"].read_bytes()

    def seite():
        token = secrets.token_hex(16)
        netz.register.merke(token)
        url = f"{V}/getMedium/{key}.mp4?format=mp4&token={token}"
        text = vorlage.replace("__SOURCES__", json.dumps([{"src": url, "label": "720p"}]))
        text = text.replace("__PLAYERCOMM__", "/media/playercomm?action=mediaview&context=embeded&id=4711&token=" + token)
        netz.server.route("GET", "videos.uni-paderborn.de", "/media/embed", body=text.encode())
        netz.kontext.merke_link(url, Herkunft("V1", 1))
        u = urlsplit(url)
        netz.server.routen[("GET", u.hostname, u.path)] = range_route(body, etag=None, **{"Content-Type": "video/mp4"})
        return url

    ziel = tmp_path / "data/kurs/video.mp4"
    # Alter Lauf: Quelle vollständig geladen, Kodierung gescheitert, Cache bleibt.
    Lader(netz.client, a, lade(a)).lade(seite(), 1, ziel, quellpfad="vimp/m106", wiederaufnahme=False)
    roh = json.loads((tmp_path / "state/state.json").read_text())
    assert "kodierung" not in roh and len(roh["teile"]) == 1 and next(iter(roh["teile"].values()))["vollstaendig"]
    assert not (tmp_path / "state/kodierdienst.json").exists()

    gelesen = []
    strom = Antwort.strom

    def zaehle(self, *args, **kwargs):
        for chunk in strom(self, *args, **kwargs):
            if self.regel == "V3":
                gelesen.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Antwort, "strom", zaehle)
    seite()
    u = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    r = verarbeite([MedienLink(Art.VIMP, V1_URL, 1, ziel.parent, 106)], u)
    assert r.vollstaendig and r.ausstehend == {ziel}
    assert gelesen == []  # kein ViMP-Body
    s = lade(a)
    (k,) = s.kodierung
    assert s.kodierung[k]["eingaben"] == list(roh["teile"])
    assert kodiere_auftraege(a).dateien == {ziel}
    (e,) = lade(a).dateien
    assert e.kodiert and e.quellinhalt_sha256 == roh["teile"][k]["sha256"]
