"""Synthetic secrets are caught before every file write, also in the memfd result."""

import base64
import json
import secrets
from pathlib import Path
from urllib.parse import quote
import pytest
from helpers.secret_scan import Scanner, _variants, _hit
from upb_sync_core.storage.storage import Storage, SecretInOutput
from upb_sync_core.storage.state import State
from upb_sync_core.media.download import Loader
from helpers.media_routes import range_route
from helpers.policy_cases import P7_URL
from urllib.parse import urlsplit

_ENCODER = [
    lambda s: s.encode(),
    lambda s: s.encode().hex().encode(),
    lambda s: base64.b64encode(s.encode()),
    lambda s: quote(s, safe="").encode(),
    lambda s: b"".join(b"&#%d;" % x for x in s.encode()),
    lambda s: json.dumps(s)[1:-1].encode(),
]


@pytest.mark.parametrize("encoding_jobs", _ENCODER)
def test_secret_download_never_on_disk(net, tmp_path, encoding_jobs):
    secret = "Synthetic" + secrets.token_hex(8) + '/<&>"'
    net.register.remember(secret)
    a = Storage(tmp_path, net.register, net.log)
    destination = tmp_path / "data/alt.pdf"
    a.write(destination, b"alt")
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"a" * 65530 + encoding_jobs(secret) + b"z" * 65536)
    with Scanner(tmp_path, _variants(secret)) as scanner:
        with pytest.raises(SecretInOutput):
            Loader(net.client, a, State()).load(P7_URL, 1, destination)
    assert scanner.match == []
    assert destination.read_bytes() == b"alt"
    assert not list(tmp_path.rglob("*.part")) and not list(tmp_path.rglob(".tmp-*"))


def test_sync_then_encoding_service_without_secret_in_logs_state_data_and_stderr(net, tmp_path, clips):
    """M15 (plan Medien-zweistufig §8): synthetic secrets in URLs, headers and errors of the sync."""
    import io
    from helpers.policy_cases import P, V, V1_URL
    from upb_sync_core.output.log import Log
    from upb_sync_core.secret.register import SecretRegister
    from upb_sync.media import Kind, MediaLink, process
    from upb_sync_encode_videos.encoding_service import Service
    from upb_sync_core.net.context import Origin
    from upb_sync.sources.base import Environment

    key, token, head, error = ("Synthetic" + secrets.token_hex(8) for _ in range(4))
    for s in (key, token, head, error):
        net.register.remember(s)
    a = Storage(tmp_path, net.register, net.log)
    template = (Path(__file__).parents[1] / "fixtures/vimp/embed.html").read_text()
    url = f"{V}/getMedium/{key}.mp4?format=mp4&token={token}"
    text = template.replace("__SOURCES__", json.dumps([{"src": url, "label": "720p"}]))
    text = text.replace("__PLAYERCOMM__", "/media/playercomm?action=mediaview&context=embeded&id=4711&token=" + token)
    net.server.route("GET", "videos.uni-paderborn.de", "/media/embed", body=text.encode())
    net.context.remember_link(url, Origin("V1", 1))
    net.server.routes[("GET", urlsplit(url).hostname, urlsplit(url).path)] = range_route(
        clips["aac"].read_bytes(), etag=None, **{"Content-Type": "video/mp4"})
    with_head = P + "/pluginfile.php/55/mod_resource/content/0/kopf.mp4"
    net.context.remember_link(with_head, Origin("P5", 1))
    net.server.routes[("GET", urlsplit(with_head).hostname, urlsplit(with_head).path)] = range_route(
        clips["aac"].read_bytes(), etag=f'"{head}"')
    with_error = P + f"/pluginfile.php/55/mod_resource/content/0/{error}.mp4"
    net.context.remember_link(with_error, Origin("P5", 1))
    net.server.route("GET", urlsplit(with_error).hostname, urlsplit(with_error).path, status=500)
    variants = set().union(*(_variants(s) for s in (key, token, head, error)))
    stderr = io.StringIO()
    with Scanner(tmp_path, variants) as scanner:
        u = Environment(net.client, net.context, a, net.log, net.register, False)
        r = process([MediaLink(Kind.VIMP, V1_URL, 1, tmp_path / "data/kurs", 106),
                        MediaLink(Kind.VIDEO, with_head, 1, tmp_path / "data/kurs"),
                        MediaLink(Kind.VIDEO, with_error, 1, tmp_path / "data/kurs")], u)
        assert len(r.pending) == 1 and len(r.error) == 2
        log = Log.open_in(tmp_path / "logs", SecretRegister(), strict=False, stderr=stderr, prefix="encoding-")
        service = Service(tmp_path, log)
        service.start(heartbeat=False)
        try:
            while service.tick() == 0:
                pass
        finally:
            service.terminate()
            log.close()
        scanner.scan()
    assert scanner.match == []
    assert not _hit(stderr.getvalue().encode(), variants)
    assert (tmp_path / "data/kurs/video.mp4").is_file()
    assert any(p.name.startswith("encoding-") for p in (tmp_path / "logs").iterdir())


def test_ytdlp_warnings_and_exceptions_discard_urls(net, capsys):
    from upb_sync_core.net.ytdlp import UpbSyncYoutubeDL

    secret = secrets.token_hex(16)
    net.register.remember(secret)
    with UpbSyncYoutubeDL(net.client, net.log) as y:
        y.report_warning("https://rr1.googlevideo.com/videoplayback?token=" + secret)
        with pytest.raises(Exception):
            y.report_error("https://www.youtube.com/watch?v=" + secret, tb=False)
    for f in net.log_dir.iterdir():
        assert not _hit(f.read_bytes(), _variants(secret))
    c = capsys.readouterr()
    assert secret not in c.out + c.err
