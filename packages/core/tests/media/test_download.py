import pytest
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import State
from upb_sync_core.media.download import Loader, MediaError
from upb_sync_core.net.context import Origin
from helpers.policy_cases import P7_URL
from helpers.hash_oracle import hash_oracle  # noqa: F401  (DP2: digests written equal a fresh read)

pytestmark = pytest.mark.usefixtures("hash_oracle")


@pytest.fixture
def loader(net, tmp_path):
    a = Storage(tmp_path, net.register, net.log)
    return Loader(net.client, a, State()), a


def route(net, **kw):
    from urllib.parse import urlsplit

    u = urlsplit(P7_URL)
    net.server.route("GET", u.hostname, u.path, **kw)


def test_head_unchanged_and_integrity(net, loader):
    l, a = loader
    destination = a.root / "data/x.pdf"
    route(net, header={"ETag": '"v1"'}, body=b"datei")
    r = l.load(P7_URL, 1, destination)
    l.confirm(r, destination)
    assert destination.read_bytes() == b"datei"
    r = l.load(P7_URL, 1, destination)
    assert r.unchanged
    destination.write_bytes(b"kaputt")
    r = l.load(P7_URL, 1, destination)
    assert not r.unchanged
    l.confirm(r, destination)
    assert destination.read_bytes() == b"datei"


@pytest.mark.parametrize(
    "status,header",
    [
        (500, {}),
        (303, {"Location": "/login/index.php"}),
        (200, {"Content-Type": "text/html"}),
        (200, {"Content-Encoding": "gzip"}),
    ],
)
def test_preservation(net, loader, status, header):
    l, a = loader
    destination = a.root / "data/x.pdf"
    a.write(destination, b"alt")
    route(net, status=status, header=header)
    with pytest.raises(MediaError):
        l.load(P7_URL, 1, destination)
    assert destination.read_bytes() == b"alt"


def test_without_origin_delta0(net, loader):
    l, a = loader
    state_now = net.state_now()
    with pytest.raises(Exception):
        l.load(P7_URL.replace("Blatt%201", "nicht_gemerkt"), 1, a.root / "data/x")
    assert state_now == net.state_now()


@pytest.mark.parametrize('case',['gleich','andere_quelle','anderes_ziel','validator','ambiguous',
                                 'symlink','secret_name','ungueltiger_schluessel'])
def test_moved_part_stays_unique_resource_bound_and_checked(net,loader,case):
    from urllib.parse import urlsplit
    from helpers.media_routes import range_route
    from upb_sync_core.storage.storage import PathInvalid, SecretInOutput
    from upb_sync_core.net.response import NetError

    l,a=loader
    old=a.root/'data/alt__1/x.pdf'
    destination=a.root/'data/neu__1/x.pdf'
    a.write(old,b'Alter Bestand')
    payload=b'a'*200000
    parts_order=urlsplit(P7_URL)
    route_key=('GET',parts_order.hostname,parts_order.path)
    net.server.routes[route_key]=range_route(payload,abort_after=100000)
    with pytest.raises(NetError):
        l.load(P7_URL,1,old)
    (key,)=l.state.parts
    part=a.root/'state/parts'/(key+'.part')
    inventory=part.read_bytes()
    assert len(inventory)==65536
    a.move(old.parent,destination.parent)
    l.state.parts[key]['target']=str(destination.relative_to(a.root))
    request=P7_URL
    new=payload
    if case=='andere_quelle':
        request=P7_URL.replace('Blatt%201','fremde_quelle')
        net.context.remember_link(request,Origin('P5',1))
        new=b'b'*200000
    if case=='anderes_ziel':
        l.state.parts[key]['target']='data/anderes__2/x.pdf'
    if case=='ambiguous':
        l.state.parts['f'*16]=dict(l.state.parts[key])
    if case=='symlink':
        extern=a.root.parent/(a.root.name+'-teil')
        extern.write_bytes(inventory)
        part.unlink()
        part.symlink_to(extern)
    if case=='secret_name':
        net.register.remember(key)
    if case=='ungueltiger_schluessel':
        l.state.parts={'../fremd':l.state.parts[key]}
    if case=='validator':
        new=b'b'*200000
    url=urlsplit(request)
    net.server.routes[('GET',url.hostname,url.path)]=range_route(new,etag='"v2"' if case=='validator' else '"v1"')
    before=net.state_now()
    if case in ('ambiguous','symlink','secret_name','ungueltiger_schluessel'):
        error={'ambiguous':MediaError,'symlink':PathInvalid,'secret_name':SecretInOutput,
               'ungueltiger_schluessel':PathInvalid}[case]
        with pytest.raises(error):
            l.load(request,1,destination)
        assert net.state_now()==before and destination.read_bytes()==b'Alter Bestand'
    else:
        r=l.load(request,1,destination)
        l.confirm(r,destination)
        assert destination.read_bytes()==new
        ranges=[x.header['Range'] for x in net.server.requests[before[1]:]]
        assert ranges==(['bytes=65536-','bytes=0-'] if case=='validator' else
                        ['bytes=65536-'] if case=='gleich' else ['bytes=0-'])
        if case in ('andere_quelle','anderes_ziel'):
            assert part.read_bytes()==inventory and key in l.state.parts
        else:
            assert not part.exists() and key not in l.state.parts


