"""Architecture tests (AST, plan step 10).

- network access only in `net/transport.py`
- subprocesses only in `net/subprocesses.py`
- `print` only in `cli.py`
- writing file access only in `ablage/` and `output/log.py`; reading `open` everywhere
- the rules hold in the `src/` package of every workspace member (plan repo-layout RL3); the core imports no
  service package, and service packages do not import each other (RL2)
"""

import ast
import re
import shutil
from pathlib import Path

import pytest

from helpers.paths import CALENDAR_SYNC, CORE, ENCODE_VIDEOS, ROOT, SYNC, UTIL

PACKAGES = sorted([*ROOT.glob("packages/*/src/*"), *ROOT.glob("services/*/src/*")])

NET_MODULE = {"socket", "urllib.request", "http.client", "httpcore", "requests", "urllib3", "aiohttp", "ssl"}
NET_HTTPX = {"Client", "AsyncClient", "HTTPTransport", "AsyncHTTPTransport",
              "get", "post", "put", "patch", "delete", "head", "options", "request", "stream"}
PROCESS_MODULE = {"subprocess", "pty", "multiprocessing"}
PROCESS_OS = {"system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp"}
WRITE_METHODS = {"write_text", "write_bytes", "mkdir", "unlink", "rename", "touch", "symlink_to",
                    "hardlink_to", "chmod", "rmdir"}
WRITE_OS = {"replace", "rename", "renames", "remove", "unlink", "mkdir", "makedirs", "rmdir", "removedirs",
              "symlink", "link", "chmod", "chown", "truncate", "open", "mkfifo", "mknod"}

# Allowances name the member package (code review RL-R4): the same file name in another member gets none.
ALLOWED_NET = {"upb_sync_core/net/transport.py"}
ALLOWED_PROCESS = {"upb_sync_core/net/subprocesses.py", "upb_sync/scheduler.py"}  # plan scheduler §4.4
ALLOWED_PRINT = {"upb_sync/cli.py", "upb_sync_util/initialize_storage.py", "upb_sync_util/validate_env.py"}
YTDLP = "upb_sync_core/net/ytdlp.py"


def _write_allowed(where: str) -> bool:
    # initialize_storage.py (util image) creates the storage roots as a one-shot root job before every service
    # console.py writes the console file of a service below logs/<service>/ (plan operator-config §6.1)
    # paul_diagnosis.py writes the scrubbed anonymous C2 page below logs/paul/ (plan paul-c2-denied, D555)
    return where.startswith("upb_sync_core/storage/") or where in ("upb_sync_core/output/log.py",
                                                                   "upb_sync_core/output/console.py",
                                                                   "upb_sync_core/output/paul_diagnosis.py",
                                                                   "upb_sync_util/initialize_storage.py")


def _package_of(rel: str) -> Path:
    (package,) = [p for p in PACKAGES if (p / rel).is_file()]
    return package


def _module(name: str) -> str:
    return name.split(".")[0] if name.split(".")[0] in {"socket", "subprocess", "httpcore", "pty", "ssl"} else name


def _write_mode(call: ast.Call, position: int) -> bool:
    mode = call.args[position] if len(call.args) > position else next(
        (k.value for k in call.keywords if k.arg == "mode"), None)
    if mode is None:
        return False
    if not (isinstance(mode, ast.Constant) and isinstance(mode.value, str)):
        return True  # not checkable: treat as writing
    return any(z in mode.value for z in "wax+")


def _aliases(tree: ast.AST) -> dict[str, str]:
    """`import httpx as hx` → {"hx": "httpx"}; `import os.path` → {"os": "os"}."""
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
                else:
                    aliases[alias.name.split(".")[0]] = alias.name.split(".")[0]
    return aliases


