"""YouTube-Quellinhalt (Plan Medien-zweistufig §4.2, §7.1, §10; M22): bytegleiche Quellen nicht neu kodieren."""

import hashlib
import json
from dataclasses import replace

import pytest

from hilfen.kodierdienst import kodiere_auftraege
from hilfen.medien_routen import youtube_replay
from hilfen.policy_faelle import YT_LINK
from panda_sync.ablage import state as zustand
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import DateiEintrag, lade
from panda_sync.medien import Art, MedienLink, verarbeite
from panda_sync.medien.kodierung import quellinhalt
from panda_sync.netz.antwort import Antwort
from panda_sync.quellen.basis import Umgebung

VID = YT_LINK.rsplit("=", 1)[1]


@pytest.fixture
def umgebung(netz, tmp_path):
    return Umgebung(netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log), netz.log, netz.register,
                    False)


def signiert(netz, clips, nr, **kw):
    """Neue signierte Spur-URIs je Lauf (`sig`), wie YouTube sie jedem yt-dlp-Aufruf ausgibt."""
    def aendere(player):
        for s in player["streamingData"]["adaptiveFormats"]:
            s["url"] += f"&sig=synthetic{nr}"
    youtube_replay(netz, clips, aendere=aendere, **kw)


def medienbytes(monkeypatch):
    gelesen = []
    strom = Antwort.strom

    def zaehle(self, *a, **kw):
        for chunk in strom(self, *a, **kw):
            if self.regel == "Y3":
                gelesen.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Antwort, "strom", zaehle)
    return gelesen


@pytest.fixture
def kodiert(netz, umgebung, clips, fake_ffmpeg):
    signiert(netz, clips, 1)
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")
    assert verarbeite([link], umgebung).vollstaendig
    ziel = umgebung.ablage.wurzel / f"data/kurs/youtube__{VID}.mp4"
    assert kodiere_auftraege(umgebung.ablage).dateien == {ziel}
    (e,) = lade(umgebung.ablage).dateien
    hashes = [hashlib.sha256(clips[n].read_bytes()).hexdigest() for n in ("video", "audio")]
    assert e.quellinhalt_sha256 == quellinhalt(f"youtube/{VID}", hashes)
    return link, ziel, e


def test_neue_signierte_uri_gleiche_bytes_kein_auftrag(netz, umgebung, clips, kodiert, monkeypatch):
    link, ziel, alt = kodiert
    vorher = ziel.read_bytes(), ziel.stat().st_mtime_ns
    signiert(netz, clips, 2)
    gelesen = medienbytes(monkeypatch)
    r = verarbeite([link], replace(umgebung))
    assert r.vollstaendig and r.dateien == {ziel} and not r.ausstehend
    assert sum(gelesen) == 2 + clips["video"].stat().st_size + clips["audio"].stat().st_size  # Bodies geladen
    s = lade(umgebung.ablage)
    assert s.kodierung == {} and s.teile == {} and not list((umgebung.ablage.wurzel / "state/teile").iterdir())
    assert (ziel.read_bytes(), ziel.stat().st_mtime_ns) == vorher
    (neu,) = s.dateien
    assert neu.quellinhalt_sha256 == alt.quellinhalt_sha256 and neu.sha256 == alt.sha256
    assert [x["quellidentitaet"] for x in neu.spuren] != [x["quellidentitaet"] for x in alt.spuren]


def test_geaenderte_bytes_ergeben_auftrag(netz, umgebung, clips, kodiert, tmp_path):
    link, ziel, alt = kodiert
    anders = tmp_path / "anders"
    anders.mkdir()
    for n in ("video", "audio"):
        (anders / f"{n}.mp4").write_bytes(clips[n].read_bytes() + b"\0")
    signiert(netz, {**clips, "video": anders / "video.mp4", "audio": anders / "audio.mp4"}, 2)
    r = verarbeite([link], replace(umgebung))
    assert r.vollstaendig and r.ausstehend == {ziel} and not r.dateien
    (auftrag,) = lade(umgebung.ablage).kodierung.values()
    assert auftrag["quellinhalt_sha256"] != alt.quellinhalt_sha256


def test_offener_auftrag_gleicher_inhalt_bleibt(netz, umgebung, clips):
    signiert(netz, clips, 1)
    link = MedienLink(Art.YOUTUBE, YT_LINK, 1, umgebung.ablage.wurzel / "data/kurs")
    assert verarbeite([link], umgebung).vollstaendig
    vorher = lade(umgebung.ablage).kodierung
    teile = sorted((umgebung.ablage.wurzel / "state/teile").iterdir())
    signiert(netz, clips, 2)
    r = verarbeite([link], replace(umgebung))
    assert r.vollstaendig and len(r.ausstehend) == 1
    assert lade(umgebung.ablage).kodierung == vorher
    assert sorted((umgebung.ablage.wurzel / "state/teile").iterdir()) == teile


@pytest.mark.parametrize("quellpfad,erlaubt", [(f"youtube/{VID}", True), ("vimp/m106", True),
                                               ("/pluginfile.php/55/mod_resource/content/0/Blatt 1.mp4", False)])
def test_quellinhalt_an_youtube_erlaubt_an_direkten_videos_abgelehnt(umgebung, quellpfad, erlaubt):
    e = DateiEintrag(quellpfad, None, 3, None, "0" * 64, "data/v.mp4", kodiert=True)
    e.quellinhalt_sha256 = "1" * 64
    if erlaubt:
        zustand.speichere(umgebung.ablage, zustand.State(dateien=[e]))
        assert lade(umgebung.ablage).dateien == [e]
    else:
        with pytest.raises(ValueError):
            zustand.speichere(umgebung.ablage, zustand.State(dateien=[e]))
