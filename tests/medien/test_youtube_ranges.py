import pytest
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import State, DateiEintrag
from panda_sync.medien.download import Lader, MedienFehler
from panda_sync.netz.kontext import Herkunft
from hilfen.policy_faelle import YT_LINK, VIDEO_A
from hilfen.medien_routen import range_route
from hilfen.testserver import Route

URL = "https://rr1---sn-test.googlevideo.com/videoplayback?itag=137"
STUECK = 10 * 1024 * 1024


@pytest.fixture
def fall(netz, tmp_path):
    aufruf = netz.kontext.starte_ytdlp(YT_LINK, 1)
    netz.kontext.merke_link(URL, Herkunft("Y2", aufruf=aufruf.id, video=VIDEO_A))
    a = Ablage(tmp_path, netz.register, netz.log)
    yield Lader(netz.client, a, State()), a, netz
    netz.kontext.beende_ytdlp(aufruf)


def setze(netz, route):
    netz.server.routen[("GET", "rr1---sn-test.googlevideo.com", "/videoplayback")] = route


def spur(daten):
    return {"url": URL, "filesize": len(daten), "format_id": "137"}


def test_starke_ranges_vollstaendig(fall):
    l, a, n = fall
    daten = b"a" * (10 * 1024 * 1024) + b"b" * 100
    setze(n, range_route(daten))
    ds, vs, gleich = l.lade_youtube([spur(daten)], 1, a.wurzel / "data/x.mp4", "youtube/" + VIDEO_A)
    assert not gleich and ds[0].teil.read_bytes() == daten
    assert [r.header["Range"] for r in n.server.anfragen] == ["bytes=0-0", "bytes=0-10485759", "bytes=10485760-10485859"]


def test_folgekopf_behaelt_identity_grossschreibung_bei(fall):
    l, a, n = fall
    daten = b'x' * (10 * 1024 * 1024 + 1)
    normal = range_route(daten)

    def antwort(req):
        r = normal(req)
        if req.header['Range'] != 'bytes=0-10485759':
            r.header['Content-Encoding'] = 'IDENTITY'
        return r

    setze(n, antwort)
    ds, _, _ = l.lade_youtube([spur(daten)], 1, a.wurzel/'data/x.mp4', 'youtube/'+VIDEO_A)
    assert ds[0].teil.read_bytes() == daten


@pytest.mark.parametrize("modus", ["etag", "start", "gesamt", "200", "encoding"])
def test_folgestueck_muss_version_und_genauen_bereich_binden(fall, modus):
    l, a, n = fall
    daten = b"a" * (10 * 1024 * 1024) + b"b" * 100
    normal = range_route(daten)
    nr = 0

    def route(req):
        nonlocal nr
        nr += 1
        r = normal(req)
        if nr == 3:
            if modus == "etag":
                r.header["ETag"] = '"neu"'
            if modus == "start":
                r.header["Content-Range"] = "bytes 10485759-10485858/10485860"
            if modus == "gesamt":
                r.header["Content-Range"] = "bytes 10485760-10485859/10485861"
            if modus == "200":
                return Route(200, r.header, r.body)
            if modus == "encoding":
                r.header["Content-Encoding"] = "gzip"
        return r

    setze(n, route)
    with pytest.raises(MedienFehler) as e:
        l.lade_youtube([spur(daten)], 1, a.wurzel / "data/x.mp4", "youtube/" + VIDEO_A)
    assert e.value.fehler.value == "youtube_version"
    assert e.value.schritt == {
        "etag": "youtube_validator", "start": "youtube_range", "gesamt": "youtube_gesamtgroesse",
        "200": "youtube_rangestatus", "encoding": "youtube_encoding",
    }[modus]
    assert e.value.__cause__ is None and e.value.__context__ is None
    assert not list((a.wurzel / "state/teile").glob("*.teil"))
    assert not (a.wurzel / "data/x.mp4").exists()


# Plan Medien-zweistufig §10 (M20, M21): ersetzt den Einantwort-Fallback ohne starken ETag.

def _offen_zaehler(n, monkeypatch):
    """Zählt, wie viele Y3-Antworten beim Senden einer neuen noch offen sind."""
    antworten, gleichzeitig = [], []
    original = n.client.senden

    def senden(*args, **kw):
        gleichzeitig.append(sum(not r.geschlossen for r in antworten))
        r = original(*args, **kw)
        antworten.append(r)
        return r

    monkeypatch.setattr(n.client, "senden", senden)
    return gleichzeitig