@pytest.mark.parametrize('case',['gleiche_quelle','andere_quelle','quellenwechsel_gleiches_ziel'])
def test_partial_fallback_preserves_moved_foreign_inventory(net,loader,case):
    from urllib.parse import urlsplit
    from helpers.media_routes import range_route
    from upb_sync_core.net.response import NetError

    l,a=loader
    old=a.root/'data/alt__1/x.pdf'
    destination=a.root/'data/neu__1/x.pdf'
    a.write(old,b'Alter Bestand')
    payload=b'a'*200000
    url=urlsplit(P7_URL)
    net.server.routes[('GET',url.hostname,url.path)]=range_route(payload,abort_after=100000)
    with pytest.raises(NetError):
        l.load(P7_URL,1,old)
    (key,)=l.state.parts
    part=a.root/'state/parts'/(key+'.part')
    inventory=part.read_bytes()
    assert len(inventory)==65536
    if case!='quellenwechsel_gleiches_ziel':
        a.move(old.parent,destination.parent)
        l.state.parts[key]['target']=str(destination.relative_to(a.root))
    before=dict(l.state.parts[key])
    request=P7_URL
    if case!='gleiche_quelle':
        request=P7_URL.replace('Blatt%201','andere_quelle')
        net.context.remember_link(request,Origin('P5',1))
        payload=b'b'*200000
    url=urlsplit(request)
    net.server.routes[('GET',url.hostname,url.path)]=range_route(payload)
    state_now=net.state_now()
    if case=='quellenwechsel_gleiches_ziel':
        r=l.load(request,1,old)
        l.confirm(r,old)
        assert old.read_bytes()==payload
        assert net.server.requests[-1].header['Range']=='bytes=0-'
        assert not part.exists() and key not in l.state.parts
    else:
        with pytest.raises(MediaError):
            l.load(request,1,old)
        assert net.state_now()==state_now
        assert part.read_bytes()==inventory and l.state.parts[key]==before
        assert destination.read_bytes()==b'Alter Bestand' and not old.exists()
        url=urlsplit(P7_URL)
        net.server.routes[('GET',url.hostname,url.path)]=range_route(b'a'*200000)
        r=l.load(P7_URL,1,destination)
        l.confirm(r,destination)
        assert destination.read_bytes()==b'a'*200000
        assert net.server.requests[-1].header['Range']=='bytes=65536-'
        assert not part.exists() and key not in l.state.parts


@pytest.mark.parametrize("etag", ['"v1"', None, 'W/"v1"'])
def test_abort_and_resumption(net, loader, etag):
    from helpers.media_routes import range_route
    from upb_sync_core.net.response import NetError
    from urllib.parse import urlsplit

    l, a = loader
    destination = a.root / "data/x.pdf"
    payload = b"a" * 200000
    u = urlsplit(P7_URL)
    key = ("GET", u.hostname, u.path)
    net.server.routes[key] = range_route(payload, etag=etag, abort_after=100000)
    with pytest.raises(NetError):
        l.load(P7_URL, 1, destination)
    parts = list((a.root / "state/parts").glob("*.part"))
    assert bool(parts) == (etag == '"v1"')
    if parts:
        assert parts[0].stat().st_size == 65536
    net.server.routes[key] = range_route(payload, etag=etag)
    r = l.load(P7_URL, 1, destination)
    l.confirm(r, destination)
    assert destination.read_bytes() == payload
    assert net.server.requests[-1].header["Range"] == ("bytes=65536-" if etag == '"v1"' else "bytes=0-")


@pytest.mark.parametrize("variant", ["etag", "start", "total", "416", "200", "weak", "kaputt"])
def test_resume_deviation_restart_without_mix(net, loader, variant):
    from helpers.media_routes import range_route
    from helpers.testserver import Route
    from upb_sync_core.net.response import NetError
    from urllib.parse import urlsplit

    l, a = loader
    destination = a.root / "data/x.pdf"
    payload = b"a" * 200000
    u = urlsplit(P7_URL)
    key = ("GET", u.hostname, u.path)
    net.server.routes[key] = range_route(payload, abort_after=100000)
    with pytest.raises(NetError):
        l.load(P7_URL, 1, destination)
    new = b"b" * 200000
    normal = range_route(new)
    count = 0

    def false(req):
        nonlocal count
        count += 1
        if count > 1:
            return normal(req)
        r = normal(req)
        if variant == "etag":
            r.header["ETag"] = '"v2"'
        if variant == "weak":
            r.header["ETag"] = 'W/"v1"'
        if variant == "start":
            r.header["Content-Range"] = "bytes 65535-199998/200000"
        if variant == "total":
            r.header["Content-Range"] = "bytes 65536-199999/200001"
        if variant == "kaputt":
            r.header["Content-Range"] = "nonsense"
        if variant == "416":
            return Route(416, {}, b"")
        if variant == "200":
            return Route(200, {"ETag": '"v2"'}, new)
        return r

    net.server.routes[key] = false
    r = l.load(P7_URL, 1, destination)
    l.confirm(r, destination)
    assert destination.read_bytes() == new
    assert count == (1 if variant == "200" else 2)


