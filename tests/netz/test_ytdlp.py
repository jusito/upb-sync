import socket
import subprocess
import pytest
from panda_sync.netz.ytdlp import PandaYoutubeDL, aktive_sperre, YtdlpSperre
from hilfen.policy_faelle import YT_LINK


def test_director_nur_policy_und_feste_parameter(netz):
    with PandaYoutubeDL(netz.client, netz.log) as y:
        assert set(y._request_director.handlers) == {"Policy"}
        assert y.params["js_runtimes"] == {}
        assert not y.params["remote_components"]
        assert y.params["mark_watched"] is False
        assert y.params["cachedir"] is False
        for k in ("cookiefile", "cookiesfrombrowser", "username", "password"):
            assert y.params[k] is None


@pytest.mark.parametrize(
    "aktion",
    [
        lambda: subprocess.Popen(["deno"]),
        lambda: socket.create_connection(("127.0.0.1", 1)),
        lambda: __import__("sys").audit("socket.getaddrinfo", "example.org", 443, 0, 0, 0),
    ],
)
def test_audit_sperrt_umwege(netz, aktion):
    stand = netz.stand()
    with aktive_sperre():
        with pytest.raises(YtdlpSperre):
            aktion()
    assert netz.stand() == stand


def test_handler_nutzt_policy_und_ignoriert_cookiejar(netz):
    from yt_dlp.networking import Request

    netz.kontext.starte_ytdlp(YT_LINK, 1)
    with PandaYoutubeDL(netz.client, netz.log) as y:
        with aktive_sperre():
            with y.urlopen(Request(YT_LINK)) as r:
                assert r.read() == b"ok"
        assert all("Cookie" not in a.header for a in netz.server.anfragen)
        for header in ({"Cookie": "synthetic=secret123"}, {"Authorization": "Bearer syntheticsecret"}):
            stand = netz.stand()
            with pytest.raises(Exception):
                y.urlopen(Request(YT_LINK, headers=header))
            assert netz.stand() == stand


def test_registrierungsprobe_sperrt_wenn_hook_nicht_installiert(tmp_path):
    import sys

    code = """import sys
sys.addaudithook=lambda h:None
from panda_sync.netz.ytdlp import aktive_sperre,YtdlpSperre
try:
    with aktive_sperre():raise AssertionError("Extraktion gestartet")
except YtdlpSperre as e:
    assert e.fehler.value=="sperre_fehlt"
"""
    p = subprocess.run([sys.executable, "-c", code], capture_output=True)
    assert p.returncode == 0, p.stderr


def test_laufzeit_abhaengigkeiten_ohne_fremde_handler():
    import importlib.util, tomllib
    from pathlib import Path
    from yt_dlp.version import __version__

    assert __version__ == "2026.10.26"
    for modul in ("requests", "urllib3", "websockets", "curl_cffi", "yt_dlp_ejs"):
        assert importlib.util.find_spec(modul) is None
    lock = tomllib.loads((Path(__file__).parents[2] / "uv.lock").read_text())
    pakete = {p["name"]: p for p in lock["package"]}
    laufzeit = set()

    def sammel(name):
        for d in pakete[name].get("dependencies", []):
            if d["name"] not in laufzeit:
                laufzeit.add(d["name"])
                sammel(d["name"])

    sammel("panda-sync")
    assert laufzeit == {"httpx", "httpcore", "h11", "anyio", "idna", "certifi", "typing-extensions", "yt-dlp",
                        "beautifulsoup4", "soupsieve", "pyyaml"}
