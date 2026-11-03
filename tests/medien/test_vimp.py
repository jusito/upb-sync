import json
import secrets
from urllib.parse import urlsplit
import pytest
from panda_sync.medien.vimp import bereite_vor
from panda_sync.medien.auftrag import Art, MedienLink
from hilfen.policy_faelle import V1_URL, V


def test_vimp_reihenfolge_quellenwahl_und_secrets(netz, tmp_path):
    key = secrets.token_hex(16)
    token = secrets.token_hex(16)
    v3 = f"{V}/getMedium/{key}.mp4?format&token={token}"
    v2 = f"/media/playercomm?action=mediaview&context=embeded&id=4711&token={token}"
    sources = [
        {"src": v3, "label": "720p", "selected": False},
        {"src": v3.replace(key, secrets.token_hex(16)), "label": "FHD", "selected": True},
    ]
    from pathlib import Path

    html = (
        (Path(__file__).parents[1] / "fixtures/vimp/embed.html")
        .read_text()
        .replace("__SOURCES__", json.dumps(sources))
        .replace("__PLAYERCOMM__", v2)
    )
    u = urlsplit(V1_URL)
    netz.server.route("GET", u.hostname, u.path, body=html.encode())
    link = MedienLink(Art.VIMP, V1_URL, 1, tmp_path / "data", 106)
    url, dauer = bereite_vor(link, netz)
    assert url == v3 and dauer == 3
    assert netz.register.enthaelt(key) and netz.register.enthaelt(token)
    assert [urlsplit(a.pfad).path for a in netz.server.anfragen] == ["/media/embed", "/media/playercomm"]
    assert all("Cookie" not in a.header for a in netz.server.anfragen)


def test_vimp_fehlende_struktur(netz, tmp_path):
    from panda_sync.medien.download import MedienFehler

    with pytest.raises(MedienFehler):
        bereite_vor(MedienLink(Art.VIMP, V1_URL, 1, tmp_path / "data", 106), netz)


def test_vimp_end_to_end_cookiegrenzen_und_state_ohne_key(netz, tmp_path, clips):
    from panda_sync.medien import verarbeite
    from hilfen.kodierdienst import kodiere_auftraege
    from panda_sync.quellen.basis import Umgebung
    from panda_sync.ablage.ablage import Ablage
    from hilfen.medien_routen import range_route
    from hilfen.policy_faelle import P
    from tests.geheim.test_kanaele import Scanner, _varianten

    key = secrets.token_hex(16)
    token = secrets.token_hex(16)
    cookie = secrets.token_hex(16)
    panda_cookie = secrets.token_hex(16)
    v3 = f"{V}/getMedium/{key}.mp4?format&token={token}"
    sources = [{"src": v3, "label": "Default", "selected": True}]
    v2 = f"/media/playercomm?action=mediaview&context=embeded&id=4711&token={token}"
    from pathlib import Path

    html = (
        (Path(__file__).parents[1] / "fixtures/vimp/embed.html")
        .read_text()
        .replace("__SOURCES__", json.dumps(sources))
        .replace("__PLAYERCOMM__", v2)
    )
    netz.server.route(
        "GET", "panda.uni-paderborn.de", "/login/index.php", header={"Set-Cookie": f"Moodle={panda_cookie}; Path=/"}
    )
    with netz.client.senden("GET", P + "/login/index.php"):
        pass
    netz.server.route(
        "GET",
        "videos.uni-paderborn.de",
        "/media/embed",
        header={"Set-Cookie": f"ViMP={cookie}; Path=/"},
        body=html.encode(),
    )
    netz.server.routen[("GET", "videos.uni-paderborn.de", urlsplit(v3).path)] = range_route(
        clips["aac"].read_bytes(), etag=None
    )
    u = Umgebung(netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log), netz.log, netz.register, False)
    varianten = set().union(*(_varianten(s) for s in (key, token, cookie, panda_cookie)))
    with Scanner(tmp_path, varianten) as scanner:
        r = verarbeite([MedienLink(Art.VIMP, V1_URL, 1, tmp_path / "data/kurs", 106)], u)
        assert r.vollstaendig, r.fehler
        e = kodiere_auftraege(u.ablage)
        assert e.verworfen == [] and len(e.dateien) == 1
    assert scanner.treffer == []
    anfragen = [a for a in netz.server.anfragen if a.host == "videos.uni-paderborn.de"]
    assert [urlsplit(a.pfad).path for a in anfragen] == ["/media/embed", "/media/playercomm", urlsplit(v3).path]
    assert "Cookie" not in anfragen[0].header
    assert all(a.header["Cookie"] == f"ViMP={cookie}" for a in anfragen[1:])
    state = json.loads((tmp_path / "state/state.json").read_text())
    assert state["dateien"][0]["quellpfad"] == "vimp/m106"
    assert state["dateien"][0]["kodiert"] is True


def test_v3_ohne_v1_herkunft_delta0(netz, tmp_path):
    from panda_sync.medien.download import Lader
    from panda_sync.ablage.ablage import Ablage
    from panda_sync.ablage.state import State

    url = V + "/getMedium/" + secrets.token_hex(16) + ".mp4?format&token=" + secrets.token_hex(16)
    stand = netz.stand()
    with pytest.raises(Exception):
        Lader(netz.client, Ablage(tmp_path, netz.register, netz.log), State()).lade(url, 1, tmp_path / "data/video.mp4")
    assert netz.stand() == stand


def test_fremdhost_in_v1_src_wird_vom_produktiven_client_mit_delta0_abgelehnt(netz, tmp_path, monkeypatch):
    from panda_sync.medien import verarbeite
    from panda_sync.quellen.basis import Umgebung
    from panda_sync.ablage.ablage import Ablage
    from panda_sync.netz.client import PolicyAbgelehnt
    from pathlib import Path

    token = secrets.token_hex(16)
    url = "https://evil.example/getMedium/" + secrets.token_hex(16) + ".mp4?format&token=" + token
    sources = [{"src": url, "label": "720p", "selected": True}]
    v2 = f"/media/playercomm?action=mediaview&context=embeded&id=4711&token={token}"
    html = (
        (Path(__file__).parents[1] / "fixtures/vimp/embed.html")
        .read_text()
        .replace("__SOURCES__", json.dumps(sources))
        .replace("__PLAYERCOMM__", v2)
    )
    netz.server.route("GET", "videos.uni-paderborn.de", "/media/embed", body=html.encode())
    original = netz.client.senden
    deltas = []

    def beobachten(methode, ziel, **kw):
        if ziel == url:
            vorher = netz.stand()
            try:
                return original(methode, ziel, **kw)
            except PolicyAbgelehnt:
                deltas.append((vorher, netz.stand()))
                raise
        return original(methode, ziel, **kw)

    monkeypatch.setattr(netz.client, "senden", beobachten)
    u = Umgebung(netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log), netz.log, netz.register, False)
    r = verarbeite([MedienLink(Art.VIMP, V1_URL, 1, tmp_path / "data/kurs", 106)], u)
    assert not r.vollstaendig and len(deltas) == 1 and deltas[0][0] == deltas[0][1]
    assert not (tmp_path / "data").exists()
