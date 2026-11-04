"""One-time move into the uv workspace (plan repo-layout §11): table-driven `git mv` plus import rewrite."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

TABLE = '''
[paths]
"src/shop/__init__.py" = "packages/core/src/shop_core/__init__.py"
"src/shop/base.py" = "packages/core/src/shop_core/base.py"
"src/shop/net" = "packages/core/src/shop_core/net"
"src/shop/media/__init__.py" = "services/a/src/shop_a/media/__init__.py"
"src/shop/media/job.py" = "services/a/src/shop_a/media/job.py"
"src/shop/media/download.py" = "packages/core/src/shop_core/media/download.py"
"src/shop/media/service.py" = "services/b/src/shop_b/service.py"
"scripts/runtime/init.py" = "services/c/src/shop_c/init.py"
"tests/test_job.py" = "services/a/tests/test_job.py"
'''

FILES = {
    "src/shop/__init__.py": '"""Shop."""\n',
    "src/shop/base.py": "from shop.net import client\nfrom shop.net.client import get\n",
    "src/shop/net/__init__.py": "",
    "src/shop/net/client.py": "def get():\n    return 'shop.net.client:get'\n",
    "src/shop/media/__init__.py": "from shop.media.job import Kind\nfrom shop.media.download import fetch\n",
    "src/shop/media/job.py": "from shop.media import download\nfrom shop import base\nKind = 1\n",
    "src/shop/media/download.py": "import shop.net.client as client\n\n\ndef fetch():\n    return client\n",
    "src/shop/media/service.py": (
        "from shop.media import (\n    download,\n)\n"
        "from shop.media.download import fetch\n"
        "LOCATION = 'shop.media.service:main'\n"),
    "scripts/runtime/init.py": "import os\n",
    "tests/test_job.py": (
        "import shop\n"
        "from shop.media import Kind\n"
        "from shop.media import service\n"
        "\n\ndef test_x(monkeypatch):\n"
        "    monkeypatch.setattr('shop.media.download.fetch', None)\n"
        "    assert shop.__name__ == 'shop'\n"
        "    assert 'src/shop/base.py' and '_shop.base' and 'shopping.base'\n"),
}


def load():
    spec = importlib.util.spec_from_file_location("move_to_workspace", ROOT / "scripts/dev/move_to_workspace.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path):
    for rel, text in FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (tmp_path / "moves.toml").write_text(TABLE, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                    "commit", "-qm", "base"], cwd=tmp_path, check=True)
    return tmp_path


def run(module, repo):
    return module.main(["apply", "--root", str(repo), "--table", str(repo / "moves.toml")])


def read(repo, rel):
    return (repo / rel).read_text(encoding="utf-8")


def test_apply_moves_tracked_files_with_git_mv(repo):
    assert run(load(), repo) == 0
    staged = subprocess.run(["git", "diff", "--cached", "--name-status", "-M"], cwd=repo, check=True,
                            capture_output=True, text=True).stdout
    assert "src/shop/net/client.py\tpackages/core/src/shop_core/net/client.py" in staged
    assert "scripts/runtime/init.py\tservices/c/src/shop_c/init.py" in staged
    assert "tests/test_job.py\tservices/a/tests/test_job.py" in staged
    assert not (repo / "src/shop").exists()


def test_imports_follow_their_module(repo):
    assert run(load(), repo) == 0
    assert read(repo, "packages/core/src/shop_core/base.py") == (
        "from shop_core.net import client\nfrom shop_core.net.client import get\n")
    assert read(repo, "services/a/src/shop_a/media/__init__.py") == (
        "from shop_a.media.job import Kind\nfrom shop_core.media.download import fetch\n")
    assert read(repo, "services/a/src/shop_a/media/job.py") == (
        "from shop_core.media import download\nfrom shop_core import base\nKind = 1\n")
    assert read(repo, "packages/core/src/shop_core/media/download.py").startswith("import shop_core.net.client as client\n")
    service = read(repo, "services/b/src/shop_b/service.py")
    assert service.startswith("from shop_core.media import (\n    download,\n)\nfrom shop_core.media.download import fetch\n")
    assert "LOCATION = 'shop_b.service:main'" in service


def test_strings_follow_and_paths_and_other_names_stay(repo):
    assert run(load(), repo) == 0
    test = read(repo, "services/a/tests/test_job.py")
    assert test.startswith("import shop_core\nfrom shop_a.media import Kind\nfrom shop_b import service\n")
    assert "monkeypatch.setattr('shop_core.media.download.fetch', None)" in test
    assert "assert shop_core.__name__ == 'shop_core'" in test
    assert "'src/shop/base.py' and '_shop.base' and 'shopping.base'" in test
    assert read(repo, "packages/core/src/shop_core/net/client.py") == "def get():\n    return 'shop_core.net.client:get'\n"


def test_import_of_names_from_two_members_is_rejected_without_changes(repo, capsys):
    (repo / "src/shop/base.py").write_text("from shop.media import Kind, download\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    assert run(load(), repo) == 1
    assert "src/shop/base.py:1" in capsys.readouterr().err
    assert (repo / "src/shop/base.py").exists() and not (repo / "packages").exists()