@pytest.mark.parametrize(
    "head_a,head_b,unchanged",
    [
        ({"ETag": '"a"'}, {"ETag": '"a"'}, True),
        ({"ETag": '"a"'}, {"ETag": '"b"'}, False),
        ({"Last-Modified": "Mon, 26 Oct 2026 12:00:00 GMT"}, {"Last-Modified": "Mon, 26 Oct 2026 12:00:00 GMT"}, True),
        ({}, {}, False),
        ({"ETag": 'W/"a"'}, {"ETag": 'W/"a"'}, False),
    ],
)
def test_version_validators(net, loader, head_a, head_b, unchanged):
    l, a = loader
    destination = a.root / "data/x.pdf"
    route(net, header=head_a, body=b"abc")
    r = l.load(P7_URL, 1, destination)
    l.confirm(r, destination)
    route(net, header=head_b, body=b"abc")
    r = l.load(P7_URL, 1, destination)
    assert r.unchanged == unchanged


@pytest.mark.parametrize("kind", ["subsources", "teaching", "feedback"])
def test_policy_prohibitions_in_loader_delta0(net, loader, kind):
    from helpers.policy_cases import P7_URL_FEEDBACK, P7_URL_COURSE2

    l, a = loader
    url = {"subsources": P7_URL.replace("Blatt%201", "unknown"), "teaching": P7_URL_COURSE2, "feedback": P7_URL_FEEDBACK}[
        kind
    ]
    course = 2 if kind == "teaching" else 1
    if kind == "feedback":
        net.context.remember_link(url, Origin("P5", 1))
    state_now = net.state_now()
    with pytest.raises(Exception):
        l.load(url, course, a.root / "data/x.pdf")
    assert net.state_now() == state_now


def test_secret_in_metadata_before_replace_checked(net, loader):
    from upb_sync_core.storage.storage import SecretInOutput

    l, a = loader
    destination = a.root / "data/x.pdf"
    a.write(destination, b"alt")
    secret = "syntheticmetadatasecret"
    net.register.remember(secret)
    route(net, header={"ETag": '"' + secret + '"'}, body=b"neu")
    with pytest.raises(SecretInOutput):
        r = l.load(P7_URL, 1, destination)
        l.confirm(r, destination)
    assert destination.read_bytes() == b"alt"


def test_content_disposition_is_no_name_channel(net, loader):
    l, a = loader
    secret = "syntheticfilename-secret"
    net.register.remember(secret)
    route(net, header={"Content-Disposition": f'attachment; filename="{secret}.pdf"'}, body=b"datei")
    destination = a.root / "data/x.pdf"
    r = l.load(P7_URL, 1, destination)
    l.confirm(r, destination)
    assert destination.read_bytes() == b"datei"
    assert not any(secret in str(p) for p in a.root.rglob("*"))


def test_chunked_without_length_and_without_validator(net, loader, monkeypatch):
    import os

    l, a = loader
    destination = a.root / "data/x.pdf"
    payload = b"a" * 131073
    route(net, body=payload, chunked=True)
    r = l.load(P7_URL, 1, destination)
    assert r.version["size"] is None
    l.confirm(r, destination)
    assert destination.read_bytes() == payload
    replaces = []
    original = os.replace

    def remember(source, destination_):
        if destination_ == destination:
            replaces.append(destination_)
        return original(source, destination_)

    monkeypatch.setattr(os, "replace", remember)
    r = l.load(P7_URL, 1, destination)
    assert not r.unchanged
    l.confirm(r, destination)
    assert replaces == []


def test_validator_applies_only_for_same_source_path(net, loader):
    from upb_sync_core.net.context import Origin
    from urllib.parse import urlsplit

    l, a = loader
    destination = a.root / "data/x.pdf"
    route(net, header={"ETag": '"v1"'}, body=b"alt")
    r = l.load(P7_URL, 1, destination)
    l.confirm(r, destination)
    other = P7_URL.replace("Blatt%201", "andere")
    net.context.remember_link(other, Origin("P5", 1))
    from helpers.media_routes import range_route

    u = urlsplit(other)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"neu")
    r = l.load(other, 1, destination)
    assert not r.unchanged
    l.confirm(r, destination)
    assert destination.read_bytes() == b"neu"


def test_timeout_and_too_short_range_preserve_old_file(net, loader, monkeypatch):
    from upb_sync_core.net.response import NetError

    l, a = loader
    destination = a.root / "data/x.pdf"
    a.write(destination, b"alt")
    route(net, delay=0.1, body=b"neu")
    original = net.client.send

    def short(*args, **kw):
        return original(*args, **kw, timeout=0.01)

    monkeypatch.setattr(net.client, "send", short)
    with pytest.raises(NetError):
        l.load(P7_URL, 1, destination)
    assert destination.read_bytes() == b"alt"
    monkeypatch.setattr(net.client, "send", original)
    route(net, status=206, header={"ETag": '"v1"', "Content-Range": "bytes 0-99/200"}, body=b"a" * 100)
    with pytest.raises(MediaError) as e:
        l.load(P7_URL, 1, destination)
    assert e.value.error.value == "download_incomplete" and destination.read_bytes() == b"alt"


