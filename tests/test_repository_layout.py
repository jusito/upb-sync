"""Plan repo-layout §3, §13 (RL7): the root holds only what belongs there by convention; one folder per service."""

import subprocess

from helpers.paths import ROOT

TOP_LEVEL = {"README.md", "AGENTS.md", "CLAUDE.md", ".gitignore", ".githooks", ".claude", ".python-version",
             "pyproject.toml", "uv.lock", "compose.yaml", "template.env", ".dockerignore", "docs", "packages",
             "services", "scripts", "tests"}
SERVICES = ("sync", "encode-videos", "util", "calendar-sync", "syncthing", "vpn")
# DS5 (plan device-sync §3.1; D391, like D132), VPN5 (plan vpn §3.2; D433): service folders without a uv member.
WITHOUT_MEMBER = ("syncthing", "vpn")


def tracked():
    return subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True,
                          text=True).stdout.split("\0")[:-1]


def test_root_holds_only_the_conventional_entries():
    assert {path.split("/", 1)[0] for path in tracked()} == TOP_LEVEL


def test_every_service_folder_has_image_ignore_file_and_compose_file():
    files = set(tracked())
    assert {path.split("/")[1] for path in files if path.startswith("services/")} == set(SERVICES)
    for service in SERVICES:
        for name in ("Dockerfile", "Dockerfile.dockerignore", "compose.yaml"):
            assert f"services/{service}/{name}" in files, (service, name)
        assert (f"services/{service}/pyproject.toml" in files) == (service not in WITHOUT_MEMBER), service
    for service in WITHOUT_MEMBER:
        assert not any(path.startswith((f"services/{service}/src/", f"services/{service}/tests/")) for path in files)
    # VPN5 (plan vpn §3.2, §8): image, Compose file, scripts, configuration and the Docker acceptance
    assert {path.split("/")[2] for path in files if path.startswith("services/vpn/")} == {
        "Dockerfile", "Dockerfile.dockerignore", "compose.yaml", "config", "scripts", "acceptance"}


# Plan repo-layout §9, §13 (RL8): names with the project meaning are gone, apart from the exceptions of §13.1.

OLD_ENV = ("PANDA_SOURCE", "PANDA_DRY_RUN", "PANDA_VIDEO_MAX_MIB", "PANDA_ROOT", "PANDA_RUN_ID", "PANDA_CREDENTIALS_FILE",
           "PANDA_CREDENTIALS_FORMAT")
OLD_NAMES = ("panda_sync", "panda-sync", "panda-start", "panda-live-check", "panda_data", "panda_logs", "panda_state",
             "panda_submissions", "panda-ffmpeg", *OLD_ENV, "/srv/panda",
             "panda_ytdlp")  # former ContextVar names `panda_ytdlp_*` (code review RL-R7)
EXEMPT = ("docs/decisions.md", "docs/plans/*.md", "tests/test_english_contracts.py", "tests/test_repository_layout.py",
          "scripts/dev/workspace_moves.toml", "tests/test_move_to_workspace.py")
MARKED = ("docs/spec.md", "README.md")
BEGIN, END = "<!-- rl8-old-names:begin -->", "<!-- rl8-old-names:end -->"
TABLES = ("scripts/dev/english_contracts.toml", "scripts/dev/english_names.toml")
# Line marker (§13.1 item 3): only in the RL12 tests, only on lines whose old names all come from D129/D133.
OLD_ENV_MARKER = "rl8: old-env-name"
OLD_MOUNT_MARKER = "rl8: old-mount-path"
OLD_MOUNT_FILES = ("packages/core/src/upb_sync_core/run.py", "docs/spec.md")
OLD_ENV_FILES = ("test_start_sync.py", "test_cli.py", "test_live_check.py", "test_encoding_service.py",
                 "test_compose_contract.py")


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _old(text):
    """Old names in `text`, regardless of case (code review RL-R5)."""
    return [name for name in OLD_NAMES if name.lower() in text.lower()]


def old_name_findings(root, files):
    """`file:line: names` for every old name outside the exceptions of plan §13.1."""
    import fnmatch
    import tomllib

    found = []
    for rel in files:
        if any(fnmatch.fnmatch(rel, pattern) for pattern in EXEMPT):
            continue
        data = (root / rel).read_bytes()
        if rel in TABLES:
            table = tomllib.loads(data.decode("utf-8"))
            keep = table.get("keep", [])  # [[keep]] in english_contracts.toml; [keep] of names in english_names.toml
            values = [*_strings(table.get("scope", {})), *(k["file"] for k in keep if isinstance(keep, list))]
            found += [f"{rel}: {_old(v)}" for v in values if _old(v)]
            continue
        text = data.decode("utf-8", errors="replace")
        begin, heading, held = None, "", []  # held: findings inside an open range, kept if it never ends
        for number, line in enumerate(text.splitlines(), 1):
            if line.startswith("## "):
                heading = line
            if BEGIN in line or END in line:
                misplaced = rel not in MARKED or (rel == "README.md" and heading != "## Umstieg auf UPB Sync")
                if misplaced or (BEGIN in line) == (begin is not None):  # nested begin or end without begin
                    found.append(f"{rel}:{number}: marker")
                elif BEGIN in line:
                    begin, held = number, []
                else:
                    begin = None
                continue
            if OLD_MOUNT_MARKER in line:
                in_tests = rel.startswith("tests/") or "/tests/" in rel
                checked = rel in OLD_MOUNT_FILES or in_tests and rel.rsplit("/", 1)[-1] in OLD_ENV_FILES + (
                    "test_contract_docs.py",)
                if not (checked and _old(line) == ["/srv/panda"]):
                    found.append(f"{rel}:{number}: {OLD_MOUNT_MARKER}")
                continue
            if OLD_ENV_MARKER in line:
                in_tests = rel.startswith("tests/") or "/tests/" in rel
                if not (in_tests and rel.rsplit("/", 1)[-1] in OLD_ENV_FILES and _old(line)
                        and set(_old(line)) <= set(OLD_ENV)):
                    found.append(f"{rel}:{number}: {OLD_ENV_MARKER}")
                continue
            if _old(line):
                (held if begin is not None else found).append(f"{rel}:{number}: {_old(line)}")
        if begin is not None:
            found += [f"{rel}:{begin}: unterminated marker", *held]
    return found


