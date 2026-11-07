import pytest
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import State, FileEntry
from upb_sync_core.media.download import Loader, MediaError
from upb_sync_core.net.context import Origin
from helpers.policy_cases import YT_LINK, VIDEO_A
from helpers.media_routes import range_route
from helpers.testserver import Route
from helpers.hash_oracle import hash_oracle  # noqa: F401  (DP2: digests written equal a fresh read)

pytestmark = pytest.mark.usefixtures("hash_oracle")

URL = "https://rr1---sn-test.googlevideo.com/videoplayback?itag=137"
PIECE = 10 * 1024 * 1024


@pytest.fixture
def case(net, tmp_path):
    call = net.context.start_ytdlp(YT_LINK, 1)
    net.context.remember_link(URL, Origin("Y2", call=call.id, video=VIDEO_A))
    a = Storage(tmp_path, net.register, net.log)
    yield Loader(net.client, a, State()), a, net
    net.context.stop_ytdlp(call)


def set(net, route):
    net.server.routes[("GET", "rr1---sn-test.googlevideo.com", "/videoplayback")] = route


def track(payload):
    return {"url": URL, "filesize": len(payload), "format_id": "137"}


def test_strong_ranges_complete(case):
    l, a, n = case
    payload = b"a" * (10 * 1024 * 1024) + b"b" * 100
    set(n, range_route(payload))
    ds, vs, equal = l.load_youtube([track(payload)], 1, a.root / "data/x.mp4", "youtube/" + VIDEO_A)
    assert not equal and ds[0].part.read_bytes() == payload
    assert [r.header["Range"] for r in n.server.requests] == ["bytes=0-0", "bytes=0-10485759", "bytes=10485760-10485859"]


def test_follow_up_head_keeps_identity_capitalization(case):
    l, a, n = case
    payload = b'x' * (10 * 1024 * 1024 + 1)
    normal = range_route(payload)

    def reply(req):
        r = normal(req)
        if req.header['Range'] != 'bytes=0-10485759':
            r.header['Content-Encoding'] = 'IDENTITY'
        return r

    set(n, reply)
    ds, _, _ = l.load_youtube([track(payload)], 1, a.root/'data/x.mp4', 'youtube/'+VIDEO_A)
    assert ds[0].part.read_bytes() == payload


@pytest.mark.parametrize("mode", ["etag", "start", "total", "200", "encoding"])
def test_follow_up_piece_must_version_and_exact_area_bind(case, mode):
    l, a, n = case
    payload = b"a" * (10 * 1024 * 1024) + b"b" * 100
    normal = range_route(payload)
    nr = 0

    def route(req):
        nonlocal nr
        nr += 1
        r = normal(req)
        if nr == 3:
            if mode == "etag":
                r.header["ETag"] = '"neu"'
            if mode == "start":
                r.header["Content-Range"] = "bytes 10485759-10485858/10485860"
            if mode == "total":
                r.header["Content-Range"] = "bytes 10485760-10485859/10485861"
            if mode == "200":
                return Route(200, r.header, r.body)
            if mode == "encoding":
                r.header["Content-Encoding"] = "gzip"
        return r

    set(n, route)
    with pytest.raises(MediaError) as e:
        l.load_youtube([track(payload)], 1, a.root / "data/x.mp4", "youtube/" + VIDEO_A)
    assert e.value.error.value == "youtube_version"
    assert e.value.step == {
        "etag": "youtube_validator", "start": "youtube_range", "total": "youtube_total_size",
        "200": "youtube_range_status", "encoding": "youtube_encoding",
    }[mode]
    assert e.value.__cause__ is None and e.value.__context__ is None
    assert not list((a.root / "state/parts").glob("*.part"))
    assert not (a.root / "data/x.mp4").exists()


# Plan Medien-zweistufig §10 (M20, M21): replaces the single-response fallback without a strong ETag.

def _open_counter(n, monkeypatch):
    """Counts how many Y3 responses are still open when a new one is sent."""
    replies, concurrent = [], []
    original = n.client.send

    def send(*args, **kw):
        concurrent.append(sum(not r.closed for r in replies))
        r = original(*args, **kw)
        replies.append(r)
        return r

    monkeypatch.setattr(n.client, "send", send)
    return concurrent


