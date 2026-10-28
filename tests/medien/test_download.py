import pytest
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import State
from panda_sync.medien.download import Lader, MedienFehler
from panda_sync.netz.kontext import Herkunft
from hilfen.policy_faelle import P7_URL


@pytest.fixture
def lader(netz, tmp_path):
    a = Ablage(tmp_path, netz.register, netz.log)
    return Lader(netz.client, a, State()), a


def route(netz, **kw):
    from urllib.parse import urlsplit

    u = urlsplit(P7_URL)
    netz.server.route("GET", u.hostname, u.path, **kw)


def test_kopf_unveraendert_und_integritaet(netz, lader):
    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    route(netz, header={"ETag": '"v1"'}, body=b"datei")
    r = l.lade(P7_URL, 1, ziel)
    l.bestaetige(r, ziel)
    assert ziel.read_bytes() == b"datei"
    r = l.lade(P7_URL, 1, ziel)
    assert r.unveraendert
    ziel.write_bytes(b"kaputt")
    r = l.lade(P7_URL, 1, ziel)
    assert not r.unveraendert
    l.bestaetige(r, ziel)
    assert ziel.read_bytes() == b"datei"


@pytest.mark.parametrize(
    "status,header",
    [
        (500, {}),
        (303, {"Location": "/login/index.php"}),
        (200, {"Content-Type": "text/html"}),
        (200, {"Content-Encoding": "gzip"}),
    ],
)
def test_erhalt(netz, lader, status, header):
    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    a.schreibe(ziel, b"alt")
    route(netz, status=status, header=header)
    with pytest.raises(MedienFehler):
        l.lade(P7_URL, 1, ziel)
    assert ziel.read_bytes() == b"alt"


def test_ohne_herkunft_delta0(netz, lader):
    l, a = lader
    stand = netz.stand()
    with pytest.raises(Exception):
        l.lade(P7_URL.replace("Blatt%201", "nicht_gemerkt"), 1, a.wurzel / "data/x")
    assert stand == netz.stand()


@pytest.mark.parametrize("etag", ['"v1"', None, 'W/"v1"'])
def test_abbruch_und_wiederaufnahme(netz, lader, etag):
    from hilfen.medien_routen import range_route
    from panda_sync.netz.antwort import NetzFehler
    from urllib.parse import urlsplit

    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    daten = b"a" * 200000
    u = urlsplit(P7_URL)
    key = ("GET", u.hostname, u.path)
    netz.server.routen[key] = range_route(daten, etag=etag, abbruch_nach=100000)
    with pytest.raises(NetzFehler):
        l.lade(P7_URL, 1, ziel)
    teile = list((a.wurzel / "state/teile").glob("*.teil"))
    assert bool(teile) == (etag == '"v1"')
    if teile:
        assert teile[0].stat().st_size == 65536
    netz.server.routen[key] = range_route(daten, etag=etag)
    r = l.lade(P7_URL, 1, ziel)
    l.bestaetige(r, ziel)
    assert ziel.read_bytes() == daten
    assert netz.server.anfragen[-1].header["Range"] == ("bytes=65536-" if etag == '"v1"' else "bytes=0-")


@pytest.mark.parametrize("variante", ["etag", "start", "gesamt", "416", "200", "weak", "kaputt"])
def test_resume_abweichung_neustart_ohne_mischen(netz, lader, variante):
    from hilfen.medien_routen import range_route
    from hilfen.testserver import Route
    from panda_sync.netz.antwort import NetzFehler
    from urllib.parse import urlsplit

    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    daten = b"a" * 200000
    u = urlsplit(P7_URL)
    key = ("GET", u.hostname, u.path)
    netz.server.routen[key] = range_route(daten, abbruch_nach=100000)
    with pytest.raises(NetzFehler):
        l.lade(P7_URL, 1, ziel)
    neu = b"b" * 200000
    normal = range_route(neu)
    anzahl = 0

    def falsch(req):
        nonlocal anzahl
        anzahl += 1
        if anzahl > 1:
            return normal(req)
        r = normal(req)
        if variante == "etag":
            r.header["ETag"] = '"v2"'
        if variante == "weak":
            r.header["ETag"] = 'W/"v1"'
        if variante == "start":
            r.header["Content-Range"] = "bytes 65535-199998/200000"
        if variante == "gesamt":
            r.header["Content-Range"] = "bytes 65536-199999/200001"
        if variante == "kaputt":
            r.header["Content-Range"] = "nonsense"
        if variante == "416":
            return Route(416, {}, b"")
        if variante == "200":
            return Route(200, {"ETag": '"v2"'}, neu)
        return r

    netz.server.routen[key] = falsch
    r = l.lade(P7_URL, 1, ziel)
    l.bestaetige(r, ziel)
    assert ziel.read_bytes() == neu
    assert anzahl == (1 if variante == "200" else 2)


@pytest.mark.parametrize(
    "kopf_a,kopf_b,unveraendert",
    [
        ({"ETag": '"a"'}, {"ETag": '"a"'}, True),
        ({"ETag": '"a"'}, {"ETag": '"b"'}, False),
        ({"Last-Modified": "Mon, 26 Oct 2026 12:00:00 GMT"}, {"Last-Modified": "Mon, 26 Oct 2026 12:00:00 GMT"}, True),
        ({}, {}, False),
        ({"ETag": 'W/"a"'}, {"ETag": 'W/"a"'}, False),
    ],
)
def test_version_validatoren(netz, lader, kopf_a, kopf_b, unveraendert):
    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    route(netz, header=kopf_a, body=b"abc")
    r = l.lade(P7_URL, 1, ziel)
    l.bestaetige(r, ziel)
    route(netz, header=kopf_b, body=b"abc")
    r = l.lade(P7_URL, 1, ziel)
    assert r.unveraendert == unveraendert


