"""Migration ohne eigenen Schritt (Plan Medien-zweistufig §4.5; M19).

Ausgangsstand wie 131b068 nach einem Encoderfehler: vollständiger ViMP-Quellcache in `teile`, kein Auftrag,
kein Kodierdienststand. Der erste neue Lauf übernimmt ihn ohne ViMP-Body und reiht ein; der Dienst kodiert.
"""

import json
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from helpers.encoding_service import encode_jobs
from helpers.media_routes import range_route
from helpers.policy_cases import V, V1_URL
from panda_sync.storage.storage import Storage
from panda_sync.storage.state import load
from panda_sync.media import Kind, MediaLink, process
from panda_sync.media.download import Loader
from panda_sync.net.response import Reply
from panda_sync.net.context import Origin
from panda_sync.sources.base import Environment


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
    # Alter Lauf: Quelle vollständig geladen, Kodierung gescheitert, Cache bleibt.
    Loader(net.client, a, load(a)).load(page(), 1, destination, quellpfad="vimp/m106", resumption=False)
    unparsed = json.loads((tmp_path / "state/state.json").read_text())
    assert "kodierung" not in unparsed and len(unparsed["teile"]) == 1 and next(iter(unparsed["teile"].values()))["vollstaendig"]
    assert not (tmp_path / "state/kodierdienst.json").exists()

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
    assert was_read == []  # kein ViMP-Body
    s = load(a)
    (k,) = s.kodierung
    assert s.kodierung[k]["eingaben"] == list(unparsed["teile"])
    assert encode_jobs(a).dateien == {destination}
    (e,) = load(a).dateien
    assert e.kodiert and e.quellinhalt_sha256 == unparsed["teile"][k]["sha256"]
