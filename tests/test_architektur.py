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


def verstoesse(wurzel: Path) -> list[str]:
    funde = []
    for datei in sorted(wurzel.rglob("*.py")):
        rel = datei.relative_to(wurzel).as_posix()
        baum = ast.parse(datei.read_text(encoding="utf-8"), filename=rel)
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
                if (modul in ("shutil", "tempfile") or (modul == "os" and namen & SCHREIB_OS)) \
                        and not _erlaubt_schreiben(rel):
                    art = "schreiben"
            elif isinstance(knoten, ast.Attribute) and isinstance(knoten.value, ast.Name):
                if knoten.value.id == "httpx" and knoten.attr in NETZ_HTTPX:
                    art = "netz"
                if knoten.value.id == "os" and (knoten.attr in PROZESS_OS or knoten.attr.startswith(("exec", "spawn"))):
                    art = "prozess"
                if knoten.value.id == "os" and knoten.attr in SCHREIB_OS and not _erlaubt_schreiben(rel):
                    art = "schreiben"
            elif isinstance(knoten, ast.Call):
                f = knoten.func
                if isinstance(f, ast.Name) and f.id == "print" and rel not in ERLAUBT_PRINT:
                    art = "print"
                if isinstance(f, ast.Name) and f.id == "open" and _schreibmodus(knoten, 1) and not _erlaubt_schreiben(rel):
                    art = "schreiben"
                if isinstance(f, ast.Attribute) and not _erlaubt_schreiben(rel):
                    if f.attr in SCHREIB_METHODEN or (f.attr == "open" and _schreibmodus(knoten, 0)):
                        art = "schreiben"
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
    assert "subprocess.run" in (SRC / "netz" / "unterprozess.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "datei, einschub, art",
    [
        ("netz/client.py", "_x = httpx.Client()", "netz"),
        ("netz/policy.py", "from httpx import Client", "netz"),
        ("quellen/panda.py", "import socket", "netz"),
        ("quellen/paul.py", "import urllib.request", "netz"),
        ("quellen/uni_web.py", "from http import client", "netz"),
        ("netz/client.py", "import subprocess", "prozess"),
        ("quellen/panda.py", "import os\nos.system('true')", "prozess"),
        ("lauf.py", "print('x')", "print"),
        ("quellen/panda.py", "open('/tmp/x', 'w')", "schreiben"),
        ("geheim/zugang.py", "from pathlib import Path\nPath('/tmp/x').write_text('x')", "schreiben"),
        ("netz/kontext.py", "import os\nos.replace('a', 'b')", "schreiben"),
        ("cli.py", "import shutil", "schreiben"),
    ],
)
def test_eingefuegter_verstoss_wird_gemeldet(tmp_path, datei, einschub, art):
    kopie = tmp_path / "panda_sync"
    shutil.copytree(SRC, kopie)
    ziel = kopie / datei
    ziel.write_text(ziel.read_text(encoding="utf-8") + "\n" + einschub + "\n", encoding="utf-8")
    funde = verstoesse(kopie)
    assert any(f.startswith(datei) and f.endswith(art) for f in funde), funde
