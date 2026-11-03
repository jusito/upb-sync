"""Range- und Fehlerrouten für AP E; die generische Serverhilfe bleibt quellenunabhängig."""

import re
from helpers.testserver import Route


def range_route(payload, *, etag='"v1"', last_modified="Mon, 26 Oct 2026 12:00:00 GMT", abort_after=None, **head):
    def reply(request):
        header = {"Content-Type": "application/octet-stream", **head}
        if etag is not None:
            header["ETag"] = etag
        if last_modified is not None:
            header["Last-Modified"] = last_modified
        r = request.header.get("Range")
        if r:
            m = re.fullmatch(r"bytes=([0-9]+)-([0-9]*)", r)
            a = int(m[1])
            b = min(int(m[2]) if m[2] else len(payload) - 1, len(payload) - 1)
            if a >= len(payload):
                return Route(416, {"Content-Range": f"bytes */{len(payload)}"}, b"")
            return Route(
                206,
                {**header, "Content-Range": f"bytes {a}-{b}/{len(payload)}"},
                payload[a : b + 1],
                abort_after=abort_after,
            )
        return Route(200, header, payload, abort_after=abort_after)

    return reply


def youtube_replay(net, clips, *, change=None, cookie=False):
    import json
    from pathlib import Path

    template = Path(__file__).parents[1] / "fixtures/youtube"
    urls = {
        name: f"https://rr1---sn-test.googlevideo.com/videoplayback?itag={itag}&clen={clips[name].stat().st_size}"
        for name, itag in (("video", 137), ("audio", 140))
    }
    text = (template / "player.json").read_text()
    for name in ("video", "audio"):
        text = text.replace(f"__{name.upper()}_URL__", urls[name]).replace(
            f"__{name.upper()}_LENGTH__", str(clips[name].stat().st_size)
        )
    player = json.loads(text)
    if change:
        change(player)
    html = (template / "watch.html").read_text().replace("__PLAYER__", json.dumps(player))
    header = {"Set-Cookie": "SyntheticCookie=syntheticcookievalue; Path=/"} if cookie else {}
    net.server.route("GET", "www.youtube.com", "/watch", body=html.encode(), header=header)
    net.server.route(
        "POST",
        "www.youtube.com",
        "/youtubei/v1/player",
        body=json.dumps(player).encode(),
        header={"Content-Type": "application/json"},
    )

    def media(req):
        from urllib.parse import parse_qs, urlsplit

        track = "video" if parse_qs(urlsplit(req.path).query)["itag"] == ["137"] else "audio"
        return range_route(clips[track].read_bytes())(req)

    net.server.routes[("GET", "rr1---sn-test.googlevideo.com", "/videoplayback")] = media
    return player