def test_no_old_project_names_outside_the_exceptions():
    assert old_name_findings(ROOT, tracked()) == []


def test_old_name_and_misplaced_marker_are_reported(tmp_path):
    files = {
        "src/a.py": "import panda_sync\n",
        "docs/plans/x.md": "panda-sync\n",
        "docs/spec.md": f"{BEGIN}\npanda-start\n{END}\npanda_data\n",
        "README.md": f"## Bedienung\n{BEGIN}\n{END}\n## Umstieg auf UPB Sync\n{BEGIN}\npanda_logs\n{END}\n",
        "notes.md": f"{BEGIN}\n{END}\n",
        "services/sync/tests/test_cli.py": "PANDA_ROOT = 1  # rl8: old-env-name\npanda_sync = 1  # rl8: old-env-name\n",
        "services/sync/src/cli.py": "PANDA_ROOT = 1  # rl8: old-env-name\nP = '/srv/panda'  # rl8: old-mount-path\n",
        "packages/core/src/upb_sync_core/run.py": "P = '/srv/panda'  # rl8: old-mount-path\n",
        "scripts/dev/english_names.toml": '[scope]\npython = ["src/panda_sync"]\n[paths]\n"src/panda_sync/a" = "b"\n',
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert old_name_findings(tmp_path, sorted(files)) == [
        "README.md:2: marker", "README.md:3: marker", "docs/spec.md:4: ['panda_data']", "notes.md:1: marker",
        "notes.md:2: marker", "scripts/dev/english_names.toml: ['panda_sync']",
        "services/sync/src/cli.py:1: rl8: old-env-name", "services/sync/src/cli.py:2: rl8: old-mount-path",
        "services/sync/tests/test_cli.py:2: rl8: old-env-name", "src/a.py:1: ['panda_sync']"]


def test_unterminated_marker_is_reported_and_exempts_nothing(tmp_path):
    """Code review RL-R5: a begin marker without end marker is a finding; the lines after it stay checked."""
    files = {"docs/spec.md": f"{BEGIN}\npanda-start\n{END}\n{END}\n{BEGIN}\n{BEGIN}\n/srv/panda\n"}
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert old_name_findings(tmp_path, sorted(files)) == [
        "docs/spec.md:4: marker", "docs/spec.md:6: marker", "docs/spec.md:5: unterminated marker",
        "docs/spec.md:7: ['/srv/panda']"]


def test_old_names_match_case_insensitively(tmp_path):
    """Code review RL-R5 and RL-R7: case does not hide an old name; former internal names count too."""
    files = {"a.py": "X = 'Panda-Sync'\nY = 'PANDA_SYNC'\nZ = '/SRV/PANDA'\nW = 'panda_source'\n"
                     "V = ContextVar('panda_ytdlp_aktiv')\nU = 'panda_routes'\n"}
    (tmp_path / "a.py").write_text(files["a.py"], encoding="utf-8")
    assert old_name_findings(tmp_path, ["a.py"]) == [
        "a.py:1: ['panda-sync']", "a.py:2: ['panda_sync']", "a.py:3: ['/srv/panda']", "a.py:4: ['PANDA_SOURCE']",
        "a.py:5: ['panda_ytdlp']"]


# Code review RL-R2: shared test code lives in tests/helpers/; a member's tests import no test module of another
# member or of tests/.

def _test_roots(root):
    return [root / "tests", *sorted(root.glob("packages/*/tests")), *sorted(root.glob("services/*/tests"))]


def foreign_test_imports(root):
    import ast

    roots = _test_roots(root)
    found = []
    for own in roots[1:]:
        for file in sorted(own.rglob("*.py")):
            names = set()
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    names |= {a.name for a in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    names |= {node.module, *(f"{node.module}.{a.name}" for a in node.names)}
            for name in sorted(n for n in names if n.split(".")[0] != "helpers"):
                path = name.replace(".", "/")
                where = [r for r in roots if (r / f"{path}.py").is_file() or (r / path / "__init__.py").is_file()]
                if where and own not in where:
                    found.append(f"{file.relative_to(root).as_posix()}: {name}")
    return found


def test_member_tests_import_no_test_modules_of_other_members():
    assert foreign_test_imports(ROOT) == []


def test_foreign_test_import_is_reported(tmp_path):
    files = {
        "packages/core/tests/a/test_x.py": "from b.test_y import z\nfrom a.test_w import v\nimport helpers.paths\n",
        "packages/core/tests/a/test_w.py": "v = 1\n",
        "services/s/tests/b/test_y.py": "z = 1\n",
        "services/s/tests/test_u.py": "from test_t import t\n",
        "tests/test_t.py": "from b.test_y import z\nt = 1\n",
        "tests/helpers/paths.py": "",
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert foreign_test_imports(tmp_path) == ["packages/core/tests/a/test_x.py: b.test_y",
                                              "services/s/tests/test_u.py: test_t"]
