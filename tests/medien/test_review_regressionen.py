"""Gegenproben aus dem unabhängigen AP-E-Erstreview (73e06cb6), 2026-10-27."""

from dataclasses import replace
from urllib.parse import urlsplit
import pytest
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import State, lade
from panda_sync.medien.download import Lader
from panda_sync.medien import Art, MedienLink, verarbeite, kodiere_ausstehende
from panda_sync.netz.antwort import NetzFehler
from panda_sync.netz.kontext import Herkunft
from panda_sync.quellen.basis import Umgebung
from hilfen.medien_routen import range_route
from hilfen.policy_faelle import P


def bind(netz, url, data, **kwargs):
    netz.kontext.merke_link(url, Herkunft("P5", 1))
    u = urlsplit(url)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(data, **kwargs)


@pytest.mark.parametrize("art", [Art.DATEI, Art.VIDEO])
def test_distinct_video_filenames_survive(netz, tmp_path, clips, art):
    a = Ablage(tmp_path, netz.register, netz.log)
    env = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    urls = [P + "/pluginfile.php/55/mod_folder/content/0/lecture." + ext for ext in ("avi", "mov")]
    for url, clip in zip(urls, ("aac", "still")):
        bind(netz, url, clips[clip].read_bytes(), **{"Content-Type": "video/mp4"})
    result = verarbeite([MedienLink(art, url, 1, tmp_path / "data/kurs") for url in urls], env)
    assert result.vollstaendig, result.fehler
    encoded = kodiere_ausstehende(env)[1]
    persisted = lade(a)
    print(
        "COLLISION",
        art,
        "complete=",
        encoded.vollstaendig,
        "files=",
        len(encoded.dateien),
        "errors=",
        encoded.fehler,
        "state_sources=",
        [e.quellpfad for e in persisted.dateien],
    )
    assert encoded.vollstaendig and len(encoded.dateien) == 2


def test_resume_is_bound_to_source(netz, tmp_path):
    a = Ablage(tmp_path, netz.register, netz.log)
    loader = Lader(netz.client, a, State())
    target = tmp_path / "data/kurs/file.pdf"
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.pdf"
    new = P + "/pluginfile.php/66/mod_resource/content/0/file.pdf"
    bind(netz, old, b"a" * 200000, abbruch_nach=100000)
    with pytest.raises(NetzFehler):
        loader.lade(old, 1, target)
    bind(netz, new, b"b" * 200000)
    loader = Lader(netz.client, a, lade(a))
    r = loader.lade(new, 1, target)
    loader.bestaetige(r, target)
    data = target.read_bytes()
    print(
        "RESUME",
        "prefix_old=",
        data.startswith(b"a" * 65536),
        "suffix_new=",
        data.endswith(b"b" * 134464),
        "range=",
        netz.server.anfragen[-1].header.get("Range"),
    )
    assert data == b"b" * 200000


def test_complete_source_reuse_is_bound_to_source(netz, tmp_path):
    a = Ablage(tmp_path, netz.register, netz.log)
    loader = Lader(netz.client, a, State())
    target = tmp_path / "data/kurs/file.mp4"
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.mp4"
    new = P + "/pluginfile.php/66/mod_resource/content/0/file.mp4"
    bind(netz, old, b"a" * 200000)
    loader.lade(old, 1, target)
    bind(netz, new, b"b" * 200000)
    loader = Lader(netz.client, a, lade(a))
    r = loader.lade(new, 1, target)
    print(
        "COMPLETE_CACHE",
        "source_changed=",
        r.quellpfad == urlsplit(new).path,
        "reused_old_bytes=",
        r.teil.read_bytes() == b"a" * 200000,
    )
    assert r.teil.read_bytes() == b"b" * 200000


def test_source_switch_through_public_api(netz, tmp_path):
    a = Ablage(tmp_path, netz.register, netz.log)
    env = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.pdf"
    new = P + "/pluginfile.php/66/mod_resource/content/0/file.pdf"
    bind(netz, old, b"a" * 200000, abbruch_nach=100000)
    assert not verarbeite([MedienLink(Art.DATEI, old, 1, tmp_path / "data/kurs")], env).vollstaendig
    bind(netz, new, b"b" * 200000)
    result = verarbeite([MedienLink(Art.DATEI, new, 1, tmp_path / "data/kurs")], replace(env))
    assert result.vollstaendig
    data = next(iter(result.dateien)).read_bytes()
    print(
        "PUBLIC_API_MIX",
        "complete=",
        result.vollstaendig,
        "old_byte_count=",
        data.count(b"a"),
        "new_byte_count=",
        data.count(b"b"),
    )
    assert data == b"b" * 200000