def violations(root: Path) -> list[str]:
    findings = []
    for file in sorted(root.rglob("*.py")):
        rel = file.relative_to(root).as_posix()
        where = f"{root.name}/{rel}"
        tree = ast.parse(file.read_text(encoding="utf-8"), filename=rel)
        aliases = _aliases(tree)

        def resolved(name: ast.expr) -> str | None:
            return aliases.get(name.id, name.id) if isinstance(name, ast.Name) else None

        for node in ast.walk(tree):
            kind = None
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if _module(alias.name) in NET_MODULE or alias.name.startswith("urllib.request"):
                        kind = "net"
                    if alias.name.split(".")[0] in PROCESS_MODULE:
                        kind = "prozess"
                    if alias.name in ("shutil", "tempfile") and not _write_allowed(where):
                        kind = "schreiben"
            elif isinstance(node, ast.ImportFrom):
                module_name = node.module or ""
                names = {a.name for a in node.names}
                if _module(module_name) in NET_MODULE or (module_name == "urllib" and "request" in names) \
                        or (module_name == "http" and "client" in names) or (module_name == "httpx" and names & NET_HTTPX):
                    kind = "net"
                if module_name.split(".")[0] in PROCESS_MODULE or (module_name == "os" and names & PROCESS_OS):
                    kind = "prozess"
                if module_name == "sys" and "addaudithook" in names and where != YTDLP:
                    kind = "audit"
                if module_name == "os" and "memfd_create" in names and where != "upb_sync_core/net/subprocesses.py":
                    kind = "memfd"
                if (module_name in ("shutil", "tempfile") or (module_name == "os" and names & WRITE_OS)) \
                        and not _write_allowed(where):
                    kind = "schreiben"
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                m = resolved(node.value)
                if m == "httpx" and node.attr in NET_HTTPX:
                    kind = "net"
                if m == "os" and (node.attr in PROCESS_OS or node.attr.startswith(("exec", "spawn"))):
                    kind = "prozess"
                if m == "os" and node.attr in WRITE_OS and not _write_allowed(where):
                    kind = "schreiben"
                if m == "importlib" and node.attr == "import_module":
                    kind = "dynamisch"
                if m == "builtins" and node.attr == "print" and where not in ALLOWED_PRINT:
                    kind = "print"
            elif isinstance(node, ast.Call):
                f = node.func
                if isinstance(f, ast.Name) and f.id == "print" and where not in ALLOWED_PRINT:
                    kind = "print"
                if isinstance(f, ast.Name) and f.id == "__import__":
                    kind = "dynamisch"
                if isinstance(f, ast.Name) and f.id == "open" and _write_mode(node, 1) and not _write_allowed(where):
                    kind = "schreiben"
                if isinstance(f, ast.Attribute) and not _write_allowed(where):
                    if f.attr in WRITE_METHODS or (f.attr == "open" and _write_mode(node, 0)):
                        kind = "schreiben"
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                module = ([a.name for a in node.names] if isinstance(node, ast.Import)
                          else [node.module or ""])
                if any(m.split(".")[0] == "yt_dlp" for m in module) and where != YTDLP:
                    kind = "ytdlp"
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                m = resolved(node.value)
                if m == "sys" and node.attr == "addaudithook" and where != YTDLP:
                    kind = "audit"
                if m == "os" and node.attr == "memfd_create" and where != "upb_sync_core/net/subprocesses.py":
                    kind = "memfd"
            if kind == "net" and where in ALLOWED_NET or kind == "prozess" and where in ALLOWED_PROCESS:
                continue
            if kind:
                findings.append(f"{rel}:{node.lineno}: {kind}")
    return findings


def test_architecture_respected():
    assert PACKAGES == sorted([CORE, SYNC, ENCODE_VIDEOS, UTIL, CALENDAR_SYNC])
    assert {p.name: violations(p) for p in PACKAGES} == {p.name: [] for p in PACKAGES}


