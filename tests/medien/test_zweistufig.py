"""Zweistufige Medien im Sync (Plan Medien-zweistufig §7; M1–M3, M5, M9, M13, M17, M18)."""

import hashlib
import json
import secrets
import subprocess
import threading
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from hilfen.kodierdienst import kodiere_auftraege
from hilfen.medien_routen import range_route, youtube_replay
from hilfen.policy_faelle import P, P7_URL, V, V1_URL, YT_LINK
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import lade
from panda_sync.medien import Art, MedienLink, verarbeite
from panda_sync.netz.antwort import Antwort
from panda_sync.netz.kontext import Herkunft, Rolle
from panda_sync.quellen.basis import Umgebung

MP4_URL = P + "/pluginfile.php/55/mod_resource/content/0/clip.mp4"


def _sha(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


@pytest.fixture
def umgebung(netz, tmp_path):
    return Umgebung(netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log), netz.log, netz.register,
                    False)


def route(netz, url, daten, **kw):
    netz.kontext.merke_link(url, Herkunft("P5", 1))
    u = urlsplit(url)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(daten, **kw)


def vimp_seite(netz, f):
    """ViMP-Einbettung mit synthetischem Key/Token; beide gelten als Secrets des Laufs."""
    vorlage = (Path(__file__).parents[1] / "fixtures/vimp/embed.html").read_text()
    key, token = secrets.token_hex(16), secrets.token_hex(16)
    for s in (key, token):
        netz.register.merke(s)
    url = f"{V}/getMedium/{key}.mp4?format=mp4&token={token}"
    text = vorlage.replace("__SOURCES__", json.dumps([{"src": url, "label": "720p"}]))
    text = text.replace("__PLAYERCOMM__", "/media/playercomm?action=mediaview&context=embeded&id=4711&token=" + token)
    netz.server.route("GET", "videos.uni-paderborn.de", "/media/embed", body=text.encode())
    netz.kontext.merke_link(url, Herkunft("V1", 1))
    u = urlsplit(url)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(f, etag=None, **{"Content-Type": "video/mp4"})
    return key, token


def neu(u):
    return replace(u)


def test_sync_startet_nie_ffmpeg(netz, umgebung, clips, fake_ffmpeg, monkeypatch):
    """M1: ViMP, direktes Video, YouTube und Klassifikationswechsel nur laden und einreihen."""
    starts = []
    original = subprocess.Popen

    def spion(*a, **kw):
        starts.append(a)
        return original(*a, **kw)

    monkeypatch.setattr(subprocess, "Popen", spion)
    ordner = umgebung.ablage.wurzel / "data/kurs"
    route(netz, MP4_URL, b"rohe bytes", **{"Content-Type": "application/octet-stream"})
    assert verarbeite([MedienLink(Art.DATEI, MP4_URL, 1, ordner)], umgebung).vollstaendig
    roh = (ordner / "clip.mp4").read_bytes()
    route(netz, P7_URL, clips["aac"].read_bytes())
    route(netz, MP4_URL, b"rohe bytes", **{"Content-Type": "video/mp4"})
    vimp_seite(netz, clips["aac"].read_bytes())
    youtube_replay(netz, clips)
    links = [MedienLink(Art.VIDEO, P7_URL, 1, ordner), MedienLink(Art.DATEI, MP4_URL, 1, ordner),
             MedienLink(Art.VIMP, V1_URL, 1, ordner / "vimp", 106), MedienLink(Art.YOUTUBE, YT_LINK, 1, ordner)]
    r = verarbeite(links, neu(umgebung))
    assert r.vollstaendig, r.fehler
    assert starts == [] and fake_ffmpeg.starts() == []
    s = lade(umgebung.ablage)
    assert len(s.kodierung) == 4
    assert {s.teile[k]["ziel"] for k in s.kodierung} == {
        "data/kurs/Blatt 1.mp4", "data/kurs/clip.mp4", "data/kurs/vimp/video.mp4",
        f"data/kurs/youtube__{YT_LINK.rsplit('=', 1)[1]}.mp4"}
    assert r.dateien == frozenset() and len(r.ausstehend) == 4
    # Klassifikationswechsel: die rohe Datei bleibt bis zur Übernahme.
    assert (ordner / "clip.mp4").read_bytes() == roh
    assert not (ordner / "Blatt 1.mp4").exists() and not (ordner / "vimp").exists()