def test_secret_in_state_source_path_is_before_os_replace_rejected(net, loader):
    from upb_sync_core.storage.storage import SecretInOutput

    l, a = loader
    destination = a.root / "data/x.pdf"
    a.write(destination, b"alt")
    secret = "synthetic-source-secret"
    net.register.remember(secret)
    route(net, body=b"neu")
    from upb_sync_core.storage.state import State, save

    save(a, State(courses={"1": {"semester": "WS2026-27"}}))
    state_path = a.root / "state/state.json"
    state_before = state_path.read_bytes()
    with pytest.raises(SecretInOutput):
        r = l.load(P7_URL, 1, destination, source_path="vimp/" + secret)
        l.confirm(r, destination)
    assert destination.read_bytes() == b"alt"
    assert state_path.read_bytes() == state_before
    assert not list(a.root.rglob(".tmp-*"))


# Plan ops-diagnostics OD11 (D66, D74): `download_reply` always carries a fixed cause class.

@pytest.mark.parametrize("status,header,klass", [
    (303, {"Location": "/login/index.php"}, "login_redirect"),
    (302, {"Location": "https://panda.uni-paderborn.de/login/index.php?testsession=1"}, "login_redirect"),
    (307, {"Location": "../../../../../login/"}, "login_redirect"),
    (301, {"Location": "/pluginfile.php/55/mod_resource/content/1/Blatt%201.pdf"}, "redirect"),
    (302, {"Location": "https://evil.example/login/index.php"}, "redirect"),
    (302, {"Location": "http://[broken/login/"}, "redirect"),
    (308, {}, "redirect"),
    (500, {}, "status"),
    (404, {"Content-Type": "text/html"}, "status"),
    (204, {}, "status"),
    (200, {"Content-Encoding": "gzip"}, "encoding"),
    (200, {"Content-Type": "text/html; charset=utf-8"}, "html_type"),
    (200, {"Content-Type": "application/xhtml+xml"}, "html_type"),
])
def test_download_reply_carries_the_cause_class(net, loader, status, header, klass):
    from upb_sync_core.output.errors import ErrorCode

    l, a = loader
    destination = a.root / "data/x.pdf"
    a.write(destination, b"alt")
    route(net, status=status, header=header)
    requests = len(net.server.requests)
    with pytest.raises(MediaError) as info:
        l.load(P7_URL, 1, destination)
    assert (info.value.error, info.value.comparison) == (ErrorCode.DOWNLOAD_REPLY, klass)
    assert len(net.server.requests) == requests + 1  # never followed
    assert destination.read_bytes() == b"alt"


def test_vimp_reply_not_from_v3_is_rule(tmp_path, net):
    """The only `rule` case: a ViMP media URL answered under another rule."""
    from contextlib import contextmanager
    from types import SimpleNamespace

    from upb_sync_core.output.errors import ErrorCode

    class Client:
        @contextmanager
        def send(self, *a, **kw):
            yield SimpleNamespace(rule="P7", status=200, head={}, close=lambda: None)

    a = Storage(tmp_path, net.register, net.log)
    url = "https://videos.uni-paderborn.de/getMedium/abc.mp4?format=mp4&token=t0k3n"
    with pytest.raises(MediaError) as info:
        Loader(Client(), a, State()).load(url, 1, a.root / "data/v/video.mp4", source_path="vimp/m106", resumption=False)
    assert (info.value.error, info.value.comparison) == (ErrorCode.DOWNLOAD_REPLY, "rule")


def test_every_download_reply_site_sets_a_cause_class():
    """OD11: an AST scan over the source; each `MediaError(ErrorCode.DOWNLOAD_REPLY, …)` names a fixed class."""
    import ast
    from helpers.paths import CORE, ENCODE_VIDEOS, SYNC

    classes = {"login_redirect", "redirect", "status", "encoding", "html_type", "moodle_page", "rule"}
    sites = []
    for file in (file for src in (CORE, SYNC, ENCODE_VIDEOS) for file in src.rglob("*.py")):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Attribute) and node.attr == "DOWNLOAD_REPLY"
                    and isinstance(node.value, ast.Name) and node.value.id == "ErrorCode"):
                sites.append(file.name)
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "MediaError" and node.args \
                    and getattr(node.args[0], "attr", None) == "DOWNLOAD_REPLY":
                (keyword,) = [k for k in node.keywords if k.arg == "comparison"]
                assert isinstance(keyword.value, ast.Constant) and keyword.value.value in classes, file.name
                sites.append("checked")
    assert sites.count("checked") >= 6
    assert sites.count("checked") == len(sites) - sites.count("checked")  # every use is a checked raise


# Plan ops-diagnostics OD14, OD15 (D67, D73): HTML from P7 only with an HTML extension, checked for Moodle pages.

def html_route(net, name, body=b"<html><body>Tutorial</body></html>", *, status=200, content_type="text/html",
               etag='"h1"', header=None):
    from urllib.parse import urlsplit
    from helpers.policy_cases import P

    url = P + f"/pluginfile.php/9600005/mod_folder/content/0/{name}"
    net.context.remember_link(url, Origin("P5", 1))
    head = {"Content-Type": content_type, **({"ETag": etag} if etag else {}), **(header or {})}
    net.server.route("GET", urlsplit(url).hostname, urlsplit(url).path, status=status, body=body, header=head)
    return url


def _no_parts(a, l):
    return not list((a.root / "state").rglob("*.part")) and l.state.parts == {}


