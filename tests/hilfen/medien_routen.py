"""Range- und Fehlerrouten für AP E; die generische Serverhilfe bleibt quellenunabhängig."""

import re
from hilfen.testserver import Route


def range_route(daten, *, etag='"v1"', last_modified="Mon, 26 Oct 2026 12:00:00 GMT", abbruch_nach=None, **kopf):
    def antwort(anfrage):
        header = {"Content-Type": "application/octet-stream", **kopf}
        if etag is not None:
            header["ETag"] = etag
        if last_modified is not None:
            header["Last-Modified"] = last_modified
        r = anfrage.header.get("Range")
        if r:
            m = re.fullmatch(r"bytes=([0-9]+)-([0-9]*)", r)
            a = int(m[1])
            b = min(int(m[2]) if m[2] else len(daten) - 1, len(daten) - 1)
            if a >= len(daten):
                return Route(416, {"Content-Range": f"bytes */{len(daten)}"}, b"")
            return Route(
                206,
                {**header, "Content-Range": f"bytes {a}-{b}/{len(daten)}"},
                daten[a : b + 1],
                abbruch_nach=abbruch_nach,
            )
        return Route(200, header, daten, abbruch_nach=abbruch_nach)

    return antwort


def youtube_replay(netz, clips, *, aendere=None, cookie=False):
    import json
    from pathlib import Path

    vorlage = Path(__file__).parents[1] / "fixtures/youtube"
    urls = {
        name: f"https://rr1---sn-test.googlevideo.com/videoplayback?itag={itag}&clen={clips[name].stat().st_size}"
        for name, itag in (("video", 137), ("audio", 140))
    }
    text = (vorlage / "player.json").read_text()
    for name in ("video", "audio"):
        text = text.replace(f"__{name.upper()}_URL__", urls[name]).replace(
            f"__{name.upper()}_LENGTH__", str(clips[name].stat().st_size)
        )
    player = json.loads(text)
    if aendere:
        aendere(player)
    html = (vorlage / "watch.html").read_text().replace("__PLAYER__", json.dumps(player))
    header = {"Set-Cookie": "SyntheticCookie=syntheticcookievalue; Path=/"} if cookie else {}
    netz.server.route("GET", "www.youtube.com", "/watch", body=html.encode(), header=header)
    netz.server.route(
        "POST",
        "www.youtube.com",
        "/youtubei/v1/player",
        body=json.dumps(player).encode(),
        header={"Content-Type": "application/json"},
    )

    def medien(req):
        from urllib.parse import parse_qs, urlsplit

        spur = "video" if parse_qs(urlsplit(req.pfad).query)["itag"] == ["137"] else "audio"
        return range_route(clips[spur].read_bytes())(req)

    netz.server.routen[("GET", "rr1---sn-test.googlevideo.com", "/videoplayback")] = medien
    return player