def test_data_erhaelt_keine_rohfassung_alte_bleibt_bis_zur_uebernahme(netz, umgebung, clips, fake_ffmpeg):
    """M2: Beobachter über data/ während des Syncs."""
    ordner = umgebung.ablage.wurzel / "data/kurs"
    route(netz, P7_URL, clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, ordner)
    assert verarbeite([link], umgebung).vollstaendig
    ziel = ordner / "Blatt 1.mp4"
    assert kodiere_auftraege(umgebung.ablage).dateien == {ziel}
    alt = ziel.read_bytes(), ziel.stat().st_mtime_ns
    neu_roh = clips["mp3"].read_bytes()
    route(netz, P7_URL, neu_roh, etag='"v2"')
    gesehen, ende = set(), threading.Event()

    def beobachte():
        while not ende.is_set():
            for p in (umgebung.ablage.wurzel / "data").rglob("*"):
                try:
                    if p.is_file():
                        gesehen.add(_sha(p.read_bytes()))
                except OSError:
                    pass

    t = threading.Thread(target=beobachte)
    t.start()
    try:
        r = verarbeite([link], neu(umgebung))
    finally:
        ende.set()
        t.join()
    assert r.vollstaendig and r.ausstehend == {ziel} and not r.dateien
    assert _sha(neu_roh) not in gesehen
    assert (ziel.read_bytes(), ziel.stat().st_mtime_ns) == alt
    assert sorted(p.name for p in ordner.iterdir()) == ["Blatt 1.mp4"]
    assert kodiere_auftraege(umgebung.ablage).dateien == {ziel}
    (e,) = lade(umgebung.ablage).dateien
    assert e.etag == '"v2"' and e.kodiert and ziel.stat().st_mtime_ns != alt[1]


def test_abbruch_im_download_kein_auftrag(netz, umgebung, clips):
    """M3: ein Auftrag erst nach vollständigen, geprüften Eingaben."""
    route(netz, P7_URL, clips["aac"].read_bytes(), abbruch_nach=1000)
    r = verarbeite([MedienLink(Art.VIDEO, P7_URL, 1, umgebung.ablage.wurzel / "data/kurs")], umgebung)
    assert not r.vollstaendig and not r.ausstehend
    assert lade(umgebung.ablage).kodierung == {}


def test_synthetische_secrets_der_urls_nie_in_state(netz, umgebung, clips):
    """M3: ViMP-Key und -Token stehen weder im Auftrag noch sonst in state/."""
    from tests.geheim.test_kanaele import _getroffen, _varianten

    key, token = vimp_seite(netz, clips["aac"].read_bytes())
    r = verarbeite([MedienLink(Art.VIMP, V1_URL, 1, umgebung.ablage.wurzel / "data/kurs", 106)], umgebung)
    assert r.vollstaendig and len(lade(umgebung.ablage).kodierung) == 1
    for p in (umgebung.ablage.wurzel / "state").rglob("*.json"):
        for s in (key, token):
            assert not _getroffen(p.read_bytes(), _varianten(s)), p.name


def test_ausstehend_enthaelt_ziel_und_kopien(netz, umgebung, clips):
    """M5, M9: YouTube in zwei Kursen ergibt einen Auftrag mit Kopie; ausstehend je Kurs."""
    netz.kontext.setze_rolle(5, Rolle.STUDIEREND)
    netz.kontext.merke_link(YT_LINK, Herkunft("P4", 5))
    youtube_replay(netz, clips)
    eins = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/eins", 11)
    fuenf = MedienLink(Art.YOUTUBE, YT_LINK, 5, umgebung.ablage.wurzel / "data/fuenf", 55)
    r1 = verarbeite([eins], umgebung)
    medien = sum(a.host.endswith("googlevideo.com") for a in netz.server.anfragen)
    r5 = verarbeite([fuenf], umgebung)
    vid = YT_LINK.rsplit("=", 1)[1]
    assert r1.vollstaendig and r5.vollstaendig
    assert r1.ausstehend == {eins.ordner / f"youtube__{vid}.mp4"} and not r1.dateien
    assert r5.ausstehend == {fuenf.ordner / f"youtube__{vid}.mp4"} and not r5.dateien
    (auftrag,) = lade(umgebung.ablage).kodierung.values()
    assert auftrag["kopien"] == [{"ziel": f"data/fuenf/youtube__{vid}.mp4", "kurs": 5, "cmid": 55}]
    assert sum(a.host.endswith("googlevideo.com") for a in netz.server.anfragen) == medien  # nur einmal geladen
    # Ein zweiter Link derselben Quelle erzeugt keine doppelte Kopie.
    verarbeite([fuenf], umgebung)
    (auftrag,) = lade(umgebung.ablage).kodierung.values()
    assert len(auftrag["kopien"]) == 1
    ergebnis = kodiere_auftraege(umgebung.ablage)
    assert ergebnis.dateien == {eins.ordner / f"youtube__{vid}.mp4", fuenf.ordner / f"youtube__{vid}.mp4"}