def test_allowed_sites_use_their_right():
    # Otherwise the test checks nothing: the allowed modules must really contain the patterns
    transport = (CORE / "net" / "transport.py").read_text(encoding="utf-8")
    assert "httpx.HTTPTransport" in transport
    assert "subprocess.Popen" in (CORE / "net" / "subprocesses.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "file, insertion, kind",
    [
        ("net/client.py", "_x = httpx.Client()", "net"),
        ("events/panda.py", "import socket", "net"),
        ("events/ics.py", "from httpx import Client", "net"),
        ("events/store.py", "open('/tmp/x', 'w')", "schreiben"),
        ("events/store.py", "from pathlib import Path\nPath('/tmp/x').write_text('x')", "schreiben"),
        ("net/policy.py", "from httpx import Client", "net"),
        ("sources/panda/__init__.py", "import socket", "net"),
        ("sources/paul.py", "import urllib.request", "net"),
        ("sources/uni_web.py", "from http import client", "net"),
        ("net/client.py", "import subprocess", "prozess"),
        ("sources/panda/__init__.py", "import os\nos.system('true')", "prozess"),
        ("sources/panda/__init__.py", "import yt_dlp", "ytdlp"),
        ("sources/panda/__init__.py", "from yt_dlp import YoutubeDL", "ytdlp"),
        ("net/client.py", "import sys\nsys.addaudithook(lambda *a: None)", "audit"),
        ("net/client.py", "from sys import addaudithook as hook", "audit"),
        ("net/client.py", "import os\nos.memfd_create('x')", "memfd"),
        ("net/client.py", "from os import memfd_create as memfd", "memfd"),
        ("run.py", "print('x')", "print"),
        ("sources/panda/__init__.py", "open('/tmp/x', 'w')", "schreiben"),
        ("secret/credentials.py", "from pathlib import Path\nPath('/tmp/x').write_text('x')", "schreiben"),
        ("net/context.py", "import os\nos.replace('a', 'b')", "schreiben"),
        ("cli.py", "import shutil", "schreiben"),
        # import aliases and dynamic imports
        ("net/client.py", "import httpx as hx\n_x = hx.Client()", "net"),
        ("net/policy.py", "import httpx as hx\n_x = hx.get('https://example.org/')", "net"),
        ("sources/panda/__init__.py", "import os as o\no.system('true')", "prozess"),
        ("sources/paul.py", "import os as o\no.execv('/bin/true', ['true'])", "prozess"),
        ("net/context.py", "import os as o\no.replace('a', 'b')", "schreiben"),
        ("run.py", "import builtins as b\nb.print('x')", "print"),
        ("run.py", "import builtins as b\nb.open('/tmp/x', 'w')", "schreiben"),
        ("sources/panda/__init__.py", "_s = __import__('socket')", "dynamisch"),
        ("sources/panda/__init__.py", "import importlib\n_s = importlib.import_module('socket')", "dynamisch"),
        ("sources/panda/__init__.py", "import importlib as il\n_s = il.import_module('subprocess')", "dynamisch"),
        # every member (RL3)
        ("encoding_service.py", "import socket", "net"),
        ("video.py", "import subprocess", "prozess"),
        ("initialize_storage.py", "import socket", "net"),
    ],
)
def test_inserted_violation_is_reported(tmp_path, file, insertion, kind):
    package = _package_of(file)
    copy_item = tmp_path / package.name
    shutil.copytree(package, copy_item)
    destination = copy_item / file
    destination.write_text(destination.read_text(encoding="utf-8") + "\n" + insertion + "\n", encoding="utf-8")
    findings = violations(copy_item)
    assert any(f.startswith(file) and f.endswith(kind) for f in findings), findings


# Plan Medien-zweistufig §3: service modules without direct net, yt-dlp and credential imports (M15).

SERVICE_MODULE = (ENCODE_VIDEOS / "encoding_service.py", CORE / "media" / "encoding.py")
FORBIDDEN_IN_SERVICE = {"upb_sync_core.net.transport", "upb_sync_core.net.client", "upb_sync_core.net.ytdlp",
                      "upb_sync_core.secret.credentials"}


def imports(source_text: str) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(source_text)):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names |= {f"{node.module}.{a.name}" for a in node.names}
    return names


def test_service_modules_without_net_ytdlp_and_credentials():
    for file in SERVICE_MODULE:
        assert not imports(file.read_text(encoding="utf-8")) & FORBIDDEN_IN_SERVICE, file


@pytest.mark.parametrize("insertion", ["from upb_sync_core.net.client import PolicyClient",
                                      "from upb_sync_core.net import transport", "import upb_sync_core.net.ytdlp",
                                      "from upb_sync_core.secret.credentials import load"])
def test_service_import_rule_detects_violation(insertion):
    assert imports(insertion) & FORBIDDEN_IN_SERVICE


# Plan Medien-zweistufig §7.1 (M1): the sync never starts ffmpeg.

WITHOUT_ENCODING = ("upb_sync_encode_videos.video", "upb_sync_core.net.subprocesses")


def test_sync_and_sources_without_encoding_and_subprocess():
    sources = sorted((SYNC / "sources").rglob("*.py"))
    assert len(sources) >= 10  # the scan must reach the real source modules, never an empty directory
    files = [SYNC / "media/sync.py", CORE / "media/encoding.py", *sources]
    for file in files:
        names = imports(file.read_text(encoding="utf-8"))
        assert not any(n == m or n.startswith(m + ".") for n in names for m in WITHOUT_ENCODING), file