@pytest.mark.parametrize("name,content_type", [
    ("index.html", "text/html; charset=utf-8"), ("seite.htm", "text/html"), ("seite.xhtml", "application/xhtml+xml"),
    ("INDEX.HTM", "text/html"), ("index.html", "application/octet-stream"),
])
def test_html_from_p7_is_kept_byte_identical_and_not_fetched_again(net, loader, name, content_type):
    l, a = loader
    body = b"<html><head><script>var system = {}; system.cfg = 1; M.cfgx = 2;</script></head><p>Tutorial</p></html>"
    url = html_route(net, name, body, content_type=content_type)
    destination = a.root / "data/ordner" / name
    r = l.load(url, 1, destination)
    l.confirm(r, destination)
    assert destination.read_bytes() == body
    assert [e.local_path for e in l.state.files] == [f"data/ordner/{name}"]
    again = l.load(url, 1, destination)
    assert again.unchanged and _no_parts(a, l)


MARKERS = [b"M.cfg = {wwwroot: 1}", b"M.cfg={}", b"m.CFG\t\n  = x", b'<input name="sesskey" value="x">',
           b'<input name="logintoken">', b'<body id="page-login-index">', b'<div data-rel="fatalerror">']


@pytest.mark.parametrize("marker", MARKERS)
@pytest.mark.parametrize("name,content_type", [("index.html", "text/html"), ("INDEX.HTM", "text/html"),
                                               ("seite.html", "application/octet-stream")])
def test_moodle_page_is_rejected_old_file_stays(net, loader, marker, name, content_type):
    from upb_sync_core.output.errors import ErrorCode

    l, a = loader
    destination = a.root / "data/ordner" / name
    a.write(destination, b"alt")
    url = html_route(net, name, b"<html>" + marker + b"</html>", content_type=content_type)
    with pytest.raises(MediaError) as info:
        l.load(url, 1, destination)
    assert (info.value.error, info.value.comparison) == (ErrorCode.DOWNLOAD_REPLY, "moodle_page")
    assert destination.read_bytes() == b"alt" and _no_parts(a, l)


@pytest.mark.parametrize("before,marker", [(65536 - 3, b"sesskey"), (65536 - 7, b"M.cfg" + b" " * 60 + b"="),
                                           (65536 - 1, b'data-rel="fatalerror"')])
def test_marker_across_a_chunk_boundary(net, loader, before, marker):
    l, a = loader
    destination = a.root / "data/ordner/index.html"
    url = html_route(net, "index.html", b"<" * before + marker + b">" * 100)
    with pytest.raises(MediaError) as info:
        l.load(url, 1, destination)
    assert info.value.comparison == "moodle_page" and _no_parts(a, l) and not destination.exists()


def test_whitespace_before_the_assignment_is_bounded(net, loader):
    l, a = loader
    destination = a.root / "data/ordner/index.html"
    url = html_route(net, "index.html", b"M.cfg" + b" " * 65 + b"= 1")
    r = l.load(url, 1, destination)
    l.confirm(r, destination)
    assert destination.read_bytes().startswith(b"M.cfg")


@pytest.mark.parametrize("name,content_type,klass", [
    ("x.pdf", "text/html", "html_type"), ("index.html.pdf", "text/html", "html_type"),
    ("index", "text/html", "html_type"), ("index.html", "text/html", "status"),
])
def test_html_only_with_html_extension_and_status_first(net, loader, name, content_type, klass):
    l, a = loader
    url = html_route(net, name, b'<div data-rel="fatalerror"></div>', content_type=content_type,
                     status=404 if klass == "status" else 200)
    with pytest.raises(MediaError) as info:
        l.load(url, 1, a.root / "data/ordner" / name)
    assert info.value.comparison == klass and _no_parts(a, l)


def test_login_redirect_for_an_html_file_is_not_followed(net, loader):
    l, a = loader
    url = html_route(net, "index.html", status=303, header={"Location": "/login/index.php"})
    requests = len(net.server.requests)
    with pytest.raises(MediaError) as info:
        l.load(url, 1, a.root / "data/ordner/index.html")
    assert info.value.comparison == "login_redirect" and len(net.server.requests) == requests + 1


def test_html_with_the_sesskey_of_the_run_is_secret_in_output(net, loader):
    from upb_sync_core.storage.storage import SecretInOutput

    l, a = loader
    sesskey = "SyntheticSessKey42"
    net.register.remember(sesskey)
    url = html_route(net, "index.html", b"<p>" + sesskey.encode() + b"</p>")
    with pytest.raises(SecretInOutput):
        l.load(url, 1, a.root / "data/ordner/index.html")
    assert not (a.root / "data/ordner/index.html").exists()


def test_html_from_v3_is_html_type(tmp_path, net):
    from contextlib import contextmanager
    from types import SimpleNamespace

    class Client:
        @contextmanager
        def send(self, *a, **kw):
            yield SimpleNamespace(rule="V3", status=200, head={"content-type": "text/html"}, close=lambda: None,
                                  url=a[1])

    a = Storage(tmp_path, net.register, net.log)
    url = "https://videos.uni-paderborn.de/getMedium/abc.mp4?format=mp4&token=t0k3n"
    with pytest.raises(MediaError) as info:
        Loader(Client(), a, State()).load(url, 1, a.root / "data/v/video.mp4", source_path="vimp/m106", resumption=False)
    assert info.value.comparison == "html_type"