def test_neue_datei_gleichen_namens_neben_offenem_ziel_erhaelt_suffix(netz, umgebung, clips):
    """M9: belegte Namen umfassen Ziele und Kopien offener Aufträge."""
    ordner = umgebung.ablage.wurzel / "data/kurs"
    route(netz, P7_URL, clips["aac"].read_bytes())
    assert verarbeite([MedienLink(Art.VIDEO, P7_URL, 1, ordner)], umgebung).vollstaendig
    andere = P + "/pluginfile.php/55/mod_resource/content/1/Blatt%201.mp4"
    route(netz, andere, b"andere datei", **{"Content-Type": "application/pdf"})
    r = verarbeite([MedienLink(Art.DATEI, andere, 1, ordner)], neu(umgebung))
    (datei,) = r.dateien
    assert datei.name.startswith("Blatt 1~") and len(datei.stem.split("~")[1]) == 8
    assert not (ordner / "Blatt 1.mp4").exists()
    # Kopienziele offener Aufträge sind ebenso belegt.
    s = lade(umgebung.ablage)
    (k,) = s.kodierung
    s.kodierung[k]["kopien"] = [{"ziel": "data/kopie/belegt.mp4", "kurs": 1, "cmid": None}]
    from panda_sync.ablage.state import speichere
    speichere(umgebung.ablage, s)
    u2 = neu(umgebung)
    verarbeite([], u2)
    assert u2._medien_lauf.belegt[umgebung.ablage.wurzel / "data/kopie/belegt.mp4"] == urlsplit(P7_URL).path


def test_nach_kodierfehler_laedt_naechster_sync_neu_und_reiht_ein(netz, umgebung, clips, fake_ffmpeg, monkeypatch):
    """M13: verworfen → Original fehlt → genau ein neuer Download je Sync."""
    gelesen = []
    strom = Antwort.strom

    def zaehle(self, *a, **kw):
        for chunk in strom(self, *a, **kw):
            if self.regel == "P7":
                gelesen.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Antwort, "strom", zaehle)
    ordner = umgebung.ablage.wurzel / "data/kurs"
    route(netz, P7_URL, clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, ordner)
    assert verarbeite([link], umgebung).vollstaendig
    fake_ffmpeg.konfiguriere(modus="exit")
    assert kodiere_auftraege(umgebung.ablage).verworfen == ["ffmpeg_fehler"]
    assert lade(umgebung.ablage).kodierung == {} and not list((umgebung.ablage.wurzel / "state/teile").iterdir())
    gelesen.clear()
    r = verarbeite([link], neu(umgebung))
    assert r.vollstaendig and r.ausstehend == {ordner / "Blatt 1.mp4"}
    assert sum(gelesen) == len(clips["aac"].read_bytes())
    assert len(lade(umgebung.ablage).kodierung) == 1
    fake_ffmpeg.konfiguriere()
    assert kodiere_auftraege(umgebung.ablage).dateien == {ordner / "Blatt 1.mp4"}


def test_dry_run_keine_rohdatei_kein_auftrag_state_bytegleich(netz, umgebung, clips):
    """M17: geplante download/kodiere, sonst nichts."""
    (umgebung.ablage.wurzel / "state").mkdir()
    (umgebung.ablage.wurzel / "state/.sperre").write_bytes(b"")
    route(netz, P7_URL, clips["aac"].read_bytes())
    vimp_seite(netz, clips["aac"].read_bytes())
    youtube_replay(netz, clips)
    umgebung.dry_run = umgebung.ablage.dry_run = True
    ordner = umgebung.ablage.wurzel / "data/kurs"
    vorher = {p.name: p.read_bytes() for p in (umgebung.ablage.wurzel / "state").iterdir()}
    r = verarbeite([MedienLink(Art.VIDEO, P7_URL, 1, ordner), MedienLink(Art.VIMP, V1_URL, 1, ordner / "v", 106),
                    MedienLink(Art.YOUTUBE, YT_LINK, 1, ordner)], umgebung)
    assert r.vollstaendig
    assert {p.name: p.read_bytes() for p in (umgebung.ablage.wurzel / "state").iterdir()} == vorher
    assert not (umgebung.ablage.wurzel / "data").exists()
    arten = [a for a, _ in umgebung.ablage.geplant]
    assert arten.count("download") == 3 and arten.count("kodiere") == 3


