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
    from secret.test_channels import Scanner, _variants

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
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register, False)
    variants = set().union(*(_variants(s) for s in (key, token, cookie, panda_cookie)))
    with Scanner(tmp_path, variants) as scanner:
        r = process([MediaLink(Kind.VIMP, V1_URL, 1, tmp_path / "data/kurs", 106)], u)
        assert r.complete, r.error
        e = encode_jobs(u.storage)
        assert e.discarded == [] and len(e.dateien) == 1
    assert scanner.match == []
    requests = [a for a in net.server.requests if a.host == "videos.uni-paderborn.de"]
    assert [urlsplit(a.path).path for a in requests] == ["/media/embed", "/media/playercomm", urlsplit(v3).path]
    assert "Cookie" not in requests[0].header
    assert all(a.header["Cookie"] == f"ViMP={cookie}" for a in requests[1:])
    state = json.loads((tmp_path / "state/state.json").read_text())
    assert state["dateien"][0]["quellpfad"] == "vimp/m106"
    assert state["dateien"][0]["kodiert"] is True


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
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register, False)
    r = process([MediaLink(Kind.VIMP, V1_URL, 1, tmp_path / "data/kurs", 106)], u)
    assert not r.complete and len(deltas) == 1 and deltas[0][0] == deltas[0][1]
    assert not (tmp_path / "data").exists()