def test_all_output_audio_tracks_are_aac(netz, tmp_path, clips):
    import subprocess, json
    from panda_sync.medien.video import kodiere

    a = Ablage(tmp_path, netz.register, netz.log)
    source = tmp_path / "state/teile/mixed.teil"
    source.parent.mkdir(parents=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(clips["aac"]),
            "-i",
            str(clips["mp3"]),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-map",
            "1:a:0",
            "-c",
            "copy",
            "-f",
            "mp4",
            "-y",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    target = tmp_path / "data/out.mp4"
    kodiere(source, target, a, netz.register, netz.log)
    streams = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(target)])
    )["streams"]
    audio = [s["codec_name"] for s in streams if s["codec_type"] == "audio"]
    print("OUTPUT_AUDIO_CODECS", audio)
    assert audio and all(codec == "aac" for codec in audio)


def test_download_preserves_adapter_metadata_namespace(netz, tmp_path):
    from panda_sync.ablage.state import DateiEintrag, speichere
    from panda_sync.medien.download import sha256

    a = Ablage(tmp_path, netz.register, netz.log)
    target = tmp_path / "data/kurs/aktivitaet.json"
    a.schreibe(target, b'{"cmid":101}')
    speichere(
        a,
        State(
            dateien=[
                DateiEintrag("panda/aktivitaet/101", None, None, None, sha256(target), "data/kurs/aktivitaet.json")
            ]
        ),
    )
    env = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    url = P + "/pluginfile.php/55/mod_resource/content/0/aktivitaet.json"
    bind(netz, url, b"attachment-content")
    result = verarbeite([MedienLink(Art.DATEI, url, 1, target.parent)], env)
    print(
        "ADAPTER_NAME",
        "complete=",
        result.vollstaendig,
        "original_preserved=",
        target.read_bytes() == b'{"cmid":101}',
        "source_entry_count=",
        len(lade(a).dateien),
    )
    assert result.vollstaendig and target.read_bytes() == b'{"cmid":101}'


@pytest.mark.parametrize("vollstaendig", [False, True])
@pytest.mark.parametrize("wechsel", [False, True])
def test_quellbindung_ueber_persistierte_laderlaeufe(netz, tmp_path, vollstaendig, wechsel):
    a = Ablage(tmp_path, netz.register, netz.log)
    target = tmp_path / "data/kurs/file.mp4"
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.mp4"
    new = P + f"/pluginfile.php/{66 if wechsel else 55}/mod_resource/content/0/file.mp4"
    bind(netz, old, b"a" * 200000, abbruch_nach=None if vollstaendig else 100000)
    loader = Lader(netz.client, a, State())
    if vollstaendig:
        loader.lade(old, 1, target)
    else:
        with pytest.raises(NetzFehler):
            loader.lade(old, 1, target)
    persisted = lade(a)
    key = loader.schluessel(target)
    assert persisted.teile[key].get("quellidentitaet")
    bind(netz, new, (b"b" if wechsel else b"a") * 200000)
    loader = Lader(netz.client, a, lade(a))
    r = loader.lade(new, 1, target)
    assert r.teil.read_bytes() == (b"b" if wechsel else b"a") * 200000
    assert netz.server.anfragen[-1].header["Range"] == (
        "bytes=65536-" if not vollstaendig and not wechsel else "bytes=0-"
    )


@pytest.mark.parametrize("vollstaendig", [False, True])
@pytest.mark.parametrize("wechsel", [False, True])
def test_quellbindung_ueber_persistierte_medienlaeufe(netz, tmp_path, vollstaendig, wechsel):
    a = Ablage(tmp_path, netz.register, netz.log)
    env = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.pdf"
    new = P + f"/pluginfile.php/{66 if wechsel else 55}/mod_resource/content/0/file.pdf"
    bind(netz, old, b"a" * 200000, abbruch_nach=None if vollstaendig else 100000)
    if vollstaendig:
        # Vollständige Quelle nach abgebrochenem Sichtbarmachen: kein Dateieintrag reserviert den Namen.
        Lader(netz.client, a, State()).lade(old, 1, tmp_path / "data/kurs/file.pdf")
    else:
        assert not verarbeite([MedienLink(Art.DATEI, old, 1, tmp_path / "data/kurs")], env).vollstaendig
    bind(netz, new, (b"b" if wechsel else b"a") * 200000)
    result = verarbeite([MedienLink(Art.DATEI, new, 1, tmp_path / "data/kurs")], replace(env))
    assert result.vollstaendig
    assert next(iter(result.dateien)).read_bytes() == (b"b" if wechsel else b"a") * 200000


