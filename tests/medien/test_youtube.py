from panda_sync.medien.youtube import extrahiere
from panda_sync.medien.auftrag import MedienLink, Art
from hilfen.policy_faelle import YT_LINK, VIDEO_A


from hilfen.medien_routen import youtube_replay


def test_echter_extraktor_synthetischer_replay(netz, tmp_path, clips):
    youtube_replay(netz, clips)
    aufruf = netz.kontext.starte_ytdlp(YT_LINK, 1)
    try:
        info, spuren = extrahiere(MedienLink(Art.YOUTUBE, YT_LINK, 1, tmp_path / "data"), netz, aufruf)
        assert info["id"] == VIDEO_A and len(spuren) == 2
        assert all(a.pfad.startswith(("/watch?", "/youtubei/v1/player")) for a in netz.server.anfragen)
    except Exception as e:
        raise AssertionError(netz.logzeilen()) from e
    finally:
        netz.kontext.beende_ytdlp(aufruf)


import pytest


@pytest.mark.parametrize("variante", ["manifest", "live", "fremdhost", "consent", "sorry", "cookie", "id"])
def test_replay_varianten_bleiben_unvollstaendig_ohne_nebenwege(netz, tmp_path, clips, variante):
    from panda_sync.medien import verarbeite
    from panda_sync.ablage.state import lade
    from panda_sync.ablage.ablage import Ablage
    from panda_sync.quellen.basis import Umgebung

    def aendere(player):
        if variante in ("manifest", "cookie"):
            player["streamingData"]["adaptiveFormats"] = []
        if variante == "live":
            player["videoDetails"].update(isLive=True, isLiveContent=True)
        if variante == "id":
            player["videoDetails"]["videoId"] = "ZyXwVuTsRq9"
        if variante == "fremdhost":
            for s in player["streamingData"]["adaptiveFormats"]:
                s["url"] = s["url"].replace("rr1---sn-test.googlevideo.com", "evilgooglevideo.com")

    youtube_replay(netz, clips, aendere=aendere, cookie=variante == "cookie")
    if variante in ("consent", "sorry"):
        ziel = "https://consent.youtube.com/" if variante == "consent" else "https://www.google.com/sorry"
        netz.server.route("GET", "www.youtube.com", "/watch", status=302, header={"Location": ziel})
    if variante == "cookie":
        netz.server.route("POST", "www.youtube.com", "/youtubei/v1/player", status=403, body=b"cookie required")
    u = Umgebung(netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log), netz.log, netz.register, False)
    r = verarbeite([MedienLink(Art.YOUTUBE, YT_LINK, 1, tmp_path / "data")], u)
    assert not r.vollstaendig
    if variante in ("manifest", "live"):
        assert r.fehler[0].value == "youtube_kein_format"
    assert not r.dateien and not r.ausstehend and lade(u.ablage).kodierung == {}
    assert not (tmp_path / "data").exists()
    assert netz.kontext.aktueller_aufruf is None
    assert all(a.host in ("www.youtube.com",) for a in netz.server.anfragen)
    assert not any("manifest" in a.pfad for a in netz.server.anfragen)
    assert all(not any("cookie" in k.lower() for k in a.header) for a in netz.server.anfragen)


@pytest.mark.parametrize("host", ["evilgooglevideo.com", "rr1.googlevideo.com.evil.example", "i.ytimg.com"])
def test_fremde_medienhosts_auch_beim_produktiven_lader_delta0(netz, tmp_path, host):
    from panda_sync.medien.download import Lader
    from panda_sync.ablage.ablage import Ablage
    from panda_sync.ablage.state import State
    from panda_sync.netz.kontext import Herkunft

    a = netz.kontext.starte_ytdlp(YT_LINK, 1)
    url = f"https://{host}/videoplayback?itag=18"
    netz.kontext.merke_link(url, Herkunft("Y2", aufruf=a.id, video=a.video))
    stand = netz.stand()
    try:
        with pytest.raises(Exception):
            Lader(netz.client, Ablage(tmp_path, netz.register, netz.log), State()).lade(url, 1, tmp_path / "data/x.mp4")
        assert netz.stand() == stand
    finally:
        netz.kontext.beende_ytdlp(a)


@pytest.mark.parametrize("hoehen,erwartet", [([720, 1080], 720), ([1080], 1080), ([2160], None)])
def test_formatwahl_ziel720_fallback1080(netz, tmp_path, clips, hoehen, erwartet):
    import copy

    def aendere(player):
        v, ton = player["streamingData"]["adaptiveFormats"]
        varianten = []
        for i, hoehe in enumerate(hoehen):
            spur = copy.deepcopy(v)
            spur.update(
                itag=137 + i, height=hoehe, width=hoehe * 16 // 9, bitrate=hoehe * 1000, qualityLabel=f"{hoehe}p"
            )
            spur["url"] = spur["url"].replace("itag=137", f"itag={137 + i}")
            varianten.append(spur)
        player["streamingData"]["adaptiveFormats"] = varianten + [ton]

    youtube_replay(netz, clips, aendere=aendere)
    aufruf = netz.kontext.starte_ytdlp(YT_LINK, 1)
    try:
        if erwartet is None:
            from panda_sync.medien.download import MedienFehler

            with pytest.raises(MedienFehler) as e:
                extrahiere(MedienLink(Art.YOUTUBE, YT_LINK, 1, tmp_path / "data"), netz, aufruf)
            assert e.value.fehler.value == "youtube_kein_format"
        else:
            _, spuren = extrahiere(MedienLink(Art.YOUTUBE, YT_LINK, 1, tmp_path / "data"), netz, aufruf)
            assert next(s["height"] for s in spuren if s.get("vcodec") != "none") == erwartet
    finally:
        netz.kontext.beende_ytdlp(aufruf)


def test_stueckrequests_alle_y3_mit_herkunft_im_aufruf(netz, tmp_path, clips):
    """Plan Medien-zweistufig §10 (M23): Kopfrunde und Stücke laufen unverändert unter Y3."""
    from panda_sync.medien import verarbeite
    from panda_sync.ablage.ablage import Ablage
    from panda_sync.quellen.basis import Umgebung

    youtube_replay(netz, clips)
    u = Umgebung(netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log), netz.log, netz.register, False)
    r = verarbeite([MedienLink(Art.YOUTUBE, YT_LINK, 1, tmp_path / "data")], u)
    assert r.vollstaendig, r.fehler
    medien = [a for a in netz.server.anfragen if a.host.endswith("googlevideo.com")]
    assert [a.header["Range"].startswith("bytes=0-") for a in medien] == [True] * 4
    assert sum(a.header["Range"] == "bytes=0-0" for a in medien) == 2  # je Spur 1 + ⌈Größe / 10 MiB⌉
    gesendet = [z for z in netz.logzeilen() if z.get("host", "").endswith("googlevideo.com") and "dauer_ms" in z]
    assert len(gesendet) == 4 and {z["regel"] for z in gesendet} == {"Y3"}
    assert not any(z.get("methode") and z.get("fehler") for z in netz.logzeilen())
    assert netz.kontext.aktueller_aufruf is None
