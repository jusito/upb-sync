import socket
import subprocess
import pytest
from upb_sync_core.net.ytdlp import UpbSyncYoutubeDL, active_lock, YtdlpLock
from helpers.policy_cases import YT_LINK
from helpers.paths import ROOT


def test_director_only_policy_and_fixed_parameter(net):
    with UpbSyncYoutubeDL(net.client, net.log) as y:
        assert set(y._request_director.handlers) == {"Policy"}
        assert y.params["js_runtimes"] == {}
        assert not y.params["remote_components"]
        assert y.params["mark_watched"] is False
        assert y.params["cachedir"] is False
        for k in ("cookiefile", "cookiesfrombrowser", "username", "password"):
            assert y.params[k] is None


@pytest.mark.parametrize(
    "action",
    [
        lambda: subprocess.Popen(["deno"]),
        lambda: socket.create_connection(("127.0.0.1", 1)),
        lambda: __import__("sys").audit("socket.getaddrinfo", "example.org", 443, 0, 0, 0),
    ],
)
def test_audit_blocks_detours(net, action):
    state_now = net.state_now()
    with active_lock():
        with pytest.raises(YtdlpLock):
            action()
    assert net.state_now() == state_now


def test_handler_uses_policy_and_ignores_cookiejar(net):
    from yt_dlp.networking import Request

    net.context.start_ytdlp(YT_LINK, 1)
    with UpbSyncYoutubeDL(net.client, net.log) as y:
        with active_lock():
            with y.urlopen(Request(YT_LINK)) as r:
                assert r.read() == b"ok"
        assert all("Cookie" not in a.header for a in net.server.requests)
        for header in ({"Cookie": "synthetic=secret123"}, {"Authorization": "Bearer syntheticsecret"}):
            state_now = net.state_now()
            with pytest.raises(Exception):
                y.urlopen(Request(YT_LINK, headers=header))
            assert net.state_now() == state_now


def test_registration_probe_blocks_if_hook_not_installed(tmp_path):
    import sys

    code = """import sys
sys.addaudithook=lambda h:None
from upb_sync_core.net.ytdlp import active_lock,YtdlpLock
try:
    with active_lock():raise AssertionError("Extraktion gestartet")
except YtdlpLock as e:
    assert e.error.value=="lock_missing"
"""
    p = subprocess.run([sys.executable, "-c", code], capture_output=True)
    assert p.returncode == 0, p.stderr


def test_runtime_dependencies_without_foreign_handler():
    import importlib.util, tomllib
    from pathlib import Path
    from yt_dlp.version import __version__

    assert __version__ == "2026.10.26"
    for module_name in ("requests", "urllib3", "websockets", "curl_cffi", "yt_dlp_ejs"):
        assert importlib.util.find_spec(module_name) is None
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    packages = {p["name"]: p for p in lock["package"]}
    runtime = set()

    def collect(name):
        for d in packages[name].get("dependencies", []):
            if d["name"] not in runtime:
                runtime.add(d["name"])
                collect(d["name"])

    for member in ("upb-sync", "upb-sync-encode-videos", "upb-sync-util"):
        collect(member)
    # D552: h2 with hpack and hyperframe for HTTP/2 to the PAUL hosts
    assert runtime - {"upb-sync-core"} == {"httpx", "httpcore", "h11", "anyio", "idna", "certifi", "typing-extensions", "yt-dlp",
                        "beautifulsoup4", "soupsieve", "pyyaml", "h2", "hpack", "hyperframe"}
