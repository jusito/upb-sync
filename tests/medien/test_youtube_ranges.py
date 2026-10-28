import pytest
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import State, DateiEintrag
from panda_sync.medien.download import Lader, MedienFehler
from panda_sync.netz.kontext import Herkunft
from hilfen.policy_faelle import YT_LINK, VIDEO_A
from hilfen.medien_routen import range_route
from hilfen.testserver import Route

URL = "https://rr1---sn-test.googlevideo.com/videoplayback?itag=137"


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
    assert [r.header["Range"] for r in n.server.anfragen] == ["bytes=0-10485759", "bytes=10485760-10485859"]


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
        if nr == 2:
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
        "200": "youtube_folgestatus", "encoding": "youtube_encoding",
    }[modus]
    assert e.value.__cause__ is None and e.value.__context__ is None
    assert not list((a.wurzel / "state/teile").glob("*.teil"))
    assert not (a.wurzel / "data/x.mp4").exists()


@pytest.mark.parametrize("etag,cr", [(None, True), ('W/"schwach"', True), ('"stark"', False), ('"a", "b"', True)])
def test_ohne_starken_validator_eine_antwort_nie_versionsmischung(fall, etag, cr):
    l, a, n = fall
    alt = b"a" * 100000
    neu = b"b" * 100000
    erste = range_route(alt, etag=etag)
    zweite = range_route(neu, etag=etag)
    nr = 0

    def route(req):
        nonlocal nr
        nr += 1
        r = (erste if nr == 1 else zweite)(req)
        r.header["Date"] = "Mon, 26 Oct 2026 12:00:01 GMT"
        if not cr:
            r.header.pop("Content-Range", None)
        return r

    setze(n, route)
    ds, _, _ = l.lade_youtube([spur(alt)], 1, a.wurzel / "data/x.mp4", "youtube/" + VIDEO_A)
    assert ds[0].teil.read_bytes() == neu and nr == 2
    assert "Range" not in n.server.anfragen[-1].header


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


@pytest.mark.parametrize("modus", ["gesamt", "fallback_laenge"])
def test_erste_spur_muss_zu_filesize_passen(fall, modus):
    l, a, n = fall
    daten = b"a" * 10000
    normal = range_route(daten, etag=None if modus == "fallback_laenge" else '"v1"')

    def falsch(req):
        r = normal(req)
        if modus == "gesamt":
            r.header["Content-Range"] = "bytes 0-9999/10001"
        else:
            if "Range" not in req.header:
                r.body = r.body[:-1]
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
    ('range_kopf', 'youtube_erstkopf'), ('fallback_status', 'youtube_fallbackstatus'),
])
def test_versionsdiagnose_zeigt_erste_pruefgrenze(fall, modus, schritt):
    l, a, n = fall
    daten = b'safe bytes'
    normal = range_route(daten, etag=None if modus == 'fallback_status' else '"v1"')

    def falsch(req):
        r = normal(req)
        if modus == 'status' or (modus == 'fallback_status' and 'Range' not in req.header):
            r.status = 503
        if modus == 'range_status':
            r.status = 200
        if modus == 'encoding':
            r.header['Content-Encoding'] = 'synthetic-private-encoding'
        if modus == 'range':
            r.header['Content-Range'] = 'bytes 1-9/10'
            r.body = r.body[1:]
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
    assert len(n.server.anfragen) == (2 if modus == 'fallback_status' else 1)


@pytest.mark.parametrize(('laenge', 'schritt'), [(9, 'youtube_body_zu_kurz'), (11, 'youtube_body_zu_lang')])
def test_versionsdiagnose_unterscheidet_uebertragene_bytemenge(fall, monkeypatch, laenge, schritt):
    import httpx

    l, a, n = fall
    nr = 0

    def antwort(_):
        nonlocal nr
        nr += 1
        # Starker Validator und vollständiger erster Range; Bodymenge absichtlich falsch.
        return httpx.Response(206, headers={'ETag':'"v1"', 'Content-Range':'bytes 0-9/10'},
                              stream=httpx.ByteStream(b'x'*laenge))

    monkeypatch.setattr(n.client._transport, 'sende', antwort)
    with pytest.raises(MedienFehler) as info:
        l.lade_youtube([spur(b'x'*10)], 1, a.wurzel/'data/x.mp4', 'youtube/'+VIDEO_A)
    assert info.value.fehler.value == 'youtube_version'
    assert info.value.schritt == schritt
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert nr == 1 and not list((a.wurzel/'state/teile').glob('*.teil'))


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