def test_kopfrunde_je_spur_ein_byte_nie_zwei_offene_unveraendert_ohne_body(fall, monkeypatch):
    from panda_sync.medien.download import sha256

    l, a, n = fall
    url2 = URL.replace("137", "140")
    n.kontext.merke_link(url2, Herkunft("Y2", aufruf=n.kontext.aktueller_aufruf.id, video=VIDEO_A))
    video, ton = b"v" * 300, b"t" * 200
    setze(n, lambda req: range_route(video if "itag=137" in req.pfad else ton, etag=None)(req))
    gleichzeitig = _offen_zaehler(n, monkeypatch)
    spuren = [spur(video), {"url": url2, "filesize": len(ton), "format_id": "140"}]
    ziel = a.wurzel / "data/x.mp4"
    ds, vs, gleich = l.lade_youtube(spuren, 1, ziel, "youtube/" + VIDEO_A)
    assert not gleich and [d.teil.read_bytes() for d in ds] == [video, ton]
    assert [(r.pfad.split("itag=")[1], r.header["Range"]) for r in n.server.anfragen] == [
        ("137", "bytes=0-0"), ("140", "bytes=0-0"), ("137", "bytes=0-299"), ("140", "bytes=0-199")]
    assert all(r.header["Accept-Encoding"] == "identity" for r in n.server.anfragen)
    assert max(gleichzeitig) == 0
    # Unverändert und Ziel intakt: nur die Kopfrunde, kein Medienbody.
    a.schreibe(ziel, b"kodiert")
    l.state.dateien = [DateiEintrag("youtube/" + VIDEO_A, None, 300, None, sha256(ziel), "data/x.mp4", True, vs)]
    vorher = len(n.server.anfragen)
    assert l.lade_youtube(spuren, 1, ziel, "youtube/" + VIDEO_A) == ([], vs, True)
    assert [r.header["Range"] for r in n.server.anfragen[vorher:]] == ["bytes=0-0", "bytes=0-0"]


def test_ohne_etag_vollstaendig_in_eins_plus_stueckzahl_requests(fall):
    l, a, n = fall
    daten = b"a" * STUECK + b"b" * STUECK + b"c" * 5
    setze(n, range_route(daten, etag=None))
    ds, vs, _ = l.lade_youtube([spur(daten)], 1, a.wurzel / "data/x.mp4", "youtube/" + VIDEO_A)
    assert ds[0].teil.read_bytes() == daten and vs[0]["etag"] is None
    assert [r.header["Range"] for r in n.server.anfragen] == [
        "bytes=0-0", "bytes=0-10485759", "bytes=10485760-20971519", "bytes=20971520-20971524"]


