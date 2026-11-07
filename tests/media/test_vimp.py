import json
import secrets
from urllib.parse import urlsplit
import pytest
from upb_sync.media.vimp import prepare
from upb_sync.media.job import Kind, MediaLink
from helpers.policy_cases import V1_URL, V


def test_vimp_order_source_choice_and_secrets(net, tmp_path):
    key = secrets.token_hex(16)
    token = secrets.token_hex(16)
    v3 = f"{V}/getMedium/{key}.mp4?format&token={token}"
    v2 = f"/media/playercomm?action=mediaview&context=embeded&id=4711&token={token}"
    sources = [
        {"src": v3, "label": "720p", "selected": False},
        {"src": v3.replace(key, secrets.token_hex(16)), "label": "FHD", "selected": True},
    ]
    from pathlib import Path

    html = (
        (Path(__file__).parents[1] / "fixtures/vimp/embed.html")
        .read_text()
        .replace("__SOURCES__", json.dumps(sources))
        .replace("__PLAYERCOMM__", v2)
    )
    u = urlsplit(V1_URL)
    net.server.route("GET", u.hostname, u.path, body=html.encode())
    link = MediaLink(Kind.VIMP, V1_URL, 1, tmp_path / "data", 106)
    url, duration = prepare(link, net)
    assert url == v3 and duration == 3
    assert net.register.contains(key) and net.register.contains(token)
    assert [urlsplit(a.path).path for a in net.server.requests] == ["/media/embed", "/media/playercomm"]
    assert all("Cookie" not in a.header for a in net.server.requests)


def test_vimp_missing_structure(net, tmp_path):
    from upb_sync_core.media.download import MediaError

    with pytest.raises(MediaError):
        prepare(MediaLink(Kind.VIMP, V1_URL, 1, tmp_path / "data", 106), net)


def test_vimp_end_to_end_cookie_limits_and_state_without_key(net, tmp_path, clips):
    from upb_sync.media import process
    from helpers.encoding_service import encode_jobs
    from upb_sync.sources.base import Environment
    from upb_sync_core.storage.storage import Storage
    from helpers.media_routes import range_route
    from helpers.policy_cases import P
    from helpers.secret_scan import Scanner, _variants

    key = secrets.token_hex(16)
    token = secrets.token_hex(16)
    cookie = secrets.token_hex(16)
    panda_cookie = secrets.token_hex(16)
    v3 = f"{V}/getMedium/{key}.mp4?format&token={token}"
    sources = [{"src": v3, "label": "Default", "selected": True}]
    v2 = f"/media/playercomm?action=mediaview&context=embeded&id=4711&token={token}"
    from pathlib import Path

    html = (
        (Path(__file__).parents[1] / "fixtures/vimp/embed.html")
        .read_text()
        .replace("__SOURCES__", json.dumps(sources))
        .replace("__PLAYERCOMM__", v2)
    )
    net.server.route(
        "GET", "panda.uni-paderborn.de", "/login/index.php", header={"Set-Cookie": f"Moodle={panda_cookie}; Path=/"}
    )
    with net.client.send("GET", P + "/login/index.php"):
        pass
    net.server.route(
        "GET",
        "videos.uni-paderborn.de",
        "/media/embed",
        header={"Set-Cookie": f"ViMP={cookie}; Path=/"},
        body=html.encode(),
    )
    net.server.routes[("GET", "videos.uni-paderborn.de", urlsplit(v3).path)] = range_route(
        clips["aac"].read_bytes(), etag=None
    )
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)
    variants = set().union(*(_variants(s) for s in (key, token, cookie, panda_cookie)))
    with Scanner(tmp_path, variants) as scanner:
        r = process([MediaLink(Kind.VIMP, V1_URL, 1, tmp_path / "data/kurs", 106)], u)
        assert r.complete, r.error
        e = encode_jobs(u.storage)
        assert e.discarded == [] and len(e.files) == 1
    assert scanner.match == []
    requests = [a for a in net.server.requests if a.host == "videos.uni-paderborn.de"]
    assert [urlsplit(a.path).path for a in requests] == ["/media/embed", "/media/playercomm", urlsplit(v3).path]
    assert "Cookie" not in requests[0].header
    assert all(a.header["Cookie"] == f"ViMP={cookie}" for a in requests[1:])
    state = json.loads((tmp_path / "state/state.json").read_text())
    assert state["files"][0]["source_path"] == "vimp/m106"
    assert state["files"][0]["encoded"] is True