def test_html_from_y3_is_rejected():
    """Y3 heads go through the same check without HTML (OD15)."""
    from types import SimpleNamespace
    from upb_sync_core.media.download import head

    reply = SimpleNamespace(rule="Y3", status=206, url="https://rr1---sn-test.googlevideo.com/videoplayback",
                            head={"content-type": "text/html", "content-range": "bytes 0-0/10"})
    with pytest.raises(MediaError) as info:
        head(reply)
    assert info.value.comparison == "html_type"


def test_complete_source_cache_with_a_marker_is_rejected(net, loader):
    import hashlib

    l, a = loader
    destination = a.root / "data/ordner/index.html"
    url = html_route(net, "index.html", b"<p>harmlos</p>", content_type="application/octet-stream")
    r = l.load(url, 1, destination)  # complete part, not confirmed: a source cache
    (key,) = l.state.parts
    part = a.root / "state/parts" / f"{key}.part"
    payload = b'<p data-rel="fatalerror">x</p>'
    part.write_bytes(payload)
    l.state.parts[key].update(sha256=hashlib.sha256(payload).hexdigest(), length=len(payload))
    with pytest.raises(MediaError) as info:
        l.load(url, 1, destination)
    assert info.value.comparison == "moodle_page" and _no_parts(a, l) and not destination.exists()
    assert r.part == part


# Code review round 1 (OD-R1): the lookbehind of `M.cfg =` keeps its context across a chunk boundary.

@pytest.mark.parametrize("offset", [65408, 65408 + 65536, 65536 - 1, 65536, 65408 - 1, 65408 + 1])
def test_system_cfg_at_a_window_start_is_no_moodle_page(tmp_path, offset):
    from upb_sync_core.media.download import moodle_page

    path = tmp_path / "index.html"
    path.write_bytes(b"<" * (offset - len(b"syste")) + b"system.cfg = 1;" + b">" * 70000)
    assert path.read_bytes().index(b"m.cfg") == offset
    assert moodle_page(path) is False
    path.write_bytes(b"<" * offset + b"M.cfg = 1;" + b">" * 70000)
    assert moodle_page(path) is True


def test_system_cfg_at_offset_65408_is_kept_through_the_loader(net, loader):
    l, a = loader
    body = b"<" * (65408 - 5) + b"system.cfg = 1;" + b">" * 70000
    url = html_route(net, "index.html", body)
    destination = a.root / "data/ordner/index.html"
    r = l.load(url, 1, destination)
    l.confirm(r, destination)
    assert destination.read_bytes() == body


# Plan download-passes §3, §4 (DP2, DP3)


def _file_checkers(monkeypatch, payload):
    """Stream checkers that are given the whole payload (state saves give JSON, never the file bytes)."""
    from upb_sync_core.secret.register import SecretRegister
    made = []
    create = SecretRegister.stream_checker

    def spy(self):
        checker = create(self)
        release = checker.release
        seen = bytearray()

        def counted(chunk):
            seen.extend(chunk)
            return release(chunk)

        checker.release = counted
        made.append(seen)
        return checker

    monkeypatch.setattr(SecretRegister, "stream_checker", spy)
    return lambda: sum(1 for seen in made if payload in seen)


def test_oracle_compares_the_written_digests_dp2(net, loader, hash_oracle):
    l, a = loader
    destination = a.root / "data/x.pdf"
    route(net, header={"ETag": '"v1"'}, body=b"datei" * 1000)
    l.confirm(l.load(P7_URL, 1, destination), destination)
    assert "data/x.pdf" in hash_oracle and len(hash_oracle) >= 2


def test_one_checker_over_the_file_bytes_of_a_new_file_dp3(net, loader, monkeypatch):
    import random
    l, a = loader
    net.register.remember("geheim-" + random.Random(3).randbytes(8).hex())
    payload = random.Random(4).randbytes(300_000)
    destination = a.root / "data/x.pdf"
    route(net, header={"ETag": '"v1"'}, body=payload)
    count = _file_checkers(monkeypatch, payload)
    l.confirm(l.load(P7_URL, 1, destination), destination)
    assert destination.read_bytes() == payload
    assert count() == 1


# Plan download-passes §3 (DP4, DP5, DP9): the register grows between download and takeover; a reused part


def _new_file(net, loader, payload):
    l, a = loader
    destination = a.root / "data/x.pdf"
    route(net, header={"ETag": '"v1"'}, body=payload)
    return l, a, destination, l.load(P7_URL, 1, destination)


def test_register_grows_before_confirm_with_the_secret_in_the_file_dp4(net, loader):
    from upb_sync_core.storage.storage import SecretInOutput
    import random
    secret = "geheim-" + random.Random(5).randbytes(8).hex()
    payload = random.Random(6).randbytes(200_000) + secret.encode() + b"Ende"
    l, a, destination, r = _new_file(net, loader, payload)
    net.register.remember(secret)
    with pytest.raises(SecretInOutput):
        l.confirm(r, destination)
    assert list((a.root / "data").rglob("*")) == []  # no file, no temp file
    assert [z["step"] for z in net.log_lines() if z.get("error") == "secret_in_output"] == ["secret_stream"]


