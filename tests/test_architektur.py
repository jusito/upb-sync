"""Architekturtests (AST, Plan Schritt 10).

- Netzzugriff nur in `netz/transport.py`
- Unterprozesse nur in `netz/unterprozess.py`
- `print` nur in `cli.py`
- schreibende Dateizugriffe nur in `ablage/` und `ausgabe/log.py`; lesendes `open` überall
"""

import ast
import shutil
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "panda_sync"

NETZ_MODULE = {"socket", "urllib.request", "http.client", "httpcore", "requests", "urllib3", "aiohttp", "ssl"}
NETZ_HTTPX = {"Client", "AsyncClient", "HTTPTransport", "AsyncHTTPTransport",
              "get", "post", "put", "patch", "delete", "head", "options", "request", "stream"}
PROZESS_MODULE = {"subprocess", "pty", "multiprocessing"}
PROZESS_OS = {"system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp"}
SCHREIB_METHODEN = {"write_text", "write_bytes", "mkdir", "unlink", "rename", "touch", "symlink_to",
                    "hardlink_to", "chmod", "rmdir"}
SCHREIB_OS = {"replace", "rename", "renames", "remove", "unlink", "mkdir", "makedirs", "rmdir", "removedirs",
              "symlink", "link", "chmod", "chown", "truncate", "open", "mkfifo", "mknod"}

ERLAUBT_NETZ = {"netz/transport.py"}
ERLAUBT_PROZESS = {"netz/unterprozess.py"}
ERLAUBT_PRINT = {"cli.py"}


def _erlaubt_schreiben(rel: str) -> bool:
    return rel.startswith("ablage/") or rel == "ausgabe/log.py"


def _modul(name: str) -> str:
    return name.split(".")[0] if name.split(".")[0] in {"socket", "subprocess", "httpcore", "pty", "ssl"} else name


def _schreibmodus(aufruf: ast.Call, position: int) -> bool:
    modus = aufruf.args[position] if len(aufruf.args) > position else next(
        (k.value for k in aufruf.keywords if k.arg == "mode"), None)
    if modus is None:
        return False
    if not (isinstance(modus, ast.Constant) and isinstance(modus.value, str)):
        return True  # nicht prüfbar: als schreibend werten
    return any(z in modus.value for z in "wax+")


def _aliase(baum: ast.AST) -> dict[str, str]:
    """`import httpx as hx` → {"hx": "httpx"}; `import os.path` → {"os": "os"}."""
    aliase = {}
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            for alias in knoten.names:
                if alias.asname:
                    aliase[alias.asname] = alias.name
                else:
                    aliase[alias.name.split(".")[0]] = alias.name.split(".")[0]
    return aliase


