"""Plan repo-layout §3, §13 (RL7): the root holds only what belongs there by convention; one folder per service."""

import subprocess

from helpers.paths import ROOT

TOP_LEVEL = {"README.md", "AGENTS.md", "CLAUDE.md", ".gitignore", ".githooks", ".claude", ".python-version",
             "pyproject.toml", "uv.lock", "compose.yaml", "template.env", ".dockerignore", "docs", "packages",
             "services", "scripts", "tests"}
SERVICES = ("sync", "encode-videos", "util")


def tracked():
    return subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True,
                          text=True).stdout.split("\0")[:-1]


def test_root_holds_only_the_conventional_entries():
    assert {path.split("/", 1)[0] for path in tracked()} == TOP_LEVEL


def test_every_service_folder_has_image_ignore_file_and_compose_file():
    files = set(tracked())
    assert {path.split("/")[1] for path in files if path.startswith("services/")} == set(SERVICES)
    for service in SERVICES:
        for name in ("Dockerfile", "Dockerfile.dockerignore", "compose.yaml", "pyproject.toml"):
            assert f"services/{service}/{name}" in files, (service, name)


# Plan repo-layout §9, §13 (RL8): names with the project meaning are gone, apart from the exceptions of §13.1.

OLD_NAMES = ("panda_sync", "panda-sync", "panda-start", "panda-live-check", "panda_data", "panda_logs", "panda_state",
             "panda_submissions", "panda-ffmpeg")
EXEMPT = ("docs/decisions.md", "docs/plans/*.md", "tests/test_english_contracts.py", "tests/test_repository_layout.py",
          "scripts/dev/workspace_moves.toml", "tests/test_move_to_workspace.py")
MARKED = ("docs/spec.md", "README.md")
BEGIN, END = "<!-- rl8-old-names:begin -->", "<!-- rl8-old-names:end -->"
TABLES = ("scripts/dev/english_contracts.toml", "scripts/dev/english_names.toml")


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
    return [name for name in OLD_NAMES if name in text]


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
        inside, heading = False, ""
        for number, line in enumerate(text.splitlines(), 1):
            if line.startswith("## "):
                heading = line
            if BEGIN in line or END in line:
                if rel not in MARKED or (rel == "README.md" and heading != "## Umstieg auf UPB Sync"):
                    found.append(f"{rel}:{number}: marker")
                inside = BEGIN in line
                continue
            if not inside and _old(line):
                found.append(f"{rel}:{number}: {_old(line)}")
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
        "scripts/dev/english_names.toml": '[scope]\npython = ["src/panda_sync"]\n[paths]\n"src/panda_sync/a" = "b"\n',
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert old_name_findings(tmp_path, sorted(files)) == [
        "README.md:2: marker", "README.md:3: marker", "docs/spec.md:4: ['panda_data']", "notes.md:1: marker",
        "notes.md:2: marker", "scripts/dev/english_names.toml: ['panda_sync']", "src/a.py:1: ['panda_sync']"]