def test_only_the_encoding_service_imports_encoder_settings():
    """Plan ops-diagnostics §3 (OD6): the sync reads no VIDEO_* variable."""
    files = sorted(file for package in PACKAGES for file in package.rglob("*.py"))
    importers = [file.relative_to(ROOT).as_posix() for file in files
                 if any(n == "upb_sync_encode_videos.encoder_settings" or n.startswith("upb_sync_encode_videos.encoder_settings.")
                        for n in imports(file.read_text(encoding="utf-8")))]
    assert importers == ["services/encode-videos/src/upb_sync_encode_videos/encoding_service.py"]
    readers = [file.relative_to(ROOT).as_posix() for file in files
               for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
               if isinstance(node, ast.Constant) and node.value in ("VIDEO_PRESET", "VIDEO_THREADS")]
    # env_checks.py holds the shared check of every variable for validate-env (plan calendar-sync §3b); the sync
    # asks it only for its own names (test_start_sync.py), so it still reads no encoder setting.
    assert set(readers) == {"services/encode-videos/src/upb_sync_encode_videos/encoder_settings.py",
                            "packages/core/src/upb_sync_core/env_checks.py"}


# Plan repo-layout §5.3 (RL2): the core imports no service package; service packages do not import each other.

def boundary_violations(packages: list[Path]) -> list[str]:
    names = {p.name for p in packages}
    findings = []
    for package in packages:
        allowed = {package.name} if package.name == "upb_sync_core" else {package.name, "upb_sync_core"}
        for file in sorted(package.rglob("*.py")):
            for name in sorted(imports(file.read_text(encoding="utf-8"))):
                top = name.split(".")[0]
                if top in names and top not in allowed:
                    findings.append(f"{package.name}/{file.relative_to(package).as_posix()}: {top}")
    return findings


def test_import_boundaries_between_members():
    assert boundary_violations(PACKAGES) == []


@pytest.mark.parametrize("file, insertion, target", [
    ("run.py", "from upb_sync import cli", "upb_sync"),
    ("media/download.py", "import upb_sync_encode_videos.video", "upb_sync_encode_videos"),
    ("cli.py", "from upb_sync_encode_videos import encoding_service", "upb_sync_encode_videos"),
    ("encoding_service.py", "from upb_sync.media import job", "upb_sync"),
    ("initialize_storage.py", "import upb_sync", "upb_sync"),
])
def test_inserted_import_across_members_is_reported(tmp_path, file, insertion, target):
    copies = []
    for package in PACKAGES:
        shutil.copytree(package, tmp_path / package.name)
        copies.append(tmp_path / package.name)
    destination = tmp_path / _package_of(file).name / file
    destination.write_text(destination.read_text(encoding="utf-8") + "\n" + insertion + "\n", encoding="utf-8")
    assert f"{_package_of(file).name}/{file}: {target}" in boundary_violations(copies)


@pytest.mark.parametrize("file, insertion, kind", [
    ("cli.py", "print('x')", "print"),
    ("initialize_storage.py", "print('x')", "print"),
    ("initialize_storage.py", "open('/tmp/x', 'w')", "schreiben"),
    ("storage/x.py", "open('/tmp/x', 'w')", "schreiben"),
    ("output/log.py", "open('/tmp/x', 'w')", "schreiben"),
    ("net/transport.py", "import socket", "net"),
    ("net/subprocesses.py", "import subprocess", "prozess"),
    ("net/ytdlp.py", "import yt_dlp", "ytdlp"),
])
def test_allowances_hold_only_in_their_member(tmp_path, file, insertion, kind):
    """Code review RL-R4: an allowed file name in another member package gets no allowance."""
    destination = tmp_path / "upb_sync_other" / file
    destination.parent.mkdir(parents=True)
    destination.write_text(insertion + "\n", encoding="utf-8")
    assert violations(tmp_path / "upb_sync_other") == [f"{file}:1: {kind}"]


# Plan calendar-sync §2 (CS16): the calendar service imports neither the sources, media, deadlines nor the IMT loader;
# the sync never imports the calendar service.

CALENDAR_FORBIDDEN = ("upb_sync", "upb_sync_encode_videos", "upb_sync_util", "upb_sync_core.secret.credentials",
                      "upb_sync_core.media", "upb_sync_core.net.ytdlp", "upb_sync_core.net.subprocesses")