def verstoesse(wurzel: Path) -> list[str]:
    funde = []
    for datei in sorted(wurzel.rglob("*.py")):
        rel = datei.relative_to(wurzel).as_posix()
        baum = ast.parse(datei.read_text(encoding="utf-8"), filename=rel)
        aliase = _aliase(baum)

        def aufgeloest(name: ast.expr) -> str | None:
            return aliase.get(name.id, name.id) if isinstance(name, ast.Name) else None

        for knoten in ast.walk(baum):
            art = None
            if isinstance(knoten, ast.Import):
                for alias in knoten.names:
                    if _modul(alias.name) in NETZ_MODULE or alias.name.startswith("urllib.request"):
                        art = "netz"
                    if alias.name.split(".")[0] in PROZESS_MODULE:
                        art = "prozess"
                    if alias.name in ("shutil", "tempfile") and not _erlaubt_schreiben(rel):
                        art = "schreiben"
            elif isinstance(knoten, ast.ImportFrom):
                modul = knoten.module or ""
                namen = {a.name for a in knoten.names}
                if _modul(modul) in NETZ_MODULE or (modul == "urllib" and "request" in namen) \
                        or (modul == "http" and "client" in namen) or (modul == "httpx" and namen & NETZ_HTTPX):
                    art = "netz"
                if modul.split(".")[0] in PROZESS_MODULE or (modul == "os" and namen & PROZESS_OS):
                    art = "prozess"
                if modul == "sys" and "addaudithook" in namen and rel != "netz/ytdlp.py":
                    art = "audit"
                if modul == "os" and "memfd_create" in namen and rel != "netz/unterprozess.py":
                    art = "memfd"
                if (modul in ("shutil", "tempfile") or (modul == "os" and namen & SCHREIB_OS)) \
                        and not _erlaubt_schreiben(rel):
                    art = "schreiben"
            elif isinstance(knoten, ast.Attribute) and isinstance(knoten.value, ast.Name):
                m = aufgeloest(knoten.value)
                if m == "httpx" and knoten.attr in NETZ_HTTPX:
                    art = "netz"
                if m == "os" and (knoten.attr in PROZESS_OS or knoten.attr.startswith(("exec", "spawn"))):
                    art = "prozess"
                if m == "os" and knoten.attr in SCHREIB_OS and not _erlaubt_schreiben(rel):
                    art = "schreiben"
                if m == "importlib" and knoten.attr == "import_module":
                    art = "dynamisch"
                if m == "builtins" and knoten.attr == "print" and rel not in ERLAUBT_PRINT:
                    art = "print"
            elif isinstance(knoten, ast.Call):
                f = knoten.func
                if isinstance(f, ast.Name) and f.id == "print" and rel not in ERLAUBT_PRINT:
                    art = "print"
                if isinstance(f, ast.Name) and f.id == "__import__":
                    art = "dynamisch"
                if isinstance(f, ast.Name) and f.id == "open" and _schreibmodus(knoten, 1) and not _erlaubt_schreiben(rel):
                    art = "schreiben"
                if isinstance(f, ast.Attribute) and not _erlaubt_schreiben(rel):
                    if f.attr in SCHREIB_METHODEN or (f.attr == "open" and _schreibmodus(knoten, 0)):
                        art = "schreiben"
            if isinstance(knoten, (ast.Import, ast.ImportFrom)):
                module = ([a.name for a in knoten.names] if isinstance(knoten, ast.Import)
                          else [knoten.module or ""])
                if any(m.split(".")[0] == "yt_dlp" for m in module) and rel != "netz/ytdlp.py":
                    art = "ytdlp"
            if isinstance(knoten, ast.Attribute) and isinstance(knoten.value, ast.Name):
                m = aufgeloest(knoten.value)
                if m == "sys" and knoten.attr == "addaudithook" and rel != "netz/ytdlp.py":
                    art = "audit"
                if m == "os" and knoten.attr == "memfd_create" and rel != "netz/unterprozess.py":
                    art = "memfd"
            if art == "netz" and rel in ERLAUBT_NETZ or art == "prozess" and rel in ERLAUBT_PROZESS:
                continue
            if art:
                funde.append(f"{rel}:{knoten.lineno}: {art}")
    return funde


def test_architektur_eingehalten():
    assert verstoesse(SRC) == []


