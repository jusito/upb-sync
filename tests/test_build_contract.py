"""OD8: image contract of the build ID (D65, plan ops-diagnostics §4.2): only the commit file reaches the image."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
IGNORE = [line.strip() for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
          if line.strip() and not line.startswith("#")]


def _instructions():
    """Dockerfile instructions with joined continuation lines, without comments."""
    joined = re.sub(r"\\\n", " ", DOCKERFILE)
    return [line.strip() for line in joined.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def _stages():
    stages, current = {}, None
    for line in _instructions():
        m = re.fullmatch(r"FROM\s+\S+\s+AS\s+(\S+)", line)
        if m:
            current = m.group(1)
            stages[current] = []
        elif current is not None:
            stages[current].append(line)
    return stages


def test_dockerignore_admits_from_git_only_head_refs_and_packed_refs():
    assert IGNORE[0] == "*"
    assert [p for p in IGNORE if ".git" in p] == ["!.git/HEAD", "!.git/refs/", "!.git/packed-refs"]
    assert "!scripts/build/read_build_commit.py" in IGNORE
    # The .env exclusions stay last, so no later exception re-admits an operator file.
    assert IGNORE[-2:] == ["**/*.env*", "**/.env*"]


def test_build_info_stage_reads_the_commit_from_a_bind_mounted_context():
    (run,) = [line for line in _stages()["build-info"] if line.startswith("RUN")]
    assert "--mount=type=bind,source=.,target=/context" in run
    assert ("--mount=type=bind,source=scripts/build/read_build_commit.py,"
            "target=/usr/local/bin/read_build_commit.py") in run
    assert run.endswith("read_build_commit.py /context /build-info/commit;")
    assert re.search(r"^FROM \$\{PYTHON_IMAGE\} AS build-info$", DOCKERFILE, re.M)


def test_runtime_copies_only_the_commit_file_from_build_info_last_before_user():
    runtime = _stages()["runtime"]
    copies = [line for line in runtime if "build-info" in line]
    assert copies == ["COPY --from=build-info /build-info/commit /usr/local/share/panda-sync/build-commit"]
    assert runtime[runtime.index(copies[0]) + 1] == "USER panda"
    files = [line for line in runtime if line.split()[0] in ("COPY", "ADD")]
    assert files[-1] == copies[0]


def test_no_stage_copies_git_and_only_build_info_mounts_the_whole_context():
    for name, lines in _stages().items():
        for line in lines:
            if line.split()[0] in ("COPY", "ADD"):
                assert ".git" not in line and not re.search(r"\s\.\s", line), (name, line)
            if "source=.," in line:
                assert name == "build-info", name