def test_register_grows_without_the_secret_in_the_file_takes_the_full_path_dp5(net, loader, monkeypatch):
    import random
    payload = random.Random(7).randbytes(300_000)
    l, a, destination, r = _new_file(net, loader, payload)
    net.register.remember("geheim-" + random.Random(8).randbytes(8).hex())
    count = _file_checkers(monkeypatch, payload)
    l.confirm(r, destination)
    assert count() == 1  # checked again under the grown register
    assert destination.read_bytes() == payload
    (entry,) = l.state.files
    assert entry.sha256 == __import__("hashlib").sha256(payload).hexdigest() and entry.local_path == "data/x.pdf"


def test_reused_part_is_checked_once_dp9(net, loader, monkeypatch):
    import random
    payload = random.Random(9).randbytes(300_000)
    l, a, destination, r = _new_file(net, loader, payload)
    assert r.part.read_bytes() == payload  # a part from an earlier run, never confirmed
    later = Loader(net.client, a, l.state)
    count = _file_checkers(monkeypatch, payload)
    r = later.load(P7_URL, 1, destination)
    later.confirm(r, destination)
    assert destination.read_bytes() == payload
    assert count() == 1  # check_part; the takeover does not check again


def test_reused_part_with_a_register_secret_is_deleted_dp9(net, loader):
    from upb_sync_core.storage.storage import SecretInOutput
    import random
    secret = "geheim-" + random.Random(12).randbytes(8).hex()
    payload = random.Random(13).randbytes(100_000) + secret.encode()
    l, a, destination, r = _new_file(net, loader, payload)
    net.register.remember(secret)
    later = Loader(net.client, a, l.state)
    with pytest.raises(SecretInOutput):
        later.load(P7_URL, 1, destination)
    assert not r.part.exists() and not destination.exists()


# Plan download-passes §7 (DP16, DP8 with G, DP17): one state save for the file entry and the part removal


def _saves(monkeypatch):
    saves = []
    save = Loader._save

    def counted(self, **kw):
        saves.append(kw)
        return save(self, **kw)

    monkeypatch.setattr(Loader, "_save", counted)
    return saves


def test_two_state_saves_per_new_file_dp16(net, loader, monkeypatch):
    import hashlib
    l, a = loader
    payload = b"Datei " * 20000
    destination = a.root / "data/x.pdf"
    route(net, header={"ETag": '"v1"'}, body=payload)
    saves = _saves(monkeypatch)
    r = l.load(P7_URL, 1, destination)
    l.confirm(r, destination)
    assert len(saves) == 2
    from upb_sync_core.storage.state import load as load_state
    s = load_state(a)
    (entry,) = s.files
    assert entry.local_path == "data/x.pdf" and entry.sha256 == hashlib.sha256(payload).hexdigest()
    assert s.parts == {} and not r.part.exists()


def _one_new_file(net, tmp_path, name, payload, *, replace):
    from upb_sync_core.storage.state import load as load_state
    a = Storage(tmp_path / name, net.register, net.log)
    for folder in ("data", "state", "logs"):
        (a.root / folder).mkdir(parents=True)
    destination = a.root / "data/k/x.pdf"
    if replace:
        route(net, header={"ETag": '"alt"'}, body=b"alte Fassung")
        first = Loader(net.client, a, State())
        first.confirm(first.load(P7_URL, 1, destination), destination)
    route(net, header={"ETag": '"neu"'}, body=payload)
    l = Loader(net.client, a, load_state(a) if replace else State())
    return a, l, destination, l.load(P7_URL, 1, destination)


@pytest.mark.parametrize("replace", [False, True], ids=["first_download", "replace"])
@pytest.mark.parametrize("path", ["fast", "fallback"])
def test_kill_and_error_at_every_point_of_confirm_then_the_next_run_dp8(net, tmp_path, monkeypatch, replace, path):
    """Every mutating operation of confirm (with G) is a kill point, writes also torn, plus ENOSPC/EIO: data/ holds
    the old (or no) file or the new one and at most one temp file with a prefix of the released bytes; state.json is
    old or new. The next run (cleanup at its start, then load and confirm) ends with the new file, no temp file, no
    part without an entry and the right entry. A kill between the part removal and the save (G, DP-R3): a first
    download loads again without `integrity_deviation`; a replacement reports `integrity_deviation` and
    `integrity_restored`."""
    import errno
    import hashlib
    import json
    import random
    import shutil
    from helpers.kills import Injector, Killed, injected
    from upb_sync_core.storage.state import load as load_state, remove_unreferenced_parts

    payload = random.Random(40).randbytes(1024 * 1024 + 3000)  # two proof blocks
    digest = hashlib.sha256(payload).hexdigest()
    old = b"alte Fassung" if replace else None

    def prepared(name):
        a, l, destination, r = _one_new_file(net, tmp_path, name, payload, replace=replace)
        if path == "fallback":
            net.register.remember("geheim-" + random.Random(name).randbytes(8).hex())
        return a, l, destination, r

    a, l, destination, r = prepared("count")
    counter = Injector()
    with monkeypatch.context() as m, injected(m, counter):
        l.confirm(r, destination)
    kinds = counter.kinds
    cases = [(at, False, None) for at in range(1, len(kinds) + 1)]
    cases += [(at, True, None) for at, k in enumerate(kinds, 1) if k == "write"]
    cases += [(at, False, e) for e in (errno.ENOSPC, errno.EIO) for at in range(1, len(kinds) + 1)]
    failures, window = [], 0
    for at, torn, error in cases:
        name = f"c-{at}-{torn}-{error}"
        a, l, destination, r = prepared(name)
        before = (a.root / "state/state.json").read_bytes()
        with monkeypatch.context() as m, injected(m, Injector(at, torn=torn, error=error)):
            try:
                l.confirm(r, destination)
            except (Killed, OSError):
                pass
        content = destination.read_bytes() if destination.exists() else None
        if content not in (old, payload):
            failures.append((name, "half"))
        temps = list((a.root / "data").rglob(".tmp-*"))
        if len(temps) > 1 or any(not payload.startswith(t.read_bytes()) for t in temps):
            failures.append((name, "temp"))
        after = json.loads((a.root / "state/state.json").read_bytes())
        entries = {e["local_path"]: e["sha256"] for e in after["files"]}
        if after != json.loads(before) and entries.get("data/k/x.pdf") != digest:
            failures.append((name, "state neither old nor new"))
        in_window = (error is None and not r.part.exists() and entries.get("data/k/x.pdf") != digest
                     and content == payload)
        window += in_window
        lines = len(net.log_lines())
        # the next run: cleanup at its start, then load and confirm
        a.remove_temp_leftovers()
        remove_unreferenced_parts(a)
        following = Loader(net.client, a, load_state(a))
        following.confirm(following.load(P7_URL, 1, destination), destination)
        steps = [z.get("step") for z in net.log_lines()[lines:]]
        s = load_state(a)
        if destination.read_bytes() != payload or list((a.root / "data").rglob(".tmp-*")) \
                or list((a.root / "state/parts").glob("*.part")) or s.parts \
                or {e.local_path: e.sha256 for e in s.files} != {"data/k/x.pdf": digest}:
            failures.append((name, "next run"))
        if in_window and replace and not {"integrity_deviation", "integrity_restored"} <= set(steps):
            failures.append((name, "window replace", steps))
        if in_window and not replace and "integrity_deviation" in steps:
            failures.append((name, "window first", steps))
        shutil.rmtree(a.root)
    assert window >= 1  # the kill between the part removal and the save was hit
    assert not failures, (kinds, failures)