@pytest.mark.parametrize("art", ["herkunft", "lehrend", "feedback"])
def test_policy_verbote_im_lader_delta0(netz, lader, art):
    from hilfen.policy_faelle import P7_URL_FEEDBACK, P7_URL_KURS2

    l, a = lader
    url = {"herkunft": P7_URL.replace("Blatt%201", "unbekannt"), "lehrend": P7_URL_KURS2, "feedback": P7_URL_FEEDBACK}[
        art
    ]
    kurs = 2 if art == "lehrend" else 1
    if art == "feedback":
        netz.kontext.merke_link(url, Herkunft("P5", 1))
    stand = netz.stand()
    with pytest.raises(Exception):
        l.lade(url, kurs, a.wurzel / "data/x.pdf")
    assert netz.stand() == stand


def test_secret_in_metadaten_vor_ersetzen_geprueft(netz, lader):
    from panda_sync.ablage.ablage import SecretInAusgabe

    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    a.schreibe(ziel, b"alt")
    secret = "syntheticmetadatasecret"
    netz.register.merke(secret)
    route(netz, header={"ETag": '"' + secret + '"'}, body=b"neu")
    with pytest.raises(SecretInAusgabe):
        r = l.lade(P7_URL, 1, ziel)
        l.bestaetige(r, ziel)
    assert ziel.read_bytes() == b"alt"


def test_content_disposition_ist_kein_namenskanal(netz, lader):
    l, a = lader
    secret = "syntheticfilename-secret"
    netz.register.merke(secret)
    route(netz, header={"Content-Disposition": f'attachment; filename="{secret}.pdf"'}, body=b"datei")
    ziel = a.wurzel / "data/x.pdf"
    r = l.lade(P7_URL, 1, ziel)
    l.bestaetige(r, ziel)
    assert ziel.read_bytes() == b"datei"
    assert not any(secret in str(p) for p in a.wurzel.rglob("*"))


def test_chunked_ohne_laenge_und_ohne_validator(netz, lader, monkeypatch):
    import os

    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    daten = b"a" * 131073
    route(netz, body=daten, chunked=True)
    r = l.lade(P7_URL, 1, ziel)
    assert r.version["groesse"] is None
    l.bestaetige(r, ziel)
    assert ziel.read_bytes() == daten
    ersetzt = []
    original = os.replace

    def merke(quelle, ziel_):
        if ziel_ == ziel:
            ersetzt.append(ziel_)
        return original(quelle, ziel_)

    monkeypatch.setattr(os, "replace", merke)
    r = l.lade(P7_URL, 1, ziel)
    assert not r.unveraendert
    l.bestaetige(r, ziel)
    assert ersetzt == []


def test_validator_gilt_nur_fuer_denselben_quellpfad(netz, lader):
    from panda_sync.netz.kontext import Herkunft
    from urllib.parse import urlsplit

    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    route(netz, header={"ETag": '"v1"'}, body=b"alt")
    r = l.lade(P7_URL, 1, ziel)
    l.bestaetige(r, ziel)
    andere = P7_URL.replace("Blatt%201", "andere")
    netz.kontext.merke_link(andere, Herkunft("P5", 1))
    from hilfen.medien_routen import range_route

    u = urlsplit(andere)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(b"neu")
    r = l.lade(andere, 1, ziel)
    assert not r.unveraendert
    l.bestaetige(r, ziel)
    assert ziel.read_bytes() == b"neu"


def test_timeout_und_zu_kurze_range_erhalten_alte_datei(netz, lader, monkeypatch):
    from panda_sync.netz.antwort import NetzFehler

    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    a.schreibe(ziel, b"alt")
    route(netz, verzoegerung=0.1, body=b"neu")
    original = netz.client.senden

    def kurz(*args, **kw):
        return original(*args, **kw, timeout=0.01)

    monkeypatch.setattr(netz.client, "senden", kurz)
    with pytest.raises(NetzFehler):
        l.lade(P7_URL, 1, ziel)
    assert ziel.read_bytes() == b"alt"
    monkeypatch.setattr(netz.client, "senden", original)
    route(netz, status=206, header={"ETag": '"v1"', "Content-Range": "bytes 0-99/200"}, body=b"a" * 100)
    with pytest.raises(MedienFehler) as e:
        l.lade(P7_URL, 1, ziel)
    assert e.value.fehler.value == "download_unvollstaendig" and ziel.read_bytes() == b"alt"


def test_secret_im_state_quellpfad_wird_vor_os_replace_abgelehnt(netz, lader):
    from panda_sync.ablage.ablage import SecretInAusgabe

    l, a = lader
    ziel = a.wurzel / "data/x.pdf"
    a.schreibe(ziel, b"alt")
    secret = "synthetic-source-secret"
    netz.register.merke(secret)
    route(netz, body=b"neu")
    from panda_sync.ablage.state import State, speichere

    speichere(a, State(kurse={"1": {"semester": "WS2026-27"}}))
    statepfad = a.wurzel / "state/state.json"
    state_vorher = statepfad.read_bytes()
    with pytest.raises(SecretInAusgabe):
        r = l.lade(P7_URL, 1, ziel, quellpfad="vimp/" + secret)
        l.bestaetige(r, ziel)
    assert ziel.read_bytes() == b"alt"
    assert statepfad.read_bytes() == state_vorher
    assert not list(a.wurzel.rglob(".tmp-*"))