def test_head_round_per_track_a_byte_never_two_open_unchanged_without_body(case, monkeypatch):
    from upb_sync_core.media.download import sha256

    l, a, n = case
    url2 = URL.replace("137", "140")
    n.context.remember_link(url2, Origin("Y2", call=n.context.current_call.id, video=VIDEO_A))
    video, sound = b"v" * 300, b"t" * 200
    set(n, lambda req: range_route(video if "itag=137" in req.path else sound, etag=None)(req))
    concurrent = _open_counter(n, monkeypatch)
    tracks = [track(video), {"url": url2, "filesize": len(sound), "format_id": "140"}]
    destination = a.root / "data/x.mp4"
    ds, vs, equal = l.load_youtube(tracks, 1, destination, "youtube/" + VIDEO_A)
    assert not equal and [d.part.read_bytes() for d in ds] == [video, sound]
    assert [(r.path.split("itag=")[1], r.header["Range"]) for r in n.server.requests] == [
        ("137", "bytes=0-0"), ("140", "bytes=0-0"), ("137", "bytes=0-299"), ("140", "bytes=0-199")]
    assert all(r.header["Accept-Encoding"] == "identity" for r in n.server.requests)
    assert max(concurrent) == 0
    # Unchanged and destination intact: only the head round, no media body.
    a.write(destination, b"kodiert")
    l.state.files = [FileEntry("youtube/" + VIDEO_A, None, 300, None, sha256(destination), "data/x.mp4", True, vs)]
    before = len(n.server.requests)
    assert l.load_youtube(tracks, 1, destination, "youtube/" + VIDEO_A) == ([], vs, True)
    assert [r.header["Range"] for r in n.server.requests[before:]] == ["bytes=0-0", "bytes=0-0"]


def test_without_etag_complete_in_one_plus_piece_count_requests(case):
    l, a, n = case
    payload = b"a" * PIECE + b"b" * PIECE + b"c" * 5
    set(n, range_route(payload, etag=None))
    ds, vs, _ = l.load_youtube([track(payload)], 1, a.root / "data/x.mp4", "youtube/" + VIDEO_A)
    assert ds[0].part.read_bytes() == payload and vs[0]["etag"] is None
    assert [r.header["Range"] for r in n.server.requests] == [
        "bytes=0-0", "bytes=0-10485759", "bytes=10485760-20971519", "bytes=20971520-20971524"]