def test_querywerte_bleiben_nur_im_digest(netz, tmp_path):
    import secrets

    secret = secrets.token_hex(16)
    netz.register.merke(secret)
    a = Ablage(tmp_path, netz.register, netz.log)
    url = "https://videos.uni-paderborn.de/getMedium/" + secrets.token_hex(16) + ".mp4?token=" + secret
    netz.kontext.merke_link(url, Herkunft("V1", 1))
    u = urlsplit(url)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(b"video")
    loader = Lader(netz.client, a, State())
    loader.lade(url, 1, tmp_path / "data/video.mp4", quellpfad="vimp/m106")
    daten = (tmp_path / "state/state.json").read_text()
    assert secret not in daten and "token" not in daten and "/getMedium/" not in daten
    assert "quellidentitaet" in daten


@pytest.mark.parametrize("art", [Art.DATEI, Art.VIDEO])
def test_mp4_kollisionen_bleiben_in_folgelauf_und_umgekehrter_reihenfolge_stabil(
    netz, tmp_path, clips, art, monkeypatch
):
    from panda_sync.medien.mp4info import untersuche

    a = Ablage(tmp_path, netz.register, netz.log)
    env = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    urls = [P + "/pluginfile.php/55/mod_folder/content/0/lecture." + ext for ext in ("avi", "mov")]
    links = []
    for url, clip in zip(urls, ("aac", "still")):
        bind(netz, url, clips[clip].read_bytes(), **{"Content-Type": "video/mp4"})
        links.append(MedienLink(art, url, 1, tmp_path / "data/kurs"))
    assert verarbeite(links, env).vollstaendig
    teile = lade(a).teile
    assert len(teile) == 2 and len({t["ziel"] for t in teile.values()}) == 2
    for key, teil in teile.items():
        assert key == env._medien_lauf.lader.schluessel(tmp_path / teil["ziel"])
        assert (tmp_path / "state/teile" / f"{key}.teil").exists()
    first = kodiere_ausstehende(env)[1]
    assert first.vollstaendig and len(first.dateien) == 2
    vorher = {p: p.read_bytes() for p in first.dateien}
    state = lade(a)
    assert {e.lokaler_pfad for e in state.dateien} == {str(p.relative_to(tmp_path)) for p in first.dateien}
    for e in state.dateien:
        assert untersuche(tmp_path / e.lokaler_pfad).audio == e.quellpfad.endswith("lecture.avi")

    def verboten(*args, **kwargs):
        raise AssertionError("Unveränderte Videos erneut geladen")

    monkeypatch.setattr(a, "schreibe_teil", verboten)
    second = verarbeite(reversed(links), replace(env))
    assert second.vollstaendig and second.dateien == first.dateien
    assert kodiere_ausstehende(env) == {}
    assert {p: p.read_bytes() for p in second.dateien} == vorher


@pytest.mark.parametrize(
    "name",
    [
        "aktivitaet.json",
        "anweisung.md",
        "kurs.json",
        "anweisungen.md",
        "termine.json",
        "bewertung.json",
        "feedback.md",
        "review__a123.md",
    ],
)
@pytest.mark.parametrize("vorhanden", [False, True])
def test_adapter_namensraum_ist_vor_download_reserviert(netz, tmp_path, name, vorhanden):
    from dataclasses import asdict
    from panda_sync.ablage.state import DateiEintrag, speichere
    from panda_sync.medien.download import sha256

    a = Ablage(tmp_path, netz.register, netz.log)
    ziel = tmp_path / "data/kurs" / name
    vorher = None
    if vorhanden:
        a.schreibe(ziel, b"adapter-metadaten")
        vorher = DateiEintrag("panda/adapter/101", None, 17, None, sha256(ziel), str(ziel.relative_to(tmp_path)))
        speichere(a, State(dateien=[vorher]))
    env = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    url = P + "/pluginfile.php/55/mod_resource/content/0/" + name
    bind(netz, url, b"download")
    r = verarbeite([MedienLink(Art.DATEI, url, 1, ziel.parent)], env)
    assert r.vollstaendig and len(r.dateien) == 1
    download = next(iter(r.dateien))
    assert download != ziel and download.read_bytes() == b"download"
    assert "~" in download.name and download.suffix == ziel.suffix
    if vorhanden:
        assert ziel.read_bytes() == b"adapter-metadaten"
        danach = next(e for e in lade(a).dateien if e.lokaler_pfad == vorher.lokaler_pfad)
        assert asdict(danach) == asdict(vorher)
    else:
        assert not ziel.exists()


