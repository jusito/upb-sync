from dataclasses import replace
import pytest
from panda_sync.medien import Art, MedienLink, verarbeite
from hilfen.kodierdienst import kodiere_auftraege
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import lade
from panda_sync.quellen.basis import Umgebung
from hilfen.policy_faelle import P7_URL
from hilfen.medien_routen import range_route
from urllib.parse import urlsplit


@pytest.fixture
def umgebung(netz, tmp_path):
    return Umgebung(
        netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log), netz.log, netz.register, False
    )


def test_sync_datei_und_fehler(netz, umgebung):
    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(b"datei")
    link = MedienLink(Art.DATEI, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")
    r = verarbeite([link, replace(link, url=P7_URL.replace("Blatt%201", "unbekannt"))], umgebung)
    assert not r.vollstaendig and len(r.dateien) == 1
    assert next(iter(r.dateien)).read_bytes() == b"datei"


def test_kodierung_erst_im_dienst(netz, umgebung, clips, monkeypatch):
    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")
    r = verarbeite([link], umgebung)
    assert r.vollstaendig and not r.dateien and len(r.ausstehend) == 1
    assert not list((umgebung.ablage.wurzel / "data").rglob("*.mp4"))
    e = kodiere_auftraege(umgebung.ablage)
    assert len(e.dateien) == 1 and e.dateien == r.ausstehend
    assert next(iter(e.dateien)).exists()


def test_youtube_vollstaendiger_replay(netz, umgebung, clips):
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK

    youtube_replay(netz, clips)
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")
    r = verarbeite([link], umgebung)
    assert r.vollstaendig, r.fehler
    assert netz.kontext.aktueller_aufruf is None
    e = kodiere_auftraege(umgebung.ablage)
    assert e.verworfen == [] and len(e.dateien) == 1
    assert all(z.get("regel") in ("Y1", "Y2", "Y3", None) for z in netz.logzeilen())
    assert not any(z.get("methode") and z.get("fehler") for z in netz.logzeilen())
    assert all("Cookie" not in a.header for a in netz.server.anfragen)


def test_dry_run_nichts_persistiert(netz, umgebung):
    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(b"datei")
    umgebung.dry_run = True
    umgebung.ablage.dry_run = True
    r = verarbeite([MedienLink(Art.DATEI, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")], umgebung)
    assert r.vollstaendig
    assert not (umgebung.ablage.wurzel / "data").exists()
    assert not (umgebung.ablage.wurzel / "state").exists()


@pytest.mark.parametrize("veraenderung", ["unveraendert", "etag", "lokal", "geloescht"])
def test_video_folgelauf_version_und_integritaet(netz, umgebung, clips, monkeypatch, veraenderung):
    u = urlsplit(P7_URL)
    key = ("GET", u.hostname, u.path)
    netz.server.routen[key] = range_route(clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")
    assert verarbeite([link], umgebung).vollstaendig
    ziel = next(iter(kodiere_auftraege(umgebung.ablage).dateien))
    alt = ziel.read_bytes()
    if veraenderung == "etag":
        netz.server.routen[key] = range_route(clips["aac"].read_bytes(), etag='"v2"')
    if veraenderung == "lokal":
        ziel.write_bytes(b"kaputt")
    if veraenderung == "geloescht":
        ziel.unlink()
    neu = replace(umgebung)
    if veraenderung == "unveraendert":

        def verboten(*a, **kw):
            raise AssertionError("Body bei unveränderter Quelle")

        monkeypatch.setattr(neu.ablage, "schreibe_teil", verboten)
    r = verarbeite([link], neu)
    assert r.vollstaendig, r.fehler
    if veraenderung == "unveraendert":
        assert r.dateien == {ziel} and not r.ausstehend and kodiere_auftraege(neu.ablage).dateien == set()
    else:
        assert r.ausstehend == {ziel} and kodiere_auftraege(neu.ablage).dateien == {ziel}
    assert ziel.read_bytes() == alt


def test_nach_kodierfehler_neuabruf_mit_body(netz, umgebung, clips, monkeypatch):
    """D63: der Dienst verwirft Auftrag und Rohdatei; der nächste Sync lädt das Original neu."""
    from contextlib import contextmanager
    from panda_sync.medien import kodierdienst
    from panda_sync.netz.unterprozess import FfmpegFehler
    from panda_sync.ausgabe.fehler import Fehler
    from panda_sync.netz.antwort import Antwort

    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")

    @contextmanager
    def fehler(*a, **kw):
        raise FfmpegFehler(Fehler.FFMPEG_FEHLER)
        yield

    assert verarbeite([link], umgebung).vollstaendig
    with monkeypatch.context() as m:
        m.setattr(kodierdienst, "kodiere_strom", fehler)
        assert kodiere_auftraege(umgebung.ablage).verworfen == ["ffmpeg_fehler"]
    assert list((umgebung.ablage.wurzel / "state/teile").glob("*.teil")) == []
    neu = replace(umgebung)
    gelesen = []
    strom = Antwort.strom

    def zaehle(self, *a, **kw):
        for chunk in strom(self, *a, **kw):
            gelesen.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Antwort, "strom", zaehle)
    assert verarbeite([link], neu).vollstaendig
    assert sum(gelesen) == len(clips["aac"].read_bytes())
    assert len(kodiere_auftraege(neu.ablage).dateien) == 1


def test_youtube_im_lauf_nur_einmal_laden_und_lokal_kopieren(netz, umgebung, clips, monkeypatch):
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK
    from panda_sync.netz.antwort import Antwort

    youtube_replay(netz, clips)
    strom = Antwort.strom
    medienbytes = []

    def zaehle(self, *args, **kwargs):
        for chunk in strom(self, *args, **kwargs):
            if self.regel == "Y3":
                medienbytes.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Antwort, "strom", zaehle)
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")
    r = verarbeite([link, replace(link, ordner=link.ordner / "weitere")], umgebung)
    assert r.vollstaendig and len(r.ausstehend) == 2
    # je Spur ein Byte Kopfrunde plus die vollständige Spur in Stücken (Plan Medien-zweistufig §10)
    assert sum(medienbytes) == 2 + clips["video"].stat().st_size + clips["audio"].stat().st_size
    (auftrag,) = lade(umgebung.ablage).kodierung.values()
    assert len(auftrag["kopien"]) == 1
    e = kodiere_auftraege(umgebung.ablage)
    assert len(e.dateien) == 2
    assert len({p.read_bytes() for p in e.dateien}) == 1


def test_youtube_folgelauf_unveraendert_keine_bodies_oder_kodierung(netz, umgebung, clips, monkeypatch):
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK

    youtube_replay(netz, clips)
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")
    assert verarbeite([link], umgebung).vollstaendig
    ziel = next(iter(kodiere_auftraege(umgebung.ablage).dateien))

    def verboten(*a, **kw):
        raise AssertionError("Unverändertes Video neu geladen")

    monkeypatch.setattr(umgebung.ablage, "schreibe_teil", verboten)
    neu = replace(umgebung)
    r = verarbeite([link], neu)
    assert r.vollstaendig and r.dateien == {ziel} and not r.ausstehend
    assert kodiere_auftraege(neu.ablage).dateien == set()


def test_restliche_dateien_nach_statusfehler_weiter(netz, umgebung):
    from panda_sync.netz.kontext import Herkunft
    from hilfen.policy_faelle import P

    urls = [P + f"/pluginfile.php/55/mod_resource/content/0/{i}.pdf" for i in range(3)]
    for i, url in enumerate(urls):
        netz.kontext.merke_link(url, Herkunft("P5", 1))
        u = urlsplit(url)
        netz.server.route("GET", u.hostname, u.path, status=500 if i == 1 else 200, body=str(i).encode())
    ordner = umgebung.ablage.wurzel / "data/kurs"
    umgebung.ablage.schreibe(ordner / "1.pdf", b"alt")
    r = verarbeite([MedienLink(Art.DATEI, url, 1, ordner) for url in urls], umgebung)
    assert not r.vollstaendig and len(r.dateien) == 2
    assert (ordner / "1.pdf").read_bytes() == b"alt"
    assert (ordner / "2.pdf").read_bytes() == b"2"


def test_obergrenze_je_video_rest_laeuft_weiter(netz, umgebung, clips, monkeypatch):
    from contextlib import contextmanager
    from panda_sync.medien import kodierdienst
    from panda_sync.netz.unterprozess import FfmpegFehler
    from panda_sync.ausgabe.fehler import Fehler
    from panda_sync.netz.kontext import Herkunft

    urls = [P7_URL, P7_URL.replace("Blatt%201", "zweites")]
    for url in urls:
        netz.kontext.merke_link(url, Herkunft("P5", 1))
        u = urlsplit(url)
        netz.server.routen[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    original = kodierdienst.kodiere_strom
    nr = 0

    @contextmanager
    def einmal(*a, **kw):
        nonlocal nr
        nr += 1
        if nr == 1:
            raise FfmpegFehler(Fehler.VIDEO_ZU_GROSS)
        with original(*a, **kw) as strom:
            yield strom

    monkeypatch.setattr(kodierdienst, "kodiere_strom", einmal)
    assert verarbeite(
        [MedienLink(Art.VIDEO, url, 1, umgebung.ablage.wurzel / "data/kurs") for url in urls], umgebung
    ).vollstaendig
    e = kodiere_auftraege(umgebung.ablage)
    assert e.verworfen == ["video_zu_gross"] and len(e.dateien) == 1
    assert nr == 2


def test_medien_speichern_ueberschreibt_keine_neueren_adapterdaten(netz, umgebung, clips):
    from panda_sync.ablage.state import lade, speichere, DateiEintrag
    from panda_sync.medien.download import sha256

    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")
    assert verarbeite([link], umgebung).vollstaendig
    fremd = umgebung.ablage.wurzel / "data/kurs/termine.json"
    umgebung.ablage.schreibe(fremd, b"[]")
    aktuell = lade(umgebung.ablage)
    aktuell.kurse["1"] = {"semester": "WS2026-27"}
    aktuell.abrufe["panda-monatsansicht"] = {"abgerufen": "2026-10-27T00:00:00Z"}
    aktuell.dateien.append(DateiEintrag("panda/termine/1", None, 2, None, sha256(fremd), "data/kurs/termine.json"))
    speichere(umgebung.ablage, aktuell)
    assert len(kodiere_auftraege(umgebung.ablage).dateien) == 1
    danach = lade(umgebung.ablage)
    assert danach.kurse == aktuell.kurse and danach.abrufe == aktuell.abrufe
    assert {e.lokaler_pfad for e in danach.dateien} == {"data/kurs/termine.json", "data/kurs/Blatt 1.mp4"}


def test_kollisionsnamen_bleiben_bei_umgekehrter_reihenfolge_stabil(netz, umgebung):
    from panda_sync.netz.kontext import Herkunft
    from hilfen.policy_faelle import P

    urls = [P + f"/pluginfile.php/{i}/mod_resource/content/0/x.pdf" for i in (55, 66)]
    links = []
    for i, url in enumerate(urls):
        netz.kontext.merke_link(url, Herkunft("P5", 1))
        u = urlsplit(url)
        netz.server.routen[("GET", u.hostname, u.path)] = range_route(f"datei{i}".encode())
        links.append(MedienLink(Art.DATEI, url, 1, umgebung.ablage.wurzel / "data/kurs"))
    r = verarbeite(links, umgebung)
    vorher = {p: p.read_bytes() for p in r.dateien}
    assert r.vollstaendig and len(vorher) == 2
    r = verarbeite(reversed(links), replace(umgebung))
    assert r.vollstaendig and {p: p.read_bytes() for p in r.dateien} == vorher


def test_dry_run_geaenderter_bestand_bleibt_bytegleich(netz, umgebung):
    from panda_sync.ablage.state import speichere, State, DateiEintrag
    from panda_sync.medien.download import sha256

    ziel = umgebung.ablage.wurzel / "data/kurs/Blatt 1.pdf"
    umgebung.ablage.schreibe(ziel, b"alt")
    state = State(
        dateien=[DateiEintrag(urlsplit(P7_URL).path, '"alt"', 3, None, sha256(ziel), "data/kurs/Blatt 1.pdf")]
    )
    speichere(umgebung.ablage, state)
    statepfad = umgebung.ablage.wurzel / "state/state.json"
    vorher = statepfad.read_bytes()
    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(b"neu", etag='"neu"')
    umgebung.dry_run = True
    umgebung.ablage.dry_run = True
    r = verarbeite([MedienLink(Art.DATEI, P7_URL, 1, ziel.parent)], umgebung)
    assert r.vollstaendig and ziel.read_bytes() == b"alt" and statepfad.read_bytes() == vorher
    assert umgebung.ablage.geplant and not (umgebung.ablage.wurzel / "state/teile").exists()


def test_youtube_rolle_lehrend_startet_keinen_request(netz, umgebung):
    from hilfen.policy_faelle import YT_LINK
    from panda_sync.netz.kontext import Herkunft

    netz.kontext.merke_link(YT_LINK, Herkunft("P4", 2))
    stand = netz.stand()
    r = verarbeite([MedienLink(Art.YOUTUBE, YT_LINK, 2, umgebung.ablage.wurzel / "data/kurs")], umgebung)
    assert not r.vollstaendig and netz.stand() == stand


def test_youtube_nach_kodierfehler_spuren_neu_laden(netz, umgebung, clips, monkeypatch):
    """D63: nach dem Verwerfen gibt es keinen Spur-Cache mehr; der nächste Sync lädt neu."""
    from contextlib import contextmanager
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK
    from panda_sync.medien import kodierdienst
    from panda_sync.netz.antwort import Antwort
    from panda_sync.netz.unterprozess import FfmpegFehler
    from panda_sync.ausgabe.fehler import Fehler

    youtube_replay(netz, clips)
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")

    @contextmanager
    def fehler(*a, **kw):
        raise FfmpegFehler(Fehler.FFMPEG_FEHLER)
        yield

    assert verarbeite([link], umgebung).vollstaendig
    assert len(list((umgebung.ablage.wurzel / "state/teile").glob("*.teil"))) == 2
    with monkeypatch.context() as m:
        m.setattr(kodierdienst, "kodiere_strom", fehler)
        assert kodiere_auftraege(umgebung.ablage).verworfen == ["ffmpeg_fehler"]
    assert list((umgebung.ablage.wurzel / "state/teile").glob("*.teil")) == []
    strom = Antwort.strom
    medienbytes = []

    def zaehle(self, *args, **kwargs):
        for chunk in strom(self, *args, **kwargs):
            if self.regel == "Y3":
                medienbytes.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Antwort, "strom", zaehle)
    neu = replace(umgebung)
    assert verarbeite([link], neu).vollstaendig
    # je Spur ein Byte Kopfrunde plus die vollständige Spur in Stücken (Plan Medien-zweistufig §10)
    assert sum(medienbytes) == 2 + clips["video"].stat().st_size + clips["audio"].stat().st_size
    assert len(kodiere_auftraege(neu.ablage).dateien) == 1