def test_server_caps_replies_over_10_mib_anyway_complete(case):
    import re

    l, a, n = case
    payload = bytes(range(256)) * (PIECE // 256) + b"rest" * 1000
    normal = range_route(payload, etag=None)

    def caps(req):
        r = normal(req)
        m = re.fullmatch(r"bytes=([0-9]+)-([0-9]*)", req.header.get("Range", ""))
        if m is None or not m[2] or int(m[2]) - int(m[1]) + 1 > PIECE:
            r.abort_after = PIECE // 2  # observed capping of long single responses
        return r

    set(n, caps)
    ds, _, _ = l.load_youtube([track(payload)], 1, a.root / "data/x.mp4", "youtube/" + VIDEO_A)
    assert ds[0].part.read_bytes() == payload


@pytest.mark.parametrize("fraction,step", [
    ("total", "youtube_total_size"), ("bereich", "youtube_range"), ("etag", "youtube_validator"),
    ("last_modified", "youtube_validator"), ("encoding", "youtube_encoding"), ("200", "youtube_range_status"),
    ("416", "youtube_next_status"), ("ohne_content_range", "youtube_range"),
])
def test_deviating_piece_discards_track_without_mix(case, fraction, step):
    l, a, n = case
    old, new = b"a" * (PIECE + 100), b"b" * (PIECE + 100)
    first, second = range_route(old, etag=None), range_route(new, etag=None)
    nr = 0

    def route(req):
        nonlocal nr
        nr += 1
        r = (first if nr < 3 else second)(req)
        if nr == 3:
            if fraction == "total":
                r.header["Content-Range"] = f"bytes {PIECE}-{PIECE + 99}/{PIECE + 101}"
            if fraction == "bereich":
                r.header["Content-Range"] = f"bytes {PIECE - 1}-{PIECE + 98}/{PIECE + 100}"
            if fraction == "etag":
                r.header["ETag"] = '"neu"'
            if fraction == "last_modified":
                r.header["Last-Modified"] = "Tue, 27 Oct 2026 12:00:00 GMT"
            if fraction == "encoding":
                r.header["Content-Encoding"] = "gzip"
            if fraction == "200":
                return Route(200, {k: v for k, v in r.header.items() if k != "Content-Range"}, new)
            if fraction == "416":
                return Route(416, {"Content-Range": f"bytes */{PIECE + 100}"}, b"")
            if fraction == "ohne_content_range":
                del r.header["Content-Range"]
        return r

    set(n, route)
    destination = a.root / "data/x.mp4"
    a.write(destination, b"alter bestand")
    with pytest.raises(MediaError) as e:
        l.load_youtube([track(old)], 1, destination, "youtube/" + VIDEO_A)
    assert e.value.error.value == "youtube_version" and e.value.step == step
    assert e.value.__cause__ is None and e.value.__context__ is None
    assert not list((a.root / "state").rglob("*.part")) and not l.state.parts
    assert destination.read_bytes() == b"alter bestand" and nr == 3


@pytest.mark.parametrize("fraction", ["200", "ohne_content_range"])
def test_head_without_range_is_no_fallback(case, fraction):
    l, a, n = case
    payload = b"x" * 1000
    normal = range_route(payload, etag=None)

    def route(req):
        r = normal(req)
        if fraction == "200":
            return Route(200, {k: v for k, v in r.header.items() if k != "Content-Range"}, payload)
        del r.header["Content-Range"]
        return r

    set(n, route)
    with pytest.raises(MediaError) as e:
        l.load_youtube([track(payload)], 1, a.root / "data/x.mp4", "youtube/" + VIDEO_A)
    assert e.value.step == {"200": "youtube_range_status", "ohne_content_range": "youtube_range"}[fraction]
    assert len(n.server.requests) == 1 and not list((a.root / "state").rglob("*.part"))


def test_opposing_track_sizes_and_etag_change_detected(case):
    from upb_sync_core.media.download import sha256

    l, a, n = case
    destination = a.root / "data/x.mp4"
    a.write(destination, b"kodiert")
    l.state.files = [
        FileEntry(
            "youtube/" + VIDEO_A,
            '"alt"',
            100000,
            "Mon, 26 Oct 2026 12:00:00 GMT",
            sha256(destination),
            "data/x.mp4",
            True,
            [
                {
                    "format_id": "137",
                    "size": 100000,
                    "etag": '"alt"',
                    "last_modified": "Mon, 26 Oct 2026 12:00:00 GMT",
                }
            ],
        )
    ]
    payload = b"a" * 100000
    set(n, range_route(payload, etag='"neu"'))
    ds, _, equal = l.load_youtube([track(payload)], 1, destination, "youtube/" + VIDEO_A)
    assert not equal and ds


@pytest.mark.parametrize("mode", ["kopf", "stueck"])
def test_first_track_must_match_filesize(case, mode):
    l, a, n = case
    payload = b"a" * 10000
    normal = range_route(payload, etag=None)

    def false(req):
        r = normal(req)
        if mode == "kopf" and req.header["Range"] == "bytes=0-0":
            r.header["Content-Range"] = "bytes 0-0/10001"
        if mode == "stueck" and req.header["Range"] != "bytes=0-0":
            r.header["Content-Range"] = "bytes 0-9999/10001"
        return r

    set(n, false)
    with pytest.raises(MediaError) as e:
        l.load_youtube([track(payload)], 1, a.root / "data/x.mp4", "youtube/" + VIDEO_A)
    assert e.value.error.value == "youtube_version"
    assert e.value.step == "youtube_total_size"
    assert not (a.root / "data/x.mp4").exists()


@pytest.mark.parametrize(('mode', 'step'), [
    ('status', 'youtube_first_status'), ('encoding', 'youtube_encoding'),
    ('range_status', 'youtube_range_status'), ('range', 'youtube_range'),
    ('range_kopf', 'youtube_first_head'), ('folge_status', 'youtube_next_status'),
])
def test_version_diagnosis_shows_first_check_limit(case, mode, step):
    l, a, n = case
    payload = b'safe bytes'
    normal = range_route(payload, etag=None if mode == 'folge_status' else '"v1"')

    def false(req):
        r = normal(req)
        if mode == 'status' or (mode == 'folge_status' and req.header['Range'] != 'bytes=0-0'):
            r.status = 503
        if mode == 'range_status':
            r.status = 200
        if mode == 'encoding':
            r.header['Content-Encoding'] = 'synthetic-private-encoding'
        if mode == 'range':
            r.header['Content-Range'] = 'bytes 1-1/10'
            r.body = payload[1:2]
        if mode == 'range_kopf':
            r.header['Content-Range'] = 'synthetic-private-header-text'
        return r

    set(n, false)
    with pytest.raises(MediaError) as info:
        l.load_youtube([track(payload)], 1, a.root/'data/x.mp4', 'youtube/'+VIDEO_A)
    assert info.value.error.value == 'youtube_version'
    assert info.value.step == step
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert 'synthetic-private' not in str(n.log_lines()) + n.log._stderr.getvalue() + repr(info.value.args)
    assert len(n.server.requests) == (2 if mode == 'folge_status' else 1)


@pytest.mark.parametrize(('length', 'step'), [(9, 'youtube_body_too_short'), (11, 'youtube_body_too_long')])
def test_version_diagnosis_distinguishes_transferred_byte_count(case, monkeypatch, length, step):
    import httpx

    l, a, n = case
    nr = 0

    def reply(_):
        nonlocal nr
        nr += 1
        if nr == 1:  # head round correct
            return httpx.Response(206, headers={'ETag':'"v1"', 'Content-Range':'bytes 0-0/10'},
                                  stream=httpx.ByteStream(b'x'))
        # Strong validator and complete piece; body size deliberately wrong.
        return httpx.Response(206, headers={'ETag':'"v1"', 'Content-Range':'bytes 0-9/10'},
                              stream=httpx.ByteStream(b'x'*length))

    monkeypatch.setattr(n.client._transport, 'send', reply)
    with pytest.raises(MediaError) as info:
        l.load_youtube([track(b'x'*10)], 1, a.root/'data/x.mp4', 'youtube/'+VIDEO_A)
    assert info.value.error.value == 'youtube_version'
    assert info.value.step == step
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert nr == 2 and not list((a.root/'state/parts').glob('*.part'))


def test_opposing_sizes_per_track_instead_of_sum(case):
    from upb_sync_core.media.download import sha256

    l, a, n = case
    destination = a.root / "data/x.mp4"
    a.write(destination, b"kodiert")
    lm = "Mon, 26 Oct 2026 12:00:00 GMT"
    old = [
        {"format_id": "137", "size": 10000, "etag": '"v1"', "last_modified": lm},
        {"format_id": "140", "size": 10000, "etag": '"v1"', "last_modified": lm},
    ]
    l.state.files = [FileEntry("youtube/" + VIDEO_A, '"v1"', 10000, lm, sha256(destination), "data/x.mp4", True, old)]
    tracks = [
        {"url": URL, "filesize": 11024, "format_id": "137"},
        {"url": URL.replace("137", "140"), "filesize": 8976, "format_id": "140"},
    ]
    call = n.context.current_call
    n.context.remember_link(tracks[1]["url"], Origin("Y2", call=call.id, video=VIDEO_A))

    def reply(req):
        return range_route(b"a" * (11024 if "itag=137" in req.path else 8976))(req)

    set(n, reply)
    ds, vs, equal = l.load_youtube(tracks, 1, destination, "youtube/" + VIDEO_A)
    assert not equal and len(ds) == 2
    assert sum(s["size"] for s in vs) == sum(s["size"] for s in old)
    assert [s["size"] for s in vs] != [s["size"] for s in old]


def test_y3_after_ended_call_loader_delta0(case):
    l, a, n = case
    payload = b"a" * 100
    n.context.stop_ytdlp(n.context.current_call)
    state_now = n.state_now()
    with pytest.raises(Exception):
        l.load_youtube([track(payload)], 1, a.root / "data/x.mp4", "youtube/" + VIDEO_A)
    assert n.state_now() == state_now


@pytest.mark.parametrize(
    "etag,expected",
    [
        ('"abc"', True),
        ('""', True),
        ('W/"abc"', False),
        ('"a", "b"', False),
        ('"mit leerzeichen"', False),
        ("unquoted", False),
    ],
)
def test_strong_etag_needs_valid_opaque_tag_syntax(etag, expected):
    from upb_sync_core.media.download import strong

    assert strong(etag) == expected


# F10 (D152): unchanged `itag`, `clen` and `lmt` of the signed URL and an intact target → no Y3 request.

def _signed(itag, size, *, lmt="1730000000000000", sig="sigone"):
    query = f"expire=1&itag={itag}" + (f"&clen={size}" if size is not None else "") + (f"&lmt={lmt}" if lmt else "")
    return f"https://rr1---sn-test.googlevideo.com/videoplayback?{query}&sig={sig}"


def _first_run(l, a, n, *, lmt="1730000000000000", count=2):
    from upb_sync_core.media.download import sha256

    video, sound = b"v" * 300, b"t" * 200
    set(n, lambda req: range_route(video if "itag=137" in req.path else sound, etag=None)(req))
    tracks = [{"url": _signed(137, 300, lmt=lmt), "filesize": 300, "format_id": "137"},
              {"url": _signed(140, 200, lmt=lmt), "filesize": 200, "format_id": "140"}][:count]
    for t in tracks:
        n.context.remember_link(t["url"], Origin("Y2", call=n.context.current_call.id, video=VIDEO_A))
    destination = a.root / "data/x.mp4"
    _, vs, _ = l.load_youtube(tracks, 1, destination, "youtube/" + VIDEO_A)
    a.write(destination, b"kodiert")
    l.state.files = [FileEntry("youtube/" + VIDEO_A, None, 300, None, sha256(destination), "data/x.mp4", True, vs)]
    return tracks, vs, destination


def _next_call(n, tracks, **change):
    """A later yt-dlp call: new signature, the given URL values changed."""
    new = []
    for t in tracks:
        itag = int(t["format_id"])
        url = _signed(itag, change.get("clen", t["filesize"]), lmt=change.get("lmt", "1730000000000000"), sig="sigtwo")
        n.context.remember_link(url, Origin("Y2", call=n.context.current_call.id, video=VIDEO_A))
        new.append({**t, "url": url})
    return new


def test_same_itag_clen_lmt_skips_every_y3_request(case):
    l, a, n = case
    tracks, vs, destination = _first_run(l, a, n)
    assert all(len(v["content_key"]) == 64 for v in vs)
    assert not any("sig" in str(v.values()) or "1730000000000000" in str(v.values()) for v in vs)
    before = len(n.server.requests)
    assert l.load_youtube(_next_call(n, tracks), 1, destination, "youtube/" + VIDEO_A) == ([], vs, True)
    assert n.server.requests[before:] == []


@pytest.mark.parametrize("change", [{"lmt": "1730000000000001"}, {"lmt": None}, {"clen": None}, {"lmt": "17e3"}])
def test_changed_or_missing_url_values_load_as_before(case, change):
    l, a, n = case
    tracks, vs, destination = _first_run(l, a, n)
    before = len(n.server.requests)
    l.load_youtube(_next_call(n, tracks, **change), 1, destination, "youtube/" + VIDEO_A)
    assert [r.header["Range"] for r in n.server.requests[before:]][:2] == ["bytes=0-0", "bytes=0-0"]


def test_damaged_target_or_old_entry_without_key_load_as_before(case):
    l, a, n = case
    tracks, vs, destination = _first_run(l, a, n)
    a.write(destination, b"beschaedigt")
    before = len(n.server.requests)
    l.load_youtube(_next_call(n, tracks), 1, destination, "youtube/" + VIDEO_A)
    assert len(n.server.requests) > before
    tracks, vs, destination = _first_run(l, a, n)
    entry = l.state.files[0]
    entry.tracks = [{k: v for k, v in t.items() if k != "content_key"} for t in entry.tracks]
    before = len(n.server.requests)
    l.load_youtube(_next_call(n, tracks), 1, destination, "youtube/" + VIDEO_A)
    assert len(n.server.requests) > before


def _skip_lines(n):
    return [z for z in n.log_lines() if z.get("step") == "youtube_unchanged"]


@pytest.mark.parametrize("case_name", ["two_to_one", "one_to_two", "repeated_marker", "target_missing"])
def test_no_skip_on_track_count_repeated_marker_or_missing_target(case, case_name):
    """Code review follow-ups round 1, F2: these cases load as before (head round first)."""
    l, a, n = case
    tracks, vs, destination = _first_run(l, a, n, count=1 if case_name == "one_to_two" else 2)
    if case_name == "one_to_two":
        tracks = tracks + [{"url": _signed(140, 200), "filesize": 200, "format_id": "140"}]
    later = _next_call(n, tracks)
    if case_name == "two_to_one":
        later = later[:1]
    if case_name == "repeated_marker":
        later = [{**t, "url": t["url"] + "&lmt=1730000000000000"} for t in later]
        for t in later:
            n.context.remember_link(t["url"], Origin("Y2", call=n.context.current_call.id, video=VIDEO_A))
    if case_name == "target_missing":
        destination.unlink()
    before = len(n.server.requests)
    _, _, unchanged = l.load_youtube(later, 1, destination, "youtube/" + VIDEO_A)
    assert [r.header["Range"] for r in n.server.requests[before:]][:len(later)] == ["bytes=0-0"] * len(later)
    assert not unchanged and not _skip_lines(n)


def test_skip_logs_one_info_line_with_ids_only(case):
    """Code review follow-ups round 1, F3: a skip is observable, without URL or marker values."""
    l, a, n = case
    tracks, vs, destination = _first_run(l, a, n)
    assert not _skip_lines(n)
    l.load_youtube(_next_call(n, tracks), 1, destination, "youtube/" + VIDEO_A)
    lines = _skip_lines(n)
    assert len(lines) == 1
    assert {k: v for k, v in lines[0].items() if k not in ("time", "run")} == {
        "level": "info", "step": "youtube_unchanged", "ids": [1]}
