from upb_sync.media.youtube import extract
from upb_sync.media.job import MediaLink, Kind
from helpers.policy_cases import YT_LINK, VIDEO_A


from helpers.media_routes import youtube_replay


def test_real_extractor_synthetic_replay(net, tmp_path, clips):
    youtube_replay(net, clips)
    call = net.context.start_ytdlp(YT_LINK, 1)
    try:
        info, tracks = extract(MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path / "data"), net, call)
        assert info["id"] == VIDEO_A and len(tracks) == 2
        assert all(a.path.startswith(("/watch?", "/youtubei/v1/player")) for a in net.server.requests)
    except Exception as e:
        raise AssertionError(net.log_lines()) from e
    finally:
        net.context.stop_ytdlp(call)


import pytest


@pytest.mark.parametrize("variant", ["manifest", "live", "fremdhost", "consent", "sorry", "cookie", "id"])
def test_replay_variants_stay_incomplete_without_side_paths(net, tmp_path, clips, variant):
    from upb_sync.media import process
    from upb_sync_core.storage.state import load
    from upb_sync_core.storage.storage import Storage
    from upb_sync.sources.base import Environment

    def change(player):
        if variant in ("manifest", "cookie"):
            player["streamingData"]["adaptiveFormats"] = []
        if variant == "live":
            player["videoDetails"].update(isLive=True, isLiveContent=True)
        if variant == "id":
            player["videoDetails"]["videoId"] = "ZyXwVuTsRq9"
        if variant == "fremdhost":
            for s in player["streamingData"]["adaptiveFormats"]:
                s["url"] = s["url"].replace("rr1---sn-test.googlevideo.com", "evilgooglevideo.com")

    youtube_replay(net, clips, change=change, cookie=variant == "cookie")
    if variant in ("consent", "sorry"):
        destination = "https://consent.youtube.com/" if variant == "consent" else "https://www.google.com/sorry"
        net.server.route("GET", "www.youtube.com", "/watch", status=302, header={"Location": destination})
    if variant == "cookie":
        net.server.route("POST", "www.youtube.com", "/youtubei/v1/player", status=403, body=b"cookie required")
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)
    r = process([MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path / "data")], u)
    assert not r.complete
    if variant in ("manifest", "live"):
        assert r.error[0].value == "youtube_no_format"
    assert not r.files and not r.pending and load(u.storage).encoding_jobs == {}
    assert not (tmp_path / "data").exists()
    assert net.context.current_call is None
    assert all(a.host in ("www.youtube.com",) for a in net.server.requests)
    assert not any("manifest" in a.path for a in net.server.requests)
    assert all(not any("cookie" in k.lower() for k in a.header) for a in net.server.requests)


@pytest.mark.parametrize("host", ["evilgooglevideo.com", "rr1.googlevideo.com.evil.example", "i.ytimg.com"])
def test_foreign_media_hosts_also_on_productive_loader_delta0(net, tmp_path, host):
    from upb_sync_core.media.download import Loader
    from upb_sync_core.storage.storage import Storage
    from upb_sync_core.storage.state import State
    from upb_sync_core.net.context import Origin

    a = net.context.start_ytdlp(YT_LINK, 1)
    url = f"https://{host}/videoplayback?itag=18"
    net.context.remember_link(url, Origin("Y2", call=a.id, video=a.video))
    state_now = net.state_now()
    try:
        with pytest.raises(Exception):
            Loader(net.client, Storage(tmp_path, net.register, net.log), State()).load(url, 1, tmp_path / "data/x.mp4")
        assert net.state_now() == state_now
    finally:
        net.context.stop_ytdlp(a)


@pytest.mark.parametrize("heights,expected", [([720, 1080], 720), ([1080], 1080), ([2160], None)])
def test_format_choice_destination720_fallback1080(net, tmp_path, clips, heights, expected):
    import copy

    def change(player):
        v, sound = player["streamingData"]["adaptiveFormats"]
        variants = []
        for i, height in enumerate(heights):
            track = copy.deepcopy(v)
            track.update(
                itag=137 + i, height=height, width=height * 16 // 9, bitrate=height * 1000, qualityLabel=f"{height}p"
            )
            track["url"] = track["url"].replace("itag=137", f"itag={137 + i}")
            variants.append(track)
        player["streamingData"]["adaptiveFormats"] = variants + [sound]

    youtube_replay(net, clips, change=change)
    call = net.context.start_ytdlp(YT_LINK, 1)
    try:
        if expected is None:
            from upb_sync_core.media.download import MediaError

            with pytest.raises(MediaError) as e:
                extract(MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path / "data"), net, call)
            assert e.value.error.value == "youtube_no_format"
        else:
            _, tracks = extract(MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path / "data"), net, call)
            assert next(s["height"] for s in tracks if s.get("vcodec") != "none") == expected
    finally:
        net.context.stop_ytdlp(call)