def test_integritaet_wird_ueber_auftrag_und_dienst_wiederhergestellt(netz, umgebung, clips, fake_ffmpeg):
    """M18: lokale Abweichung eines Videos → Auftrag; die abweichende Datei bleibt bis zur Übernahme."""
    ordner = umgebung.ablage.wurzel / "data/kurs"
    route(netz, P7_URL, clips["aac"].read_bytes())
    link = MedienLink(Art.VIDEO, P7_URL, 1, ordner)
    verarbeite([link], umgebung)
    ziel = ordner / "Blatt 1.mp4"
    kodiere_auftraege(umgebung.ablage)
    ziel.write_bytes(b"kaputt")
    r = verarbeite([link], neu(umgebung))
    assert r.vollstaendig and r.ausstehend == {ziel} and ziel.read_bytes() == b"kaputt"
    assert kodiere_auftraege(umgebung.ablage).dateien == {ziel}
    assert ziel.read_bytes() == fake_ffmpeg.ausgabe.read_bytes()
    assert lade(umgebung.ablage).dateien[0].sha256 == _sha(ziel.read_bytes())


@pytest.mark.parametrize("anders", [False, True])
def test_youtube_umgekehrte_reihenfolge_ein_auftrag(netz, umgebung, clips, fake_ffmpeg, tmp_path, anders):
    """MZ-R1: Lauf 1 mit [a, b], Lauf 2 mit [b, a] ergibt genau einen Auftrag für dieselbe Quelle."""
    youtube_replay(netz, clips)
    vid = YT_LINK.rsplit("=", 1)[1]
    a = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/a", 11)
    b = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/b", 22)
    ziel_a, ziel_b = a.ordner / f"youtube__{vid}.mp4", b.ordner / f"youtube__{vid}.mp4"
    assert verarbeite([a, b], umgebung).ausstehend == {ziel_a, ziel_b}
    ((k, vorher),) = lade(umgebung.ablage).kodierung.items()
    if anders:
        neu_clips = tmp_path / "neu"
        neu_clips.mkdir()
        for n in ("video", "audio"):
            (neu_clips / f"{n}.mp4").write_bytes(clips[n].read_bytes() + b"\0")
        youtube_replay(netz, {**clips, "video": neu_clips / "video.mp4", "audio": neu_clips / "audio.mp4"})
    r = verarbeite([b, a], neu(umgebung))
    assert r.vollstaendig and r.ausstehend == {ziel_a, ziel_b}
    s = lade(umgebung.ablage)
    ((k2, auftrag),) = s.kodierung.items()
    if anders:
        # Umgestellt: neues Hauptziel b, das alte Hauptziel a ist Kopie; alte Rohdateien sind weg.
        assert s.teile[k2]["ziel"] == str(ziel_b.relative_to(umgebung.ablage.wurzel))
        assert auftrag["kopien"] == [{"ziel": str(ziel_a.relative_to(umgebung.ablage.wurzel)), "kurs": 1, "cmid": 11}]
        assert set(s.teile) == set(auftrag["eingaben"]) and not set(vorher["eingaben"]) & set(s.teile)
    else:
        assert (k2, auftrag) == (k, vorher)
    assert sorted(p.stem for p in (umgebung.ablage.wurzel / "state/teile").glob("*.teil")) == sorted(auftrag["eingaben"])
    assert kodiere_auftraege(umgebung.ablage).dateien == {ziel_a, ziel_b}
    assert len(fake_ffmpeg.starts()) == 1


def test_kaputter_auftrag_ohne_teile_bei_kopie_wird_umgestellt(netz, umgebung, clips):
    """MZ-R8: Auftrag, dessen Eingabe-teile fehlen, über ein Kopieziel gefunden → Neuabruf und Umstellung (§7.1)."""
    from panda_sync.ablage.state import speichere

    youtube_replay(netz, clips)
    vid = YT_LINK.rsplit("=", 1)[1]
    a = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/a", 11)
    b = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/b", 22)
    ziel_a, ziel_b = a.ordner / f"youtube__{vid}.mp4", b.ordner / f"youtube__{vid}.mp4"
    assert verarbeite([a, b], umgebung).vollstaendig
    s = lade(umgebung.ablage)
    ((alt_k, alt),) = s.kodierung.items()
    for e in alt["eingaben"]:
        del s.teile[e]  # beschädigt: Auftrag ohne Teil-Einträge
    speichere(umgebung.ablage, s)
    r = verarbeite([b, a], neu(umgebung))
    assert r.vollstaendig, r.fehler
    assert r.ausstehend == {ziel_a, ziel_b}
    s = lade(umgebung.ablage)
    ((k, auftrag),) = s.kodierung.items()
    assert k != alt_k and s.teile[k]["ziel"] == str(ziel_b.relative_to(umgebung.ablage.wurzel))
    assert auftrag["kopien"] == [{"ziel": str(ziel_a.relative_to(umgebung.ablage.wurzel)), "kurs": 1, "cmid": 11}]
    assert sorted(p.stem for p in (umgebung.ablage.wurzel / "state/teile").glob("*.teil")) == sorted(auftrag["eingaben"])