def test_server_kappt_antworten_ueber_10_mib_trotzdem_vollstaendig(fall):
    import re

    l, a, n = fall
    daten = bytes(range(256)) * (STUECK // 256) + b"rest" * 1000
    normal = range_route(daten, etag=None)

    def kappt(req):
        r = normal(req)
        m = re.fullmatch(r"bytes=([0-9]+)-([0-9]*)", req.header.get("Range", ""))
        if m is None or not m[2] or int(m[2]) - int(m[1]) + 1 > STUECK:
            r.abbruch_nach = STUECK // 2  # beobachtete Kappung langer Einzelantworten
        return r

    setze(n, kappt)
    ds, _, _ = l.lade_youtube([spur(daten)], 1, a.wurzel / "data/x.mp4", "youtube/" + VIDEO_A)
    assert ds[0].teil.read_bytes() == daten


@pytest.mark.parametrize("bruch,schritt", [
    ("gesamt", "youtube_gesamtgroesse"), ("bereich", "youtube_range"), ("etag", "youtube_validator"),
    ("last_modified", "youtube_validator"), ("encoding", "youtube_encoding"), ("200", "youtube_rangestatus"),
    ("416", "youtube_folgestatus"), ("ohne_content_range", "youtube_range"),
])
def test_abweichendes_stueck_verwirft_spur_ohne_mischung(fall, bruch, schritt):
    l, a, n = fall
    alt, neu = b"a" * (STUECK + 100), b"b" * (STUECK + 100)
    erste, zweite = range_route(alt, etag=None), range_route(neu, etag=None)
    nr = 0

    def route(req):
        nonlocal nr
        nr += 1
        r = (erste if nr < 3 else zweite)(req)
        if nr == 3:
            if bruch == "gesamt":
                r.header["Content-Range"] = f"bytes {STUECK}-{STUECK + 99}/{STUECK + 101}"
            if bruch == "bereich":
                r.header["Content-Range"] = f"bytes {STUECK - 1}-{STUECK + 98}/{STUECK + 100}"
            if bruch == "etag":
                r.header["ETag"] = '"neu"'
            if bruch == "last_modified":
                r.header["Last-Modified"] = "Tue, 27 Oct 2026 12:00:00 GMT"
            if bruch == "encoding":
                r.header["Content-Encoding"] = "gzip"
            if bruch == "200":
                return Route(200, {k: v for k, v in r.header.items() if k != "Content-Range"}, neu)
            if bruch == "416":
                return Route(416, {"Content-Range": f"bytes */{STUECK + 100}"}, b"")
            if bruch == "ohne_content_range":
                del r.header["Content-Range"]
        return r

    setze(n, route)
    ziel = a.wurzel / "data/x.mp4"
    a.schreibe(ziel, b"alter bestand")
    with pytest.raises(MedienFehler) as e:
        l.lade_youtube([spur(alt)], 1, ziel, "youtube/" + VIDEO_A)
    assert e.value.fehler.value == "youtube_version" and e.value.schritt == schritt
    assert e.value.__cause__ is None and e.value.__context__ is None
    assert not list((a.wurzel / "state").rglob("*.teil")) and not l.state.teile
    assert ziel.read_bytes() == b"alter bestand" and nr == 3


@pytest.mark.parametrize("bruch", ["200", "ohne_content_range"])
def test_kopf_ohne_range_ist_kein_fallback(fall, bruch):
    l, a, n = fall
    daten = b"x" * 1000
    normal = range_route(daten, etag=None)

    def route(req):
        r = normal(req)
        if bruch == "200":
            return Route(200, {k: v for k, v in r.header.items() if k != "Content-Range"}, daten)
        del r.header["Content-Range"]
        return r

    setze(n, route)
    with pytest.raises(MedienFehler) as e:
        l.lade_youtube([spur(daten)], 1, a.wurzel / "data/x.mp4", "youtube/" + VIDEO_A)
    assert e.value.schritt == {"200": "youtube_rangestatus", "ohne_content_range": "youtube_range"}[bruch]
    assert len(n.server.anfragen) == 1 and not list((a.wurzel / "state").rglob("*.teil"))


def test_gegenlaeufige_spurgroessen_und_etagwechsel_erkannt(fall):
    from panda_sync.medien.download import sha256

    l, a, n = fall
    ziel = a.wurzel / "data/x.mp4"
    a.schreibe(ziel, b"kodiert")
    l.state.dateien = [
        DateiEintrag(
            "youtube/" + VIDEO_A,
            '"alt"',
            100000,
            "Mon, 26 Oct 2026 12:00:00 GMT",
            sha256(ziel),
            "data/x.mp4",
            True,
            [
                {
                    "format_id": "137",
                    "groesse": 100000,
                    "etag": '"alt"',
                    "last_modified": "Mon, 26 Oct 2026 12:00:00 GMT",
                }
            ],
        )
    ]
    daten = b"a" * 100000
    setze(n, range_route(daten, etag='"neu"'))
    ds, _, gleich = l.lade_youtube([spur(daten)], 1, ziel, "youtube/" + VIDEO_A)
    assert not gleich and ds


@pytest.mark.parametrize("modus", ["kopf", "stueck"])
def test_erste_spur_muss_zu_filesize_passen(fall, modus):
    l, a, n = fall
    daten = b"a" * 10000
    normal = range_route(daten, etag=None)

    def falsch(req):
        r = normal(req)
        if modus == "kopf" and req.header["Range"] == "bytes=0-0":
            r.header["Content-Range"] = "bytes 0-0/10001"
        if modus == "stueck" and req.header["Range"] != "bytes=0-0":
            r.header["Content-Range"] = "bytes 0-9999/10001"
        return r

    setze(n, falsch)
    with pytest.raises(MedienFehler) as e:
        l.lade_youtube([spur(daten)], 1, a.wurzel / "data/x.mp4", "youtube/" + VIDEO_A)
    assert e.value.fehler.value == "youtube_version"
    assert e.value.schritt == "youtube_gesamtgroesse"
    assert not (a.wurzel / "data/x.mp4").exists()


@pytest.mark.parametrize(('modus', 'schritt'), [
    ('status', 'youtube_erststatus'), ('encoding', 'youtube_encoding'),
    ('range_status', 'youtube_rangestatus'), ('range', 'youtube_range'),
    ('range_kopf', 'youtube_erstkopf'), ('folge_status', 'youtube_folgestatus'),
])
def test_versionsdiagnose_zeigt_erste_pruefgrenze(fall, modus, schritt):
    l, a, n = fall
    daten = b'safe bytes'
    normal = range_route(daten, etag=None if modus == 'folge_status' else '"v1"')

    def falsch(req):
        r = normal(req)
        if modus == 'status' or (modus == 'folge_status' and req.header['Range'] != 'bytes=0-0'):
            r.status = 503
        if modus == 'range_status':
            r.status = 200
        if modus == 'encoding':
            r.header['Content-Encoding'] = 'synthetic-private-encoding'
        if modus == 'range':
            r.header['Content-Range'] = 'bytes 1-1/10'
            r.body = daten[1:2]
        if modus == 'range_kopf':
            r.header['Content-Range'] = 'synthetic-private-header-text'
        return r

    setze(n, falsch)
    with pytest.raises(MedienFehler) as info:
        l.lade_youtube([spur(daten)], 1, a.wurzel/'data/x.mp4', 'youtube/'+VIDEO_A)
    assert info.value.fehler.value == 'youtube_version'
    assert info.value.schritt == schritt
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert 'synthetic-private' not in str(n.logzeilen()) + n.log._stderr.getvalue() + repr(info.value.args)
    assert len(n.server.anfragen) == (2 if modus == 'folge_status' else 1)


@pytest.mark.parametrize(('laenge', 'schritt'), [(9, 'youtube_body_zu_kurz'), (11, 'youtube_body_zu_lang')])
def test_versionsdiagnose_unterscheidet_uebertragene_bytemenge(fall, monkeypatch, laenge, schritt):
    import httpx

    l, a, n = fall
    nr = 0

    def antwort(_):
        nonlocal nr
        nr += 1
        if nr == 1:  # Kopfrunde korrekt
            return httpx.Response(206, headers={'ETag':'"v1"', 'Content-Range':'bytes 0-0/10'},
                                  stream=httpx.ByteStream(b'x'))
        # Starker Validator und vollständiges Stück; Bodymenge absichtlich falsch.
        return httpx.Response(206, headers={'ETag':'"v1"', 'Content-Range':'bytes 0-9/10'},
                              stream=httpx.ByteStream(b'x'*laenge))

    monkeypatch.setattr(n.client._transport, 'sende', antwort)
    with pytest.raises(MedienFehler) as info:
        l.lade_youtube([spur(b'x'*10)], 1, a.wurzel/'data/x.mp4', 'youtube/'+VIDEO_A)
    assert info.value.fehler.value == 'youtube_version'
    assert info.value.schritt == schritt
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert nr == 2 and not list((a.wurzel/'state/teile').glob('*.teil'))


def test_gegenlaeufige_groessen_je_spur_statt_summe(fall):
    from panda_sync.medien.download import sha256

    l, a, n = fall
    ziel = a.wurzel / "data/x.mp4"
    a.schreibe(ziel, b"kodiert")
    lm = "Mon, 26 Oct 2026 12:00:00 GMT"
    alt = [
        {"format_id": "137", "groesse": 10000, "etag": '"v1"', "last_modified": lm},
        {"format_id": "140", "groesse": 10000, "etag": '"v1"', "last_modified": lm},
    ]
    l.state.dateien = [DateiEintrag("youtube/" + VIDEO_A, '"v1"', 10000, lm, sha256(ziel), "data/x.mp4", True, alt)]
    spuren = [
        {"url": URL, "filesize": 11024, "format_id": "137"},
        {"url": URL.replace("137", "140"), "filesize": 8976, "format_id": "140"},
    ]
    aufruf = n.kontext.aktueller_aufruf
    n.kontext.merke_link(spuren[1]["url"], Herkunft("Y2", aufruf=aufruf.id, video=VIDEO_A))

    def antwort(req):
        return range_route(b"a" * (11024 if "itag=137" in req.pfad else 8976))(req)

    setze(n, antwort)
    ds, vs, gleich = l.lade_youtube(spuren, 1, ziel, "youtube/" + VIDEO_A)
    assert not gleich and len(ds) == 2
    assert sum(s["groesse"] for s in vs) == sum(s["groesse"] for s in alt)
    assert [s["groesse"] for s in vs] != [s["groesse"] for s in alt]


def test_y3_nach_beendetem_aufruf_lader_delta0(fall):
    l, a, n = fall
    daten = b"a" * 100
    n.kontext.beende_ytdlp(n.kontext.aktueller_aufruf)
    stand = n.stand()
    with pytest.raises(Exception):
        l.lade_youtube([spur(daten)], 1, a.wurzel / "data/x.mp4", "youtube/" + VIDEO_A)
    assert n.stand() == stand


@pytest.mark.parametrize(
    "etag,erwartet",
    [
        ('"abc"', True),
        ('""', True),
        ('W/"abc"', False),
        ('"a", "b"', False),
        ('"mit leerzeichen"', False),
        ("unquoted", False),
    ],
)
def test_starker_etag_braucht_gueltige_opaque_tag_syntax(etag, erwartet):
    from panda_sync.medien.download import stark

    assert stark(etag) == erwartet