def test_normaler_dateiname_im_adapterordner_bleibt_unveraendert(netz, tmp_path):
    a = Ablage(tmp_path, netz.register, netz.log)
    env = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    url = P + "/pluginfile.php/55/mod_resource/content/0/notizen.json"
    bind(netz, url, b"download")
    ziel = tmp_path / "data/kurs/notizen.json"
    r = verarbeite([MedienLink(Art.DATEI, url, 1, ziel.parent)], env)
    assert r.vollstaendig and r.dateien == {ziel} and ziel.read_bytes() == b"download"


@pytest.mark.parametrize("codecs", [("aac", "mp3"), ("mp3", "aac"), ("aac", "aac")])
def test_alle_gemappten_audiospuren_sind_nachweislich_aac(netz, tmp_path, clips, codecs):
    import json, subprocess
    from panda_sync.medien.mp4info import untersuche
    from panda_sync.medien.video import kodiere

    a = Ablage(tmp_path, netz.register, netz.log)
    source = tmp_path / "state/teile/multi.teil"
    source.parent.mkdir(parents=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(clips[codecs[0]]),
            "-i",
            str(clips[codecs[1]]),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-map",
            "1:a:0",
            "-c",
            "copy",
            "-f",
            "mp4",
            "-y",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    info = untersuche(source)
    assert info.audio and info.aac == all(c == "aac" for c in codecs)
    target = tmp_path / "data/multi.mp4"
    kodiere(source, target, a, netz.register, netz.log, audio="copy")
    streams = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(target)])
    )["streams"]
    assert [s["codec_name"] for s in streams if s["codec_type"] == "audio"] == ["aac", "aac"]
    if codecs == ("aac", "aac"):
        for nr in (0, 1):

            def md5(p):
                return subprocess.check_output(
                    ["ffmpeg", "-v", "error", "-i", str(p), "-map", f"0:a:{nr}", "-c", "copy", "-f", "md5", "-"]
                )

            assert md5(source) == md5(target)


@pytest.mark.parametrize("wechsel", [False, True])
@pytest.mark.parametrize("bestaetigt", [False, True])
def test_youtube_generischer_pfad_bindet_queryressource_und_vollcache(netz, tmp_path, wechsel, bestaetigt, monkeypatch):
    from panda_sync.netz.antwort import Antwort
    from hilfen.policy_faelle import YT_LINK

    a = Ablage(tmp_path, netz.register, netz.log)
    ziel = tmp_path / "data/youtube.mp4"
    old = (
        "https://rr1---sn-test.googlevideo.com/videoplayback?itag=137&id=representation-one&sig=synthetic-signature-one"
    )
    new = (
        old.replace("representation-one", "representation-two").replace("signature-one", "signature-two")
        if wechsel
        else old
    )
    call = netz.kontext.starte_ytdlp(YT_LINK, 1)
    netz.kontext.merke_link(old, Herkunft("Y2", aufruf=call.id, video=call.video))

    def medien(req):
        return range_route((b"b" if "representation-two" in req.pfad else b"a") * 10000)(req)

    netz.server.routen[("GET", "rr1---sn-test.googlevideo.com", "/videoplayback")] = medien
    loader = Lader(netz.client, a, State())
    ds, versionen, _ = loader.lade_youtube(
        [{"url": old, "format_id": "137", "filesize": 10000}], 1, ziel, "youtube/" + call.video
    )
    if bestaetigt:
        a.schreibe(ziel, b"kodiert")
        loader.trage_ein(ds[0], ziel, kodiert=True, spuren=versionen)
    netz.kontext.beende_ytdlp(call)
    call = netz.kontext.starte_ytdlp(YT_LINK, 1)
    netz.kontext.merke_link(new, Herkunft("Y2", aufruf=call.id, video=call.video))
    if not wechsel:

        def verboten(self, *args, **kwargs):
            raise AssertionError("Gleiche Ressource erneut geladen")

        monkeypatch.setattr(Antwort, "strom", verboten)
    loader = Lader(netz.client, a, lade(a))
    ds, versionen, gleich = loader.lade_youtube(
        [{"url": new, "format_id": "137", "filesize": 10000}], 1, ziel, "youtube/" + call.video
    )
    assert gleich == (bestaetigt and not wechsel)
    if not gleich:
        assert ds[0].teil.read_bytes() == (b"b" if wechsel else b"a") * 10000
    roh = (tmp_path / "state/state.json").read_text()
    for verboten in ("representation-one", "representation-two", "synthetic-signature", "videoplayback?"):
        assert verboten not in roh
    netz.kontext.beende_ytdlp(call)


