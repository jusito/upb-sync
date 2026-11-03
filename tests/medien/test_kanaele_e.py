"""Synthetische Secrets werden vor jedem Dateischreiben abgefangen, auch im memfd-Ergebnis."""

import base64
import json
import secrets
from pathlib import Path
from urllib.parse import quote
import pytest
from tests.geheim.test_kanaele import Scanner, _varianten, _getroffen
from panda_sync.ablage.ablage import Ablage, SecretInAusgabe
from panda_sync.ablage.state import State
from panda_sync.medien.download import Lader
from hilfen.medien_routen import range_route
from hilfen.policy_faelle import P7_URL
from urllib.parse import urlsplit

_ENCODER = [
    lambda s: s.encode(),
    lambda s: s.encode().hex().encode(),
    lambda s: base64.b64encode(s.encode()),
    lambda s: quote(s, safe="").encode(),
    lambda s: b"".join(b"&#%d;" % x for x in s.encode()),
    lambda s: json.dumps(s)[1:-1].encode(),
]


@pytest.mark.parametrize("kodierung", _ENCODER)
def test_secret_download_nie_auf_platte(netz, tmp_path, kodierung):
    secret = "Synthetic" + secrets.token_hex(8) + '/<&>"'
    netz.register.merke(secret)
    a = Ablage(tmp_path, netz.register, netz.log)
    ziel = tmp_path / "data/alt.pdf"
    a.schreibe(ziel, b"alt")
    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(b"a" * 65530 + kodierung(secret) + b"z" * 65536)
    with Scanner(tmp_path, _varianten(secret)) as scanner:
        with pytest.raises(SecretInAusgabe):
            Lader(netz.client, a, State()).lade(P7_URL, 1, ziel)
    assert scanner.treffer == []
    assert ziel.read_bytes() == b"alt"
    assert not list(tmp_path.rglob("*.teil")) and not list(tmp_path.rglob(".tmp-*"))


def test_sync_dann_kodierdienst_ohne_secret_in_logs_state_data_und_stderr(netz, tmp_path, clips):
    """M15 (Plan Medien-zweistufig §8): synthetische Secrets in URLs, Headern und Fehlern des Syncs."""
    import io
    from hilfen.policy_faelle import P, V, V1_URL
    from panda_sync.ausgabe.log import Log
    from panda_sync.geheim.register import SecretRegister
    from panda_sync.medien import Art, MedienLink, verarbeite
    from panda_sync.medien.kodierdienst import Dienst
    from panda_sync.netz.kontext import Herkunft
    from panda_sync.quellen.basis import Umgebung

    key, token, kopf, fehler = ("Synthetic" + secrets.token_hex(8) for _ in range(4))
    for s in (key, token, kopf, fehler):
        netz.register.merke(s)
    a = Ablage(tmp_path, netz.register, netz.log)
    vorlage = (Path(__file__).parents[1] / "fixtures/vimp/embed.html").read_text()
    url = f"{V}/getMedium/{key}.mp4?format=mp4&token={token}"
    text = vorlage.replace("__SOURCES__", json.dumps([{"src": url, "label": "720p"}]))
    text = text.replace("__PLAYERCOMM__", "/media/playercomm?action=mediaview&context=embeded&id=4711&token=" + token)
    netz.server.route("GET", "videos.uni-paderborn.de", "/media/embed", body=text.encode())
    netz.kontext.merke_link(url, Herkunft("V1", 1))
    netz.server.routen[("GET", urlsplit(url).hostname, urlsplit(url).path)] = range_route(
        clips["aac"].read_bytes(), etag=None, **{"Content-Type": "video/mp4"})
    mit_kopf = P + "/pluginfile.php/55/mod_resource/content/0/kopf.mp4"
    netz.kontext.merke_link(mit_kopf, Herkunft("P5", 1))
    netz.server.routen[("GET", urlsplit(mit_kopf).hostname, urlsplit(mit_kopf).path)] = range_route(
        clips["aac"].read_bytes(), etag=f'"{kopf}"')
    mit_fehler = P + f"/pluginfile.php/55/mod_resource/content/0/{fehler}.mp4"
    netz.kontext.merke_link(mit_fehler, Herkunft("P5", 1))
    netz.server.route("GET", urlsplit(mit_fehler).hostname, urlsplit(mit_fehler).path, status=500)
    varianten = set().union(*(_varianten(s) for s in (key, token, kopf, fehler)))
    stderr = io.StringIO()
    with Scanner(tmp_path, varianten) as scanner:
        u = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
        r = verarbeite([MedienLink(Art.VIMP, V1_URL, 1, tmp_path / "data/kurs", 106),
                        MedienLink(Art.VIDEO, mit_kopf, 1, tmp_path / "data/kurs"),
                        MedienLink(Art.VIDEO, mit_fehler, 1, tmp_path / "data/kurs")], u)
        assert len(r.ausstehend) == 1 and len(r.fehler) == 2
        log = Log.oeffne(tmp_path / "logs", SecretRegister(), streng=False, stderr=stderr, praefix="kodierung-")
        dienst = Dienst(tmp_path, log)
        dienst.starte(herzschlag=False)
        try:
            while dienst.takt() == 0:
                pass
        finally:
            dienst.beende()
            log.schliessen()
        scanner.scanne()
    assert scanner.treffer == []
    assert not _getroffen(stderr.getvalue().encode(), varianten)
    assert (tmp_path / "data/kurs/video.mp4").is_file()
    assert any(p.name.startswith("kodierung-") for p in (tmp_path / "logs").iterdir())


def test_ytdlp_warnungen_und_ausnahmen_verwerfen_urls(netz, capsys):
    from panda_sync.netz.ytdlp import PandaYoutubeDL

    secret = secrets.token_hex(16)
    netz.register.merke(secret)
    with PandaYoutubeDL(netz.client, netz.log) as y:
        y.report_warning("https://rr1.googlevideo.com/videoplayback?token=" + secret)
        with pytest.raises(Exception):
            y.report_error("https://www.youtube.com/watch?v=" + secret, tb=False)
    for f in netz.logverzeichnis.iterdir():
        assert not _getroffen(f.read_bytes(), _varianten(secret))
    c = capsys.readouterr()
    assert secret not in c.out + c.err