def test_new_p7_file_end_to_end_dp17(net, loader, monkeypatch):
    import random
    from upb_sync_core.media import download
    l, a = loader
    net.register.remember("geheim-" + random.Random(41).randbytes(8).hex())
    payload = random.Random(42).randbytes(3 * 1024 * 1024)
    destination = a.root / "data/x.pdf"
    route(net, header={"ETag": '"v1"'}, body=payload)
    checkers = _file_checkers(monkeypatch, payload)
    hashed = []
    sha256 = download.sha256
    monkeypatch.setattr(download, "sha256", lambda p: hashed.append(p) or sha256(p))
    saves = _saves(monkeypatch)
    l.confirm(l.load(P7_URL, 1, destination), destination)
    assert destination.read_bytes() == payload
    assert (checkers(), hashed, len(saves)) == (1, [], 2)


def test_html_from_p7_is_read_once_for_the_moodle_check_dp17(net, loader, monkeypatch):
    from upb_sync_core.media import download
    l, a = loader
    destination = a.root / "data/index.html"
    url = html_route(net, "index.html")
    calls = []
    moodle_page = download.moodle_page
    monkeypatch.setattr(download, "moodle_page", lambda p: calls.append(p) or moodle_page(p))
    l.confirm(l.load(url, 1, destination), destination)
    assert len(calls) == 1 and destination.read_bytes() == b"<html><body>Tutorial</body></html>"


def test_field_resume_from_an_earlier_run_with_secrets_and_open_encodings(net, tmp_path):
    """Plan field-fixes: an earlier run left a part and its `parts` entry (same shape since 7688da5); the next run
    loads the state anew and resumes it with a Range request. Every P7 GET asks `bytes=0-` and gets 206 even without a
    part, so a 206 alone does not mark a resume."""
    from helpers.media_routes import range_route
    from upb_sync_core.net.response import NetError
    from upb_sync_core.storage.state import load
    from urllib.parse import urlsplit

    net.register.remember("synthetic-secret-value-1234")
    a = Storage(tmp_path, net.register, net.log)
    destination = a.root / "data/x.pdf"
    # open percent, entity and JSON escapes right at the cut of the first chunk (65536)
    payload = b"%PDF-1.7 " + bytes(range(256)) * 300 + b"&am%4\\u00" + bytes(range(256)) * 600
    u = urlsplit(P7_URL)
    key = ("GET", u.hostname, u.path)
    net.server.routes[key] = range_route(payload, abort_after=65536 + 3)
    with pytest.raises(NetError):
        Loader(net.client, a, State()).load(P7_URL, 1, destination)
    assert net.server.requests[-1].header["Range"] == "bytes=0-"
    (entry,) = load(a).parts.values()
    assert set(entry) == {"source_identity", "source_path", "target", "etag", "total", "length"} and entry["length"] > 0
    net.server.routes[key] = range_route(payload)
    l = Loader(net.client, a, load(a))
    r = l.load(P7_URL, 1, destination)
    assert net.server.requests[-1].header["Range"] == f"bytes={entry['length']}-"
    assert r.checked.length == len(payload)
    l.confirm(r, destination)
    assert destination.read_bytes() == payload
    assert load(a).files[0].sha256 == __import__("hashlib").sha256(payload).hexdigest() and not load(a).parts