def test_erlaubte_stellen_nutzen_ihr_recht():
    # Sonst prüft der Test nichts: die erlaubten Module müssen die Muster wirklich enthalten
    transport = (SRC / "netz" / "transport.py").read_text(encoding="utf-8")
    assert "httpx.HTTPTransport" in transport
    assert "subprocess.Popen" in (SRC / "netz" / "unterprozess.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "datei, einschub, art",
    [
        ("netz/client.py", "_x = httpx.Client()", "netz"),
        ("termine/panda.py", "import socket", "netz"),
        ("termine/ics.py", "from httpx import Client", "netz"),
        ("termine/speicher.py", "open('/tmp/x', 'w')", "schreiben"),
        ("termine/speicher.py", "from pathlib import Path\nPath('/tmp/x').write_text('x')", "schreiben"),
        ("netz/policy.py", "from httpx import Client", "netz"),
        ("quellen/panda/__init__.py", "import socket", "netz"),
        ("quellen/paul.py", "import urllib.request", "netz"),
        ("quellen/uni_web.py", "from http import client", "netz"),
        ("netz/client.py", "import subprocess", "prozess"),
        ("quellen/panda/__init__.py", "import os\nos.system('true')", "prozess"),
        ("quellen/panda/__init__.py", "import yt_dlp", "ytdlp"),
        ("quellen/panda/__init__.py", "from yt_dlp import YoutubeDL", "ytdlp"),
        ("netz/client.py", "import sys\nsys.addaudithook(lambda *a: None)", "audit"),
        ("netz/client.py", "from sys import addaudithook as hook", "audit"),
        ("netz/client.py", "import os\nos.memfd_create('x')", "memfd"),
        ("netz/client.py", "from os import memfd_create as memfd", "memfd"),
        ("lauf.py", "print('x')", "print"),
        ("quellen/panda/__init__.py", "open('/tmp/x', 'w')", "schreiben"),
        ("geheim/zugang.py", "from pathlib import Path\nPath('/tmp/x').write_text('x')", "schreiben"),
        ("netz/kontext.py", "import os\nos.replace('a', 'b')", "schreiben"),
        ("cli.py", "import shutil", "schreiben"),
        # Importaliase und dynamische Importe
        ("netz/client.py", "import httpx as hx\n_x = hx.Client()", "netz"),
        ("netz/policy.py", "import httpx as hx\n_x = hx.get('https://example.org/')", "netz"),
        ("quellen/panda/__init__.py", "import os as o\no.system('true')", "prozess"),
        ("quellen/paul.py", "import os as o\no.execv('/bin/true', ['true'])", "prozess"),
        ("netz/kontext.py", "import os as o\no.replace('a', 'b')", "schreiben"),
        ("lauf.py", "import builtins as b\nb.print('x')", "print"),
        ("lauf.py", "import builtins as b\nb.open('/tmp/x', 'w')", "schreiben"),
        ("quellen/panda/__init__.py", "_s = __import__('socket')", "dynamisch"),
        ("quellen/panda/__init__.py", "import importlib\n_s = importlib.import_module('socket')", "dynamisch"),
        ("quellen/panda/__init__.py", "import importlib as il\n_s = il.import_module('subprocess')", "dynamisch"),
    ],
)
def test_eingefuegter_verstoss_wird_gemeldet(tmp_path, datei, einschub, art):
    kopie = tmp_path / "panda_sync"
    shutil.copytree(SRC, kopie)
    ziel = kopie / datei
    ziel.write_text(ziel.read_text(encoding="utf-8") + "\n" + einschub + "\n", encoding="utf-8")
    funde = verstoesse(kopie)
    assert any(f.startswith(datei) and f.endswith(art) for f in funde), funde


# Plan Medien-zweistufig §3: Dienstmodule ohne direkte Netz-, yt-dlp- und Zugangsimporte (M15).

DIENST_MODULE = ("medien/kodierdienst.py", "medien/kodierung.py")
VERBOTEN_IM_DIENST = {"panda_sync.netz.transport", "panda_sync.netz.client", "panda_sync.netz.ytdlp",
                      "panda_sync.geheim.zugang"}


def importe(quelltext: str) -> set[str]:
    namen = set()
    for knoten in ast.walk(ast.parse(quelltext)):
        if isinstance(knoten, ast.Import):
            namen |= {a.name for a in knoten.names}
        elif isinstance(knoten, ast.ImportFrom) and knoten.module:
            namen.add(knoten.module)
            namen |= {f"{knoten.module}.{a.name}" for a in knoten.names}
    return namen


def test_dienstmodule_ohne_netz_ytdlp_und_zugang():
    for rel in DIENST_MODULE:
        assert not importe((SRC / rel).read_text(encoding="utf-8")) & VERBOTEN_IM_DIENST, rel


@pytest.mark.parametrize("einschub", ["from panda_sync.netz.client import PolicyClient",
                                      "from panda_sync.netz import transport", "import panda_sync.netz.ytdlp",
                                      "from panda_sync.geheim.zugang import lade"])
def test_dienstimportregel_erkennt_verstoss(einschub):
    assert importe(einschub) & VERBOTEN_IM_DIENST


# Plan Medien-zweistufig §7.1 (M1): der Sync startet nie ffmpeg.

OHNE_KODIERUNG = ("panda_sync.medien.video", "panda_sync.netz.unterprozess")


def test_sync_und_quellen_ohne_kodierung_und_unterprozess():
    dateien = [SRC / "medien/sync.py", SRC / "medien/kodierung.py", *sorted((SRC / "quellen").rglob("*.py"))]
    for datei in dateien:
        namen = importe(datei.read_text(encoding="utf-8"))
        assert not any(n == m or n.startswith(m + ".") for n in namen for m in OHNE_KODIERUNG), datei