def test_piece_requests_all_y3_with_origin_in_call(net, tmp_path, clips):
    """Plan Medien-zweistufig §10 (M23): head round and pieces run unchanged under Y3."""
    from upb_sync.media import process
    from upb_sync_core.storage.storage import Storage
    from upb_sync.sources.base import Environment

    youtube_replay(net, clips)
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)
    r = process([MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path / "data")], u)
    assert r.complete, r.error
    media = [a for a in net.server.requests if a.host.endswith("googlevideo.com")]
    assert [a.header["Range"].startswith("bytes=0-") for a in media] == [True] * 4
    assert sum(a.header["Range"] == "bytes=0-0" for a in media) == 2  # per track 1 + ⌈size / 10 MiB⌉
    sent = [z for z in net.log_lines() if z.get("host", "").endswith("googlevideo.com") and "duration_ms" in z]
    assert len(sent) == 4 and {z["rule"] for z in sent} == {"Y3"}
    assert not any(z.get("method") and z.get("error") for z in net.log_lines())
    assert net.context.current_call is None


def test_second_run_with_same_itag_clen_lmt_sends_no_y3(net, tmp_path, clips):
    """F10 (D152): a confirmed video with the same `itag`, `clen` and `lmt` is not fetched again."""
    from dataclasses import replace
    from upb_sync.media import process
    from upb_sync_core.storage.storage import Storage
    from upb_sync.sources.base import Environment
    from helpers.encoding_service import encode_jobs

    def with_lmt(player):
        for track in player["streamingData"]["adaptiveFormats"]:
            track["url"] += "&lmt=1730000000000000"

    youtube_replay(net, clips, change=with_lmt)
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path / "data")
    assert process([link], u).complete
    first = encode_jobs(u.storage)
    assert first.discarded == [] and len(first.files) == 1
    before = {p: p.read_bytes() for p in first.files}
    sent = len(net.server.requests)
    second = process([link], replace(u))
    assert second.complete and second.files == frozenset(first.files) and not second.pending
    assert not [a for a in net.server.requests[sent:] if a.host.endswith("googlevideo.com")]
    assert {p: p.read_bytes() for p in first.files} == before


@pytest.mark.parametrize("lmt", ["1730000000000000", "1730000000000001"])
def test_open_job_with_same_itag_clen_lmt_sends_no_y3(net, tmp_path, clips, lmt):
    """D530 with F10 (D152): an open job whose tracks have the same `itag`, `clen` and `lmt` is not fetched again,
    whether or not the encoder runs; another `lmt` is a change and loads the tracks."""
    from dataclasses import replace
    from upb_sync.media import process
    from upb_sync_core.storage.state import load
    from upb_sync_core.storage.storage import Storage
    from upb_sync.sources.base import Environment

    def with_lmt(stamp, signature):
        def change(player):
            for track in player["streamingData"]["adaptiveFormats"]:
                track["url"] += f"&lmt={stamp}&sig={signature}"  # the signature changes with every call
        return change

    youtube_replay(net, clips, change=with_lmt("1730000000000000", "first"))
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path / "data")
    first = process([link], u)
    assert first.complete and len(first.pending) == 1
    jobs, parts = load(u.storage).encoding_jobs, load(u.storage).parts
    youtube_replay(net, clips, change=with_lmt(lmt, "second"))
    sent = len(net.server.requests)
    second = process([link], replace(u))
    assert second.complete and second.pending == first.pending and not second.files
    y3 = [a for a in net.server.requests[sent:] if a.host.endswith("googlevideo.com")]
    if lmt == "1730000000000000":
        assert y3 == [] and load(u.storage).encoding_jobs == jobs and load(u.storage).parts == parts
    else:
        assert any(a.header["Range"] != "bytes=0-0" for a in y3)
