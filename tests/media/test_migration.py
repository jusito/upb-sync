"""Migration without a dedicated step (plan Medien-zweistufig §4.5; M19).

Starting point as in 131b068 after an encoder error: complete ViMP source cache in `teile`, no job,
no encoding service state. The first new run takes it over without a ViMP body and queues it; the service encodes.
"""

import json
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from helpers.encoding_service import encode_jobs
from helpers.media_routes import range_route
from helpers.policy_cases import V, V1_URL
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import load
from upb_sync.media import Kind, MediaLink, process
from upb_sync_core.media.download import Loader
from upb_sync_core.net.response import Reply
from upb_sync_core.net.context import Origin
from upb_sync.sources.base import Environment


def test_cache_after_encoder_error_in_old_format_is_queued(net, tmp_path, clips, monkeypatch):
    a = Storage(tmp_path, net.register, net.log)
    template = (Path(__file__).parents[1] / "fixtures/vimp/embed.html").read_text()
    key = secrets.token_hex(16)
    net.register.remember(key)
    body = clips["aac"].read_bytes()

    def page():
        token = secrets.token_hex(16)
        net.register.remember(token)
        url = f"{V}/getMedium/{key}.mp4?format=mp4&token={token}"
        text = template.replace("__SOURCES__", json.dumps([{"src": url, "label": "720p"}]))
        text = text.replace("__PLAYERCOMM__", "/media/playercomm?action=mediaview&context=embeded&id=4711&token=" + token)
        net.server.route("GET", "videos.uni-paderborn.de", "/media/embed", body=text.encode())
        net.context.remember_link(url, Origin("V1", 1))
        u = urlsplit(url)
        net.server.routes[("GET", u.hostname, u.path)] = range_route(body, etag=None, **{"Content-Type": "video/mp4"})
        return url

    destination = tmp_path / "data/kurs/video.mp4"
    # Old run: source fully loaded, encoding failed, cache remains.
    Loader(net.client, a, load(a)).load(page(), 1, destination, source_path="vimp/m106", resumption=False)
    unparsed = json.loads((tmp_path / "state/state.json").read_text())
    assert unparsed["encoding_jobs"] == {} and len(unparsed["parts"]) == 1 and next(iter(unparsed["parts"].values()))["complete"]
    assert not (tmp_path / "state/encoding-service.json").exists()

    was_read = []
    stream = Reply.stream

    def count(self, *args, **kwargs):
        for chunk in stream(self, *args, **kwargs):
            if self.rule == "V3":
                was_read.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Reply, "stream", count)
    page()
    u = Environment(net.client, net.context, a, net.log, net.register, False)
    r = process([MediaLink(Kind.VIMP, V1_URL, 1, destination.parent, 106)], u)
    assert r.complete and r.pending == {destination}
    assert was_read == []  # no ViMP body
    s = load(a)
    (k,) = s.encoding_jobs
    assert s.encoding_jobs[k]["inputs"] == list(unparsed["parts"])
    assert encode_jobs(a).files == {destination}
    (e,) = load(a).files
    assert e.encoded and e.source_content_sha256 == unparsed["parts"][k]["sha256"]