def test_bestehender_adapter_state_schuetzt_auch_nicht_festgelegten_namen(netz, tmp_path):
    from dataclasses import asdict
    from panda_sync.ablage.state import DateiEintrag, speichere
    from panda_sync.medien.download import sha256

    a = Ablage(tmp_path, netz.register, netz.log)
    ziel = tmp_path / "data/kurs/adapter-export.txt"
    a.schreibe(ziel, b"metadaten")
    alt = DateiEintrag("panda/adapter/101", None, 9, None, sha256(ziel), str(ziel.relative_to(tmp_path)))
    speichere(a, State(dateien=[alt]))
    env = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    url = P + "/pluginfile.php/55/mod_resource/content/0/adapter-export.txt"
    bind(netz, url, b"download")
    r = verarbeite([MedienLink(Art.DATEI, url, 1, ziel.parent)], env)
    assert r.vollstaendig and ziel not in r.dateien and ziel.read_bytes() == b"metadaten"
    assert asdict(next(e for e in lade(a).dateien if e.lokaler_pfad == alt.lokaler_pfad)) == asdict(alt)


@pytest.mark.parametrize("klassifikation", ["art", "mime"])
@pytest.mark.parametrize("fehlversuch", [False, True])
def test_unveraenderte_rohe_mp4_wird_bei_video_klassifikation_kodiert(
    netz, tmp_path, clips, monkeypatch, klassifikation, fehlversuch
):
    from panda_sync.netz.antwort import Antwort
    from panda_sync.medien.mp4info import untersuche
    from panda_sync.medien import sync

    a = Ablage(tmp_path, netz.register, netz.log)
    env = Umgebung(netz.client, netz.kontext, a, netz.log, netz.register, False)
    url = P + "/pluginfile.php/55/mod_resource/content/0/lecture.mp4"
    original = clips["aac"].read_bytes()
    bind(netz, url, original)
    link = MedienLink(Art.DATEI, url, 1, tmp_path / "data/kurs")
    first = verarbeite([link], env)
    target = tmp_path / "data/kurs/lecture.mp4"
    assert first.vollstaendig and first.dateien == {target} and target.read_bytes() == original
    assert not lade(a).dateien[0].kodiert and not untersuche(target).faststart
    if klassifikation == "art":
        link = replace(link, art=Art.VIDEO)
    else:
        bind(netz, url, original, **{"Content-Type": "video/mp4"})

    def kein_body(self, *args, **kwargs):
        raise AssertionError("Unveränderte lokale Quelle erneut geladen")

    monkeypatch.setattr(Antwort, "strom", kein_body)
    second_env = replace(env)
    second = verarbeite([link], second_env)
    assert second.vollstaendig and not second.dateien
    assert target.read_bytes() == original and not lade(a).dateien[0].kodiert
    if fehlversuch:
        from panda_sync.ausgabe.fehler import Fehler
        from panda_sync.netz.unterprozess import FfmpegFehler

        original_kodiere = sync.kodiere

        def scheitert(*args, **kwargs):
            raise FfmpegFehler(Fehler.FFMPEG_FEHLER)

        monkeypatch.setattr(sync, "kodiere", scheitert)
        fehlgeschlagen = kodiere_ausstehende(second_env)[1]
        assert not fehlgeschlagen.vollstaendig and target.read_bytes() == original
        assert not lade(a).dateien[0].kodiert and lade(a).teile
        second_env = replace(env)
        wiederholt = verarbeite([link], second_env)
        assert wiederholt.vollstaendig and not wiederholt.dateien
        monkeypatch.setattr(sync, "kodiere", original_kodiere)
    encoded = kodiere_ausstehende(second_env)[1]
    assert encoded.vollstaendig and encoded.dateien == {target}
    assert lade(a).dateien[0].kodiert
    assert untersuche(target).faststart and b"crf=27.0" in target.read_bytes()
    assert b"subme=10" in target.read_bytes() and b"me=umh" in target.read_bytes()
    # Bereits korrekt kodiert: im nächsten Lauf weder Quellkopie noch Encoder starten.
    danach = target.read_bytes()

    def verboten(*args, **kwargs):
        raise AssertionError("Bereits kodiertes unverändertes Video erneut verarbeitet")

    monkeypatch.setattr(a, "schreibe_teil", verboten)
    monkeypatch.setattr(sync, "kodiere", verboten)
    third_env = replace(env)
    third = verarbeite([link], third_env)
    assert third.vollstaendig and third.dateien == {target}
    assert kodiere_ausstehende(third_env) == {} and target.read_bytes() == danach
