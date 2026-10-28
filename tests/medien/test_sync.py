from dataclasses import replace
import pytest
from panda_sync.medien import Art, MedienLink, verarbeite, kodiere_ausstehende
from panda_sync.ablage.ablage import Ablage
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


def test_kodierung_erst_nach_downloads(netz, umgebung, clips, monkeypatch):
    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")
    r = verarbeite([link], umgebung)
    assert r.vollstaendig and not r.dateien
    assert not list((umgebung.ablage.wurzel / "data").rglob("*.mp4"))
    r = kodiere_ausstehende(umgebung)[1]
    assert r.vollstaendig and len(r.dateien) == 1
    assert next(iter(r.dateien)).exists()


def test_youtube_vollstaendiger_replay(netz, umgebung, clips):
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK

    youtube_replay(netz, clips)
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")
    r = verarbeite([link], umgebung)
    assert r.vollstaendig, r.fehler
    assert netz.kontext.aktueller_aufruf is None
    r = kodiere_ausstehende(umgebung)[1]
    assert r.vollstaendig, r.fehler
    assert len(r.dateien) == 1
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
    from panda_sync.medien import sync

    u = urlsplit(P7_URL)
    key = ("GET", u.hostname, u.path)
    netz.server.routen[key] = range_route(clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")
    assert verarbeite([link], umgebung).vollstaendig
    ziel = next(iter(kodiere_ausstehende(umgebung)[1].dateien))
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
            raise AssertionError("Body oder Kodierung bei unveränderter Quelle")

        monkeypatch.setattr(neu.ablage, "schreibe_teil", verboten)
        monkeypatch.setattr(sync, "kodiere", verboten)
    r = verarbeite([link], neu)
    assert r.vollstaendig, r.fehler
    if veraenderung == "unveraendert":
        assert r.dateien == {ziel} and kodiere_ausstehende(neu) == {}
    else:
        assert kodiere_ausstehende(neu)[1].vollstaendig
    assert ziel.read_bytes() == alt


def test_nach_encoderfehler_quelle_ohne_body_neu_kodieren(netz, umgebung, clips, monkeypatch):
    from panda_sync.medien import sync
    from panda_sync.netz.unterprozess import FfmpegFehler
    from panda_sync.ausgabe.fehler import Fehler

    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")
    original = sync.kodiere

    def fehler(*a, **kw):
        raise FfmpegFehler(Fehler.FFMPEG_FEHLER)

    monkeypatch.setattr(sync, "kodiere", fehler)
    assert verarbeite([link], umgebung).vollstaendig
    assert not kodiere_ausstehende(umgebung)[1].vollstaendig
    teile = list((umgebung.ablage.wurzel / "state/teile").glob("*.teil"))
    assert len(teile) == 1
    neu = replace(umgebung)
    from panda_sync.netz.antwort import Antwort

    def verboten(self, *a, **kw):
        raise AssertionError("Quellbody erneut geladen")

    monkeypatch.setattr(Antwort, "strom", verboten)
    monkeypatch.setattr(sync, "kodiere", original)
    assert verarbeite([link], neu).vollstaendig
    assert kodiere_ausstehende(neu)[1].vollstaendig


def test_youtube_im_lauf_nur_einmal_laden_und_lokal_kopieren(netz, umgebung, clips):
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK

    youtube_replay(netz, clips)
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")
    assert verarbeite([link, replace(link, ordner=link.ordner / "weitere")], umgebung).vollstaendig
    assert sum(a.host.endswith("googlevideo.com") for a in netz.server.anfragen) == 2
    r = kodiere_ausstehende(umgebung)[1]
    assert r.vollstaendig and len(r.dateien) == 2
    assert len({p.read_bytes() for p in r.dateien}) == 1


def test_youtube_folgelauf_unveraendert_keine_bodies_oder_kodierung(netz, umgebung, clips, monkeypatch):
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK
    from panda_sync.medien import sync

    youtube_replay(netz, clips)
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")
    assert verarbeite([link], umgebung).vollstaendig
    ziel = next(iter(kodiere_ausstehende(umgebung)[1].dateien))

    def verboten(*a, **kw):
        raise AssertionError("Unverändertes Video neu geladen oder kodiert")

    monkeypatch.setattr(umgebung.ablage, "schreibe_teil", verboten)
    monkeypatch.setattr(sync, "kodiere", verboten)
    neu = replace(umgebung)
    r = verarbeite([link], neu)
    assert r.vollstaendig and r.dateien == {ziel} and kodiere_ausstehende(neu) == {}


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
    from panda_sync.medien import sync
    from panda_sync.netz.unterprozess import FfmpegFehler
    from panda_sync.ausgabe.fehler import Fehler
    from panda_sync.netz.kontext import Herkunft

    urls = [P7_URL, P7_URL.replace("Blatt%201", "zweites")]
    for url in urls:
        netz.kontext.merke_link(url, Herkunft("P5", 1))
        u = urlsplit(url)
        netz.server.routen[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    original = sync.kodiere
    nr = 0

    def einmal(*a, **kw):
        nonlocal nr
        nr += 1
        if nr == 1:
            raise FfmpegFehler(Fehler.VIDEO_ZU_GROSS)
        return original(*a, **kw)

    monkeypatch.setattr(sync, "kodiere", einmal)
    assert verarbeite(
        [MedienLink(Art.VIDEO, url, 1, umgebung.ablage.wurzel / "data/kurs") for url in urls], umgebung
    ).vollstaendig
    r = kodiere_ausstehende(umgebung)[1]
    assert not r.vollstaendig and r.fehler == (Fehler.VIDEO_ZU_GROSS,) and len(r.dateien) == 1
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
    assert kodiere_ausstehende(umgebung)[1].vollstaendig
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


def test_youtube_nach_encoderfehler_vollstaendige_spuren_wiederverwenden(netz, umgebung, clips, monkeypatch):
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK
    from panda_sync.medien import sync
    from panda_sync.netz.antwort import Antwort
    from panda_sync.netz.unterprozess import FfmpegFehler
    from panda_sync.ausgabe.fehler import Fehler

    youtube_replay(netz, clips)
    original = sync.kodiere
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")

    def fehler(*a, **kw):
        raise FfmpegFehler(Fehler.FFMPEG_FEHLER)

    monkeypatch.setattr(sync, "kodiere", fehler)
    assert verarbeite([link], umgebung).vollstaendig
    assert not kodiere_ausstehende(umgebung)[1].vollstaendig
    assert len(list((umgebung.ablage.wurzel / "state/teile").glob("*.teil"))) == 2
    strom = Antwort.strom

    def keine_medienbytes(self, *args, **kwargs):
        if self.regel == "Y3":
            raise AssertionError("Vollständige Spur erneut geladen")
        return strom(self, *args, **kwargs)

    monkeypatch.setattr(Antwort, "strom", keine_medienbytes)
    monkeypatch.setattr(sync, "kodiere", original)
    neu = replace(umgebung)
    assert verarbeite([link], neu).vollstaendig
    assert kodiere_ausstehende(neu)[1].vollstaendig
