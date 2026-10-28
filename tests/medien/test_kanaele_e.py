"""Synthetische Secrets werden vor jedem Dateischreiben abgefangen, auch im memfd-Ergebnis."""

import base64
import json
import os
import secrets
import subprocess
from pathlib import Path
from urllib.parse import quote
import pytest
from tests.geheim.test_kanaele import Scanner, _varianten, _getroffen
from panda_sync.ablage.ablage import Ablage, SecretInAusgabe
from panda_sync.ablage.state import State
from panda_sync.medien.download import Lader
from panda_sync.medien.video import kodiere
from hilfen.medien_routen import range_route
from hilfen.policy_faelle import P7_URL
from urllib.parse import urlsplit

_ENCODER = [
    lambda s: s.encode(),
    lambda s: s.encode().hex().encode(),
    lambda s: base64.b64encode(s.encode()),
    lambda s: quote(s, safe="").encode(),
    lambda s: b"".join(b"&#%d;" % x for x in s.encode()),
    lambda s: json.dumps(s)[1:-1].encode(),
]


@pytest.mark.parametrize("kodierung", _ENCODER)
def test_secret_download_nie_auf_platte(netz, tmp_path, kodierung):
    secret = "Synthetic" + secrets.token_hex(8) + '/<&>"'
    netz.register.merke(secret)
    a = Ablage(tmp_path, netz.register, netz.log)
    ziel = tmp_path / "data/alt.pdf"
    a.schreibe(ziel, b"alt")
    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(b"a" * 65530 + kodierung(secret) + b"z" * 65536)
    with Scanner(tmp_path, _varianten(secret)) as scanner:
        with pytest.raises(SecretInAusgabe):
            Lader(netz.client, a, State()).lade(P7_URL, 1, ziel)
    assert scanner.treffer == []
    assert ziel.read_bytes() == b"alt"
    assert not list(tmp_path.rglob("*.teil")) and not list(tmp_path.rglob(".tmp-*"))


def test_ffmpeg_secret_im_memfd_nie_auf_platte(netz, tmp_path, clips, monkeypatch):
    secret = "Synthetic" + secrets.token_hex(8) + "/&"
    netz.register.merke(secret)
    a = Ablage(tmp_path, netz.register, netz.log)
    q = tmp_path / "state/teile/ein.teil"
    a.schreibe(q, clips["aac"].read_bytes())
    sicher = tmp_path / "data/sicher.mp4"
    kodiere(q, sicher, a, netz.register, netz.log)
    ziel = tmp_path / "data/alt.mp4"
    a.schreibe(ziel, b"alt")
    original = subprocess.Popen
    kinder = []

    def fake(args, **kw):
        fd = kw["pass_fds"][0]
        code = f"import os,struct;d=open({str(sicher)!r},'rb').read();s={secret.encode()!r};os.write({fd},d+struct.pack('>I4s',len(s)+8,b'free')+s)"
        p = original(["/usr/bin/python3", "-c", code], **kw)
        kinder.append(p)
        return p

    monkeypatch.setattr(subprocess, "Popen", fake)
    with Scanner(tmp_path, _varianten(secret)) as scanner:
        with pytest.raises(SecretInAusgabe):
            kodiere(q, ziel, a, netz.register, netz.log)
    assert scanner.treffer == [] and ziel.read_bytes() == b"alt"
    assert q.exists() and not list(tmp_path.rglob(".tmp-*"))
    for p in kinder:
        with pytest.raises(ProcessLookupError):
            os.kill(p.pid, 0)
    assert not any("memfd:panda-ffmpeg" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())


def test_ytdlp_warnungen_und_ausnahmen_verwerfen_urls(netz, capsys):
    from panda_sync.netz.ytdlp import PandaYoutubeDL

    secret = secrets.token_hex(16)
    netz.register.merke(secret)
    with PandaYoutubeDL(netz.client, netz.log) as y:
        y.report_warning("https://rr1.googlevideo.com/videoplayback?token=" + secret)
        with pytest.raises(Exception):
            y.report_error("https://www.youtube.com/watch?v=" + secret, tb=False)
    for f in netz.logverzeichnis.iterdir():
        assert not _getroffen(f.read_bytes(), _varianten(secret))
    c = capsys.readouterr()
    assert secret not in c.out + c.err