def test_v3_without_v1_origin_delta0(net, tmp_path):
    from upb_sync_core.media.download import Loader
    from upb_sync_core.storage.storage import Storage
    from upb_sync_core.storage.state import State

    url = V + "/getMedium/" + secrets.token_hex(16) + ".mp4?format&token=" + secrets.token_hex(16)
    state_now = net.state_now()
    with pytest.raises(Exception):
        Loader(net.client, Storage(tmp_path, net.register, net.log), State()).load(url, 1, tmp_path / "data/video.mp4")
    assert net.state_now() == state_now


def test_foreign_host_in_v1_src_is_from_productive_client_with_delta0_rejected(net, tmp_path, monkeypatch):
    from upb_sync.media import process
    from upb_sync.sources.base import Environment
    from upb_sync_core.storage.storage import Storage
    from upb_sync_core.net.client import PolicyRejected
    from pathlib import Path

    token = secrets.token_hex(16)
    url = "https://evil.example/getMedium/" + secrets.token_hex(16) + ".mp4?format&token=" + token
    sources = [{"src": url, "label": "720p", "selected": True}]
    v2 = f"/media/playercomm?action=mediaview&context=embeded&id=4711&token={token}"
    html = (
        (Path(__file__).parents[1] / "fixtures/vimp/embed.html")
        .read_text()
        .replace("__SOURCES__", json.dumps(sources))
        .replace("__PLAYERCOMM__", v2)
    )
    net.server.route("GET", "videos.uni-paderborn.de", "/media/embed", body=html.encode())
    original = net.client.send
    deltas = []

    def observe(method, destination, **kw):
        if destination == url:
            before = net.state_now()
            try:
                return original(method, destination, **kw)
            except PolicyRejected:
                deltas.append((before, net.state_now()))
                raise
        return original(method, destination, **kw)

    monkeypatch.setattr(net.client, "send", observe)
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)
    r = process([MediaLink(Kind.VIMP, V1_URL, 1, tmp_path / "data/kurs", 106)], u)
    assert not r.complete and len(deltas) == 1 and deltas[0][0] == deltas[0][1]
    assert not (tmp_path / "data").exists()


# Plan moodle-coverage §6.1 (D237; MC19–MC23): ViMP videos from texts, source ID from the key.

def _digest(key):
    import hashlib
    return 'vimp/k' + hashlib.sha256(b'vimp-key-v1\0' + key.encode()).hexdigest()[:16]


def _iframe(*keys, extra=''):
    query = '&amp;'.join(f'key={k}' for k in keys)
    return f'<iframe src="{V}/media/embed?{query}&amp;width=720{extra}"></iframe>'


@pytest.mark.parametrize('rule', ['P4', 'P5', 'P11'])
def test_vimp_in_a_text_gets_the_source_of_its_key_mc19_mc20(net, tmp_path, rule):
    from upb_sync.sources.panda.activities import media_links
    key, other = secrets.token_hex(16), secrets.token_hex(16)
    links = media_links(_iframe(key) + _iframe(other) + _iframe(key), net, rule=rule, course=1, dir=tmp_path / 'data',
                        cmid=None if rule == 'P4' else 107, owner='Woche 1')
    assert [(l.kind, l.source) for l in links] == [(Kind.VIMP, _digest(key)), (Kind.VIMP, _digest(other))]
    assert all(net.context.origins(l.url)[0].rule == rule for l in links)
    assert net.register.contains(key) and net.register.contains(other)
    assert all(key not in l.source and other not in l.source for l in links)


def test_vimp_activity_keeps_its_source_and_p12_never_mc20_mc21(net, tmp_path):
    from upb_sync.sources.panda.activities import media_links
    key = secrets.token_hex(16)
    (link,) = media_links(_iframe(key), net, rule='P5', course=1, dir=tmp_path, cmid=106, vimp_activity=True)
    assert link.source == 'vimp/m106'
    assert media_links(_iframe(secrets.token_hex(16)), net, rule='P12', course=1, dir=tmp_path, cmid=109) == ()