def test_calendar_service_import_rules_cs16():
    files = sorted(CALENDAR_SYNC.rglob("*.py"))
    assert len(files) >= 7
    for file in files:
        names = imports(file.read_text(encoding="utf-8"))
        assert not any(n == m or n.startswith(m + ".") for n in names for m in CALENDAR_FORBIDDEN), file
    for package in (SYNC, ENCODE_VIDEOS, UTIL, CORE):
        for file in package.rglob("*.py"):
            assert not any(n.split(".")[0] == "upb_sync_calendar_sync" for n in imports(file.read_text(encoding="utf-8")))


# Plan user-decisions §3.1, UD12 (D154): no code, Compose file or template knows a submissions/ root any more. Allowed
# are the Moodle names (`assignsubmission_*`, workshop labels), plan references, the retired manifest sections and
# the D154 explanations.
_SUBMISSIONS_ALLOWED = re.compile(
    r"assignsubmission|usersubmissions|submissionstatus|submissions (open|close)|quiz-submissions|RETIRED_SECTIONS|D154"
    r"")


def test_no_submissions_root_in_code_compose_or_templates_ud12():
    files = [*(ROOT / "packages").glob("*/src/**/*.py"), *(ROOT / "services").glob("*/src/**/*.py"),
             *(ROOT / "services").glob("*/scripts/*.py"), *(ROOT / "services").glob("*/compose.yaml"),
             *(ROOT / "docs/examples").glob("*"), ROOT / "template.env"]
    found = [f"{path.relative_to(ROOT)}:{n}" for path in files if path.is_file()
             for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
             if "submissions" in line.lower() and not _SUBMISSIONS_ALLOWED.search(line)]
    assert found == []


# Plan operator-config §6.3 (D176, Codex review round 2): no own code writes to stderr past the checked line.

STDERR_ALLOWED_FILES = {"upb_sync_core/output/log.py", "upb_sync_core/output/console.py"}
STDERR_ALLOWED_FUNCTIONS = {("upb_sync_util/validate_env.py", "emit")}
# the one fixed line of initialize-storage, a pure string literal (it runs as root before any log, D121)
STDERR_LITERAL_PRINT = {("upb_sync_util/initialize_storage.py",
                         '{"level":"error","error":"directory_not_writable","step":"initialize_storage"}')}
_LOGGING_FORBIDDEN = {"StreamHandler", "basicConfig"}


def _stderr_kind(node, resolved) -> str | None:
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        m = resolved(node.value)
        if m == "sys" and node.attr in ("stderr", "__stderr__"):
            return "stderr"
        if m == "traceback" and node.attr.startswith("print_"):
            return "traceback"
        if m == "logging" and node.attr in _LOGGING_FORBIDDEN:
            return "logging"
        if m == "faulthandler" and node.attr == "enable":
            return "faulthandler"
    if isinstance(node, ast.ImportFrom):
        names = {a.name for a in node.names}
        if node.module == "sys" and names & {"stderr", "__stderr__"}:
            return "stderr"
        if node.module == "traceback" and any(n.startswith("print_") for n in names):
            return "traceback"
        if node.module == "logging" and names & _LOGGING_FORBIDDEN:
            return "logging"
        if node.module == "faulthandler" and "enable" in names:
            return "faulthandler"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) \
            and resolved(node.func.value) == "os" and node.func.attr == "write" and node.args \
            and isinstance(node.args[0], ast.Constant) and node.args[0].value == 2:
        return "stderr"
    return None


def _literal_print(node) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print" \
        and len(node.args) == 1 and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)


def stderr_findings(roots) -> list[str]:
    """Every unchecked write to stderr in `roots` (`<member>/src/<package>` or `services/*/scripts`), via `ast`."""
    findings = []
    for root in roots:
        for file in sorted(root.rglob("*.py")):
            where = f"{root.name}/{file.relative_to(root).as_posix()}"
            if where in STDERR_ALLOWED_FILES:
                continue
            tree = ast.parse(file.read_text(encoding="utf-8"))
            aliases = _aliases(tree)

            def resolved(name):
                return aliases.get(name.id, name.id)
            allowed = set()
            for function in ast.walk(tree):
                if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) and \
                        (where, function.name) in STDERR_ALLOWED_FUNCTIONS:
                    allowed |= {id(n) for n in ast.walk(function)}
                if _literal_print(function) and (where, function.args[0].value) in STDERR_LITERAL_PRINT:
                    allowed |= {id(n) for n in ast.walk(function)}
            for node in ast.walk(tree):
                kind = _stderr_kind(node, resolved)
                if kind and id(node) not in allowed:
                    findings.append(f"{where}:{node.lineno}: {kind}")
    return findings


