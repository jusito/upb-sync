"""OD7: the build step reads the commit from `.git` without git (D65, plan ops-diagnostics §4.2)."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/build/read_build_commit.py"
SHA1 = "0123456789abcdef0123456789abcdef01234567"
SHA256 = "89abcdef" * 8
OTHER = "fedcba9876543210fedcba9876543210fedcba98"


def run(*args, command=None, env=None):
    return subprocess.run(command or [sys.executable, "-I", str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, env=env, timeout=30)


def context(tmp_path, head: str | None, *, loose=None, packed=None) -> Path:
    ctx = tmp_path / "ctx"
    git = ctx / ".git"
    (git / "refs/heads").mkdir(parents=True)
    if head is not None:
        (git / "HEAD").write_text(head)
    for name, value in (loose or {}).items():
        (git / name).parent.mkdir(parents=True, exist_ok=True)
        (git / name).write_text(value)
    if packed is not None:
        (git / "packed-refs").write_text(packed)
    return ctx


def commit_of(tmp_path, ctx) -> str:
    out = tmp_path / "out/commit"
    result = run(ctx, out)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    text = out.read_text()
    assert text.endswith("\n") and text.count("\n") == 1
    return text[:-1]


@pytest.mark.parametrize("value", [SHA1, SHA256])
def test_detached_head(tmp_path, value):
    assert commit_of(tmp_path, context(tmp_path, value + "\n")) == value


def test_loose_ref(tmp_path):
    ctx = context(tmp_path, "ref: refs/heads/main\n", loose={"refs/heads/main": SHA1 + "\n"})
    assert commit_of(tmp_path, ctx) == SHA1


def test_only_packed_refs_with_comment_and_peeled_lines(tmp_path):
    packed = (f"# pack-refs with: peeled fully-peeled sorted\n{OTHER} refs/heads/other\n"
              f"{SHA1} refs/heads/feat/x\n^{OTHER}\n{OTHER} refs/tags/v1\n")
    assert commit_of(tmp_path, context(tmp_path, "ref: refs/heads/feat/x\n", packed=packed)) == SHA1


def test_loose_ref_before_packed_refs(tmp_path):
    ctx = context(tmp_path, "ref: refs/heads/main\n", loose={"refs/heads/main": SHA1 + "\n"},
                  packed=f"{OTHER} refs/heads/main\n")
    assert commit_of(tmp_path, ctx) == SHA1


def _git_file(tmp_path):
    ctx = tmp_path / "ctx"
    ctx.mkdir()
    (ctx / ".git").write_text("gitdir: /somewhere/worktrees/x\n")
    return ctx


def _git_missing(tmp_path):
    ctx = tmp_path / "ctx"
    ctx.mkdir()
    return ctx


def _symlink_ref(tmp_path):
    ctx = context(tmp_path, "ref: refs/heads/main\n")
    (tmp_path / "foreign").write_text(SHA1 + "\n")
    (ctx / ".git/refs/heads/main").symlink_to(tmp_path / "foreign")
    return ctx


def _symlink_dir(tmp_path):
    ctx = context(tmp_path, "ref: refs/heads/sub/main\n")
    (tmp_path / "foreign").mkdir()
    (tmp_path / "foreign/main").write_text(SHA1 + "\n")
    (ctx / ".git/refs/heads/sub").symlink_to(tmp_path / "foreign")
    return ctx


UNKNOWN = {
    "git_file": _git_file,
    "git_missing": _git_missing,
    "head_missing": lambda t: context(t, None),
    "head_empty": lambda t: context(t, ""),
    "head_broken": lambda t: context(t, "kaputt\n"),
    "head_dotdot": lambda t: context(t, "ref: refs/../x\n", loose={"x": SHA1 + "\n"}),
    "head_outside_refs": lambda t: context(t, "ref: config\n"),
    "head_double_slash": lambda t: context(t, "ref: refs/heads//main\n", loose={"refs/heads/main": SHA1}),
    "head_too_long": lambda t: context(t, "ref: refs/" + "a" * 252 + "\n"),
    "symlink_ref": _symlink_ref,
    "symlink_ref_dir": _symlink_dir,
    "ref_missing": lambda t: context(t, "ref: refs/heads/main\n", packed=f"{SHA1} refs/heads/other\n"),
    "ref_uppercase": lambda t: context(t, "ref: refs/heads/main\n", loose={"refs/heads/main": SHA1.upper() + "\n"}),
    "ref_41_hex": lambda t: context(t, "ref: refs/heads/main\n", loose={"refs/heads/main": SHA1 + "a\n"}),
    "head_uppercase": lambda t: context(t, SHA1.upper() + "\n"),
    "packed_uppercase": lambda t: context(t, "ref: refs/heads/main\n", packed=f"{SHA1.upper()} refs/heads/main\n"),
}


@pytest.mark.parametrize("case", sorted(UNKNOWN))
def test_missing_or_invalid_git_data_is_unknown(tmp_path, case):
    assert commit_of(tmp_path, UNKNOWN[case](tmp_path)) == "unknown"


@pytest.mark.parametrize("ref", ["refs/heads/main", "refs/heads/feat/secret-branch-name"])
def test_output_is_never_a_ref_name(tmp_path, ref):
    ctx = context(tmp_path, f"ref: {ref}\n", loose={ref: "not a commit\n"})
    out = commit_of(tmp_path, ctx)
    assert out == "unknown" and "refs" not in out


@pytest.mark.parametrize("args", [(), ("one",), ("a", "b", "c")])
def test_wrong_number_of_arguments_exit_4(tmp_path, args):
    result = run(*[tmp_path / a for a in args])
    assert result.returncode == 4 and result.stdout == ""
    assert result.stderr.count("\n") == 1 and str(tmp_path) not in result.stderr


def test_context_not_a_directory_exit_4(tmp_path):
    (tmp_path / "file").write_text("")
    result = run(tmp_path / "file", tmp_path / "out")
    assert result.returncode == 4 and result.stdout == "" and str(tmp_path) not in result.stderr
    assert not (tmp_path / "out").exists()


def test_output_not_writable_exit_4(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root ignoriert Dateirechte")
    ctx = context(tmp_path, SHA1 + "\n")
    (tmp_path / "ro").mkdir(mode=0o555)
    result = run(ctx, tmp_path / "ro/commit")
    assert result.returncode == 4 and result.stdout == "" and str(tmp_path) not in result.stderr
    assert result.stderr.count("\n") == 1


def test_missing_parent_of_the_output_is_created(tmp_path):
    ctx = context(tmp_path, SHA1 + "\n")
    out = tmp_path / "a/b/commit"
    assert (run(ctx, out).returncode, out.read_text()) == (0, SHA1 + "\n")


def test_called_by_its_bare_name(tmp_path):
    """Like `install_ffmpeg.sh` in the Dockerfile: executable bit and an isolating shebang."""
    assert SCRIPT.read_text().splitlines()[0] == "#!/usr/bin/env -S python3 -I"
    assert os.access(SCRIPT, os.X_OK)
    if shutil.which("git") and (ROOT / ".git").exists():
        staged = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-s", "--", str(SCRIPT)],
                                capture_output=True, text=True, check=True).stdout
        assert staged.startswith("100755 ")
    ctx = context(tmp_path, SHA1 + "\n")
    out = tmp_path / "commit"
    env = {"PATH": f"{SCRIPT.parent}:{os.environ.get('PATH', '/usr/bin:/bin')}"}
    result = run(command=["read_build_commit.py", str(ctx), str(out)], env=env)
    assert (result.returncode, result.stdout, result.stderr, out.read_text()) == (0, "", "", SHA1 + "\n")