def test_vimp_without_exactly_one_key_skips_only_its_node_mc23(net, tmp_path):
    from upb_sync.sources.panda.activities import media_links
    from upb_sync.sources.panda.pages import PandaError
    from upb_sync.sources.panda.skips import Skips
    image = '<img src="https://panda.uni-paderborn.de/pluginfile.php/55/mod_label/intro/bild.png">'
    html = image + _iframe(secrets.token_hex(16), secrets.token_hex(16)) + _iframe()
    with pytest.raises(PandaError) as e:
        media_links(html, net, rule='P4', course=1, dir=tmp_path, cmid=101)
    assert e.value.error.value == 'vimp_structure'
    skips = Skips(net, 1)
    links = media_links(html, net, rule='P4', course=1, dir=tmp_path, cmid=101, skips=skips)
    assert [l.kind for l in links] == [Kind.FILE]
    lines = [z for z in net.log_lines() if z.get('step') == 'element_skipped']
    assert [(z['comparison'], z['error'], z['ids']) for z in lines] == [('embedded_media', 'vimp_structure', [1, 101])] * 2
    assert skips.first.value == 'vimp_structure'


def test_vimp_link_to_a_page_is_no_medium_mc22(net, tmp_path):
    from upb_sync.sources.panda.activities import media_links
    html = f'<a href="{V}/video/Einfuehrung/{secrets.token_hex(16)}">Einführung</a>'
    assert media_links(html, net, rule='P4', course=1, dir=tmp_path) == ()


def test_two_vimp_videos_of_one_owner_get_a_counter_mc20(tmp_path):
    from upb_sync.media.sync import _video_names
    a, b = (MediaLink(Kind.VIMP, f'{V}/media/embed?key={k}', 1, tmp_path, 9900402, 'Organisatorisches',
                      source=_digest(k)) for k in ('aaaa1111', 'bbbb2222'))
    names = _video_names([a, b])
    assert sorted(names.values()) == ['Organisatorisches (2).mp4', 'Organisatorisches.mp4']
    assert set(names) == {(tmp_path, _digest('aaaa1111')), (tmp_path, _digest('bbbb2222'))}


def test_same_key_in_two_folders_one_source_two_files_without_secret_mc21(net, tmp_path, clips):
    from upb_sync.media import process
    from helpers.encoding_service import encode_jobs
    from upb_sync.sources.base import Environment
    from upb_sync.sources.panda.activities import media_links
    from upb_sync_core.storage.storage import Storage
    from helpers.media_routes import range_route
    from helpers.secret_scan import Scanner, _variants
    from pathlib import Path

    key, token = secrets.token_hex(16), secrets.token_hex(16)
    v3 = f"{V}/getMedium/{secrets.token_hex(16)}.mp4?format&token={token}"
    html = ((Path(__file__).parents[1] / "fixtures/vimp/embed.html").read_text()
            .replace("__SOURCES__", json.dumps([{"src": v3, "label": "Default", "selected": True}]))
            .replace("__PLAYERCOMM__", f"/media/playercomm?action=mediaview&context=embeded&id=4711&token={token}"))
    net.server.route("GET", "videos.uni-paderborn.de", "/media/embed", body=html.encode())
    net.server.routes[("GET", "videos.uni-paderborn.de", urlsplit(v3).path)] = range_route(
        clips["aac"].read_bytes(), etag=None)
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)
    section = media_links(_iframe(key), u, rule='P4', course=1, dir=tmp_path / 'data/kurs/01 Woche 1', owner='Woche 1')
    label = media_links(_iframe(key), u, rule='P4', course=1, dir=tmp_path / 'data/kurs/02 Woche 2', cmid=101,
                        owner='Woche 2')
    variants = set().union(*(_variants(s) for s in (key, token)))
    with Scanner(tmp_path, variants) as scanner:
        for run in range(2):
            r = process((*section, *label), u)
            assert r.complete, r.error
            encode_jobs(u.storage)
    assert scanner.match == []
    state = json.loads((tmp_path / "state/state.json").read_text())
    assert sorted((f["source_path"], f["local_path"]) for f in state["files"]) == [
        (_digest(key), 'data/kurs/01 Woche 1/Woche 1.mp4'), (_digest(key), 'data/kurs/02 Woche 2/Woche 2.mp4')]