STDERR_ROOTS = [*PACKAGES, *sorted(ROOT.glob("services/*/scripts"))]


def test_no_unchecked_stderr_writes():
    assert stderr_findings(STDERR_ROOTS) == []


def test_stderr_allowances_are_used():
    """Positive file: the allowed sites really write to stderr; otherwise the rule checks nothing."""
    assert "sys.stderr" in (CORE / "output" / "log.py").read_text(encoding="utf-8")
    assert "def emit" in (UTIL / "validate_env.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("insertion, kind", [
    ("import sys\nsys.stderr.write('x')", "stderr"),
    ("import sys\nprint('x', file=sys.stderr)", "stderr"),
    ("import os\nos.write(2, b'x')", "stderr"),
    ("import traceback\ntraceback.print_exc()", "traceback"),
    ("from traceback import print_exception", "traceback"),
    ("import logging\nlogging.basicConfig()", "logging"),
    ("import logging as l\nl.getLogger().addHandler(l.StreamHandler())", "logging"),
    ("import faulthandler\nfaulthandler.enable()", "faulthandler"),
    ("from sys import stderr", "stderr"),
])
def test_inserted_stderr_write_is_reported(tmp_path, insertion, kind):
    """Negative file: an inserted write in an own module, in a script, and beside the allowed function."""
    for package, file in ((CORE, "run.py"), (UTIL, "validate_env.py"), (UTIL, "initialize_storage.py")):
        copy_item = tmp_path / package.name
        shutil.rmtree(copy_item, ignore_errors=True)
        shutil.copytree(package, copy_item)
        destination = copy_item / file
        destination.write_text(destination.read_text(encoding="utf-8") + "\n" + insertion + "\n", encoding="utf-8")
        findings = stderr_findings([copy_item])
        assert any(f.startswith(f"{package.name}/{file}") and f.endswith(kind) for f in findings), findings


def test_deletion_phase_removes_only_regular_files_and_empty_folders_del2():
    """Plan deletion §3.2 (DEL2, D281): the deletion phase never calls `Storage.delete` (`rmtree`) and no other
    removal than `delete_file`, `remove_empty_folder`, `delete_part` and `delete_state`."""
    tree = ast.parse((SYNC / "deletion.py").read_text(encoding="utf-8"))
    called = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not called & {"delete", "rmtree", "unlink", "remove", "rmdir", "removedirs", "rename", "replace"}
    assert "shutil" not in names and "os" not in names
    assert {"delete_file", "remove_empty_folder"} <= called


# Plan scheduler §4.8 (SCH11): the scheduler signs in nowhere and starts nothing but `upb-sync-start`.

SCHEDULER_MODULES = (SYNC / "scheduler.py", SYNC / "schedule_plan.py")


def test_scheduler_imports_neither_credentials_nor_net_sch11():
    for file in SCHEDULER_MODULES:
        names = imports(file.read_text(encoding="utf-8"))
        assert not any(n == m or n.startswith(m + ".") for n in names
                       for m in ("upb_sync_core.secret.credentials", "upb_sync_core.net", "httpx", "socket")), file
    assert not imports((SYNC / "schedule_plan.py").read_text(encoding="utf-8")) & {"subprocess", "os", "time"}


def process_starts(text: str) -> list[str]:
    """Every call that starts a process in `text`, as `function(first argument)` for literal arguments."""
    found = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in (
                "Popen", "run", "call", "check_call", "check_output", "execvp", "execv", "execve", "execvpe",
                "spawnv", "posix_spawn", "posix_spawnp", "system", "popen"):
            first = ast.unparse(node.args[0]) if node.args else ""
            found.append(f"{node.func.attr}({first})")
    return found


def test_scheduler_starts_only_upb_sync_start_sch11():
    starts = process_starts((SYNC / "scheduler.py").read_text(encoding="utf-8"))
    assert sorted(starts) == ["Popen(args)", "execvp(START)"]
    assert 'START = "upb-sync-start"' in (SYNC / "scheduler.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("insertion", ["subprocess.run(['sh'])", "os.execvp('sh', ['sh'])", "os.system('x')"])
def test_inserted_process_start_is_found(insertion):
    assert process_starts(insertion)
