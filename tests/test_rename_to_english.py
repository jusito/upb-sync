"""Codemod scripts/dev/rename_to_english.py: table-driven, deterministic, idempotent."""

import importlib.util
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

NAMES = '''
[scope]
python = ["src", "tests"]
text = ["docs/*.md", "pyproject.toml"]
exclude = []
module_roots = ["src", "tests"]
first_party = ["shop", "hilfsmittel"]
path_prefixes = ["", "src/", "src/shop/", "tests/"]

[paths]
"src/shop/lager" = "storage"
"src/shop/lager/pfade.py" = "paths.py"
"tests/hilfsmittel" = "helpers"
"tests/lager" = "storage"
"tests/lager/test_pfade.py" = "test_paths.py"
"src/shop/kurs.py" = "course.py"

[identifiers]
lager = "storage"
pfade = "paths"
hilfsmittel = "helpers"
schreibe = "write"
Datei = "File"
datei = "file"
inhalt = "content"
_intern = "_internal"
fall = "case"
quelle = "source"
melde = "report"
ereignis = "event"
test_schreibe_datei = "test_write_file"

[keep]
kurs = { proposal = "course", reason = "serialized field" }

[protected_keywords]
calls = ["ereignis", "dict"]

[[strings]]
file = "src/shop/kasse.py"
old = "lager"
new = "storage"

[[embedded_code]]
file = "src/shop/kasse.py"
marker = "from shop"

[[strings]]
file = "src/shop/kasse.py"
old = ":_intern"
new = ":_internal"
'''

WORDS = '''
[german]
lager = "storage"
pfade = "paths"
hilfsmittel = "helpers"
schreibe = "write"
datei = "file"
inhalt = "content"
intern = "internal"
fall = "case"
quelle = "source"
melde = "report"
kurs = "course"
ereignis = "event"
neu = "new"
zeile = "line"

[english]
words = ["shop", "test", "storage", "paths", "helpers", "write", "file", "content", "internal",
         "case", "source", "report", "course", "event", "self", "log", "name", "x", "y", "value",
         "path", "init", "main", "kasse", "a", "monkeypatch", "parametrize", "pytest", "mark",
         "getattr", "hasattr", "all", "str", "import", "assert", "obj", "level", "info", "print",
         "slots", "dataclass", "dataclasses", "new", "line", "src", "tests", "setattr", "conftest", "user", "options", "extra", "pop", "get", "code", "dict"]
'''

FILES = {
    "src/shop/__init__.py": "",
    "src/shop/lager/__init__.py": "from shop.lager.pfade import schreibe\n\n__all__ = ['schreibe']\n",
    "src/shop/lager/pfade.py": '''\
        """Writes via `shop.lager.pfade:schreibe`, see src/shop/lager/pfade.py."""


        class Datei:
            __slots__ = ("inhalt",)

            def __init__(self, inhalt):
                self.inhalt = inhalt  # shop.lager.pfade keeps it


        def schreibe(datei, *, log=None, kurs=None):
            if log is not None:
                log.ereignis(quelle="shop", kurs=kurs)
            return {"datei": datei.inhalt, "inhalt": "schreibe"}
        ''',
    "src/shop/kasse.py": '''\
        from shop import lager
        from shop.lager import pfade
        from shop.lager.pfade import Datei as D, schreibe


        def _intern(quelle):
            return getattr(quelle, "inhalt"), hasattr(quelle, "_intern"), "lager", f"{quelle!r}:_intern"


        def melde():
            return lager.schreibe(D(pfade.Datei("x"))), "shop.lager.pfade:schreibe", "lager/pfade.py"


        CODE = """from shop.lager import pfade
        pfade.schreibe(quelle zwei, 'shop.lager.pfade')"""


        def options(**extra):
            return extra.pop("quelle", None), extra.get("inhalt"), extra["fall"], "datei" in extra, {"fall": 1}, dict(inhalt=1)
        ''',
    "tests/hilfsmittel/__init__.py": "",
    "tests/hilfsmittel/fabrik.py": "def datei():\n    return 1\n",
    "tests/lager/test_pfade.py": '''\
        import pytest

        from hilfsmittel.fabrik import datei
        from shop.lager import pfade


        @pytest.mark.parametrize("fall,inhalt", [(1, 2)])
        def test_schreibe_datei(monkeypatch, fall, inhalt):
            monkeypatch.setattr("shop.lager.pfade.schreibe", lambda *a, **k: None)
            monkeypatch.setattr(pfade, "schreibe", lambda *a, **k: None)
            assert datei() == 1
        ''',
    "tests/conftest.py": "from lager.test_pfade import test_schreibe_datei\n",
    "docs/notes.md": "See `shop.lager.pfade`, src/shop/lager/pfade.py and lager/pfade.py; keep lager/ prose.\n",
    "docs/tests.md": "Tests: lager/test_pfade.py, pfade.py and test_pfade.py::test_schreibe_datei; planned: src/shop/lager/plan.py, lager/plan.py.\n",
    "pyproject.toml": '[project.scripts]\nshop-write = "shop.lager.pfade:schreibe"\n',
    "src/shop/kurs.py": "def x():\n    return 1\n",
    "src/shop/user.py": "from shop import kurs\n\n\ndef f(obj):\n    return kurs.x(), obj.kurs\n",
    "src/shop/user2.py": "from shop import course as kurs\n\n\ndef g():\n    return kurs.x()\n",
}


def load():
    spec = importlib.util.spec_from_file_location("rename_to_english", ROOT / "scripts/dev/rename_to_english.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path):
    for rel, text in FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
    (tmp_path / "names.toml").write_text(NAMES, encoding="utf-8")
    (tmp_path / "words.toml").write_text(WORDS, encoding="utf-8")
    return tmp_path


def run(module, repo, command):
    return module.main([command, "--root", str(repo), "--names", str(repo / "names.toml"),
                        "--words", str(repo / "words.toml")])


def snapshot(repo):
    return {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(repo.rglob("*")) if p.is_file() and p.suffix in (".py", ".md")}


def test_apply_moves_files_and_rewrites_code(repo):
    module = load()
    assert run(module, repo, "apply") == 0
    files = snapshot(repo)
    assert "src/shop/storage/paths.py" in files and "src/shop/lager/pfade.py" not in files
    assert "tests/helpers/fabrik.py" in files and "tests/storage/test_paths.py" in files
    assert files["src/shop/storage/__init__.py"] == "from shop.storage.paths import write\n\n__all__ = ['write']\n"
    kasse = files["src/shop/kasse.py"]
    assert "from shop import storage\nfrom shop.storage import paths\nfrom shop.storage.paths import File as D, write" in kasse
    assert 'def _internal(source):' in kasse
    assert 'getattr(source, "content"), hasattr(source, "_internal"), "storage", f"{source!r}:_internal"' in kasse
    assert '"shop.storage.paths:write", "storage/paths.py"' in kasse
    assert "storage.write(D(paths.File(\"x\")))" in kasse
    assert 'extra.pop("source", None), extra.get("content"), extra["case"], "file" in extra, {"fall": 1}, dict(inhalt=1)' in kasse
    assert 'CODE = """from shop.storage import paths\npaths.write(source zwei, \'shop.storage.paths\')"""' in kasse


def test_plain_strings_protected_keywords_and_kept_names_stay(repo):
    module = load()
    run(module, repo, "apply")
    paths = snapshot(repo)["src/shop/storage/paths.py"]
    assert 'return {"datei": file.content, "inhalt": "schreibe"}' in paths
    assert 'log.event(quelle="shop", kurs=kurs)' in paths
    assert "def write(file, *, log=None, kurs=None):" in paths
    assert '__slots__ = ("content",)' in paths


def test_tests_docstrings_comments_and_docs(repo):
    module = load()
    run(module, repo, "apply")
    files = snapshot(repo)
    test = files["tests/storage/test_paths.py"]
    assert '@pytest.mark.parametrize("case,content", [(1, 2)])' in test
    assert "def test_write_file(monkeypatch, case, content):" in test
    assert 'monkeypatch.setattr("shop.storage.paths.write", lambda *a, **k: None)' in test
    assert 'monkeypatch.setattr(paths, "write", lambda *a, **k: None)' in test
    assert "from helpers.fabrik import file" in test
    assert files["tests/conftest.py"] == "from storage.test_paths import test_write_file\n"
    paths = files["src/shop/storage/paths.py"]
    assert '"""Writes via `shop.storage.paths:write`, see src/shop/storage/paths.py."""' in paths
    assert "# shop.storage.paths keeps it" in paths
    assert files["docs/notes.md"] == (
        "See `shop.storage.paths`, src/shop/storage/paths.py and storage/paths.py; keep lager/ prose.\n")


def test_second_run_changes_nothing(repo):
    module = load()
    run(module, repo, "apply")
    first = snapshot(repo)
    assert run(module, repo, "apply") == 0
    assert snapshot(repo) == first


def test_check_reports_unknown_german_and_unclassified_words(repo, capsys):
    module = load()
    run(module, repo, "apply")
    assert run(module, repo, "check") == 1  # fabrik.py: German file name, unclassified word
    out = capsys.readouterr().out
    assert "unclassified-word fabrik" in out
    (repo / "tests/helpers/fabrik.py").rename(repo / "tests/helpers/factory.py")
    for rel in ("tests/storage/test_paths.py",):
        path = repo / rel
        path.write_text(path.read_text().replace("helpers.fabrik", "helpers.factory"))
    words = (repo / "words.toml").read_text().replace('words = [', 'words = ["factory", ')
    (repo / "words.toml").write_text(words)
    assert run(module, repo, "check") == 0
    (repo / "src/shop/neu.py").write_text("neue_zeile = 1\n")
    assert run(module, repo, "check") == 1
    out = capsys.readouterr().out
    assert "unmapped-identifier neue_zeile src/shop/neu.py:1" in out
    assert "unmapped-path src/shop/neu.py" in out
    assert "unclassified-word neue" in out


def test_propose_drafts_table_entries_from_words(repo, capsys):
    module = load()
    (repo / "src/shop/neu.py").write_text("zeile_neu = 1\nNeuDatei = 2\n")
    run(module, repo, "propose")
    out = capsys.readouterr().out
    assert 'zeile_neu = "line_new"' in out
    assert 'NeuDatei = "NewFile"' in out


@pytest.mark.parametrize("names_patch, message", [
    (('quelle = "source"', 'quelle = "lager"'), "chain"),
    (('quelle = "source"', 'quelle = "class"'), "keyword"),
    (('quelle = "source"', 'quelle = "neu_source"'), "German word"),
])
def test_invalid_table_is_rejected_without_changes(repo, capsys, names_patch, message):
    module = load()
    names = repo / "names.toml"
    names.write_text(names.read_text().replace(*names_patch))
    before = snapshot(repo)
    assert run(module, repo, "apply") == 2
    assert message in capsys.readouterr().err
    assert snapshot(repo) == before


def test_scope_collision_is_rejected_without_changes(repo, capsys):
    module = load()
    path = repo / "src/shop/kasse.py"
    path.write_text(path.read_text() + "\n\ndef zwei(quelle, source):\n    return quelle, source\n")
    before = snapshot(repo)
    assert run(module, repo, "apply") == 2
    assert "collision" in capsys.readouterr().err
    assert snapshot(repo) == before


def test_module_leaf_named_apart_from_identifier_is_imported_with_alias(repo):
    module = load()
    names = repo / "names.toml"
    names.write_text(names.read_text().replace('"src/shop/lager/pfade.py" = "paths.py"',
                                               '"src/shop/lager/pfade.py" = "path_utils.py"'))
    assert run(module, repo, "apply") == 0
    kasse = snapshot(repo)["src/shop/kasse.py"]
    assert "from shop.storage import path_utils as paths\nfrom shop.storage.path_utils import File as D, write" in kasse
    assert '"shop.storage.path_utils:write", "storage/path_utils.py"' in kasse


def test_protected_wrapper_renames_its_named_parameters_only(repo):
    module = load()
    names = repo / "names.toml"
    names.write_text(names.read_text().replace('calls = ["ereignis", "dict"]', 'calls = ["ereignis", "dict", "melde"]'))
    (repo / "src/shop/wrap.py").write_text(
        "def melde(*, quelle, **felder):\n    return quelle, felder\n\n\nmelde(quelle=1, inhalt=2)\n")
    assert run(module, repo, "apply") == 0
    assert (repo / "src/shop/wrap.py").read_text() == (
        "def report(*, source, **felder):\n    return source, felder\n\n\nreport(source=1, inhalt=2)\n")


def test_attribute_collision_is_rejected(repo, capsys):
    module = load()
    path = repo / "src/shop/kasse.py"
    path.write_text(path.read_text() + "\n\nclass K:\n    def content(self):\n        return self.inhalt\n")
    assert run(module, repo, "apply") == 2
    assert "class K: content, inhalt -> content" in capsys.readouterr().err


def test_object_setattr_names_follow_the_table(repo):
    module = load()
    (repo / "src/shop/frozen.py").write_text('def f(a):\n    object.__setattr__(a, "inhalt", "datei")\n')
    assert run(module, repo, "apply") == 0
    assert (repo / "src/shop/frozen.py").read_text() == 'def f(a):\n    object.__setattr__(a, "content", "datei")\n'


def test_argparse_destinations_stay_bound_to_cli_options(repo):
    module = load()
    (repo / "src/shop/cli.py").write_text(
        "def main(parser, inhalt):\n    parser.add_argument('--inhalt')\n"
        "    a = parser.parse_args()\n    return a.inhalt, inhalt\n")
    assert run(module, repo, "apply") == 0
    assert (repo / "src/shop/cli.py").read_text() == (
        "def main(parser, content):\n    parser.add_argument('--inhalt')\n"
        "    a = parser.parse_args()\n    return a.inhalt, content\n")


def test_check_reports_new_german_file_inside_renamed_package(repo, capsys):
    module = load()
    (repo / "src/shop/lager/neu.py").write_text("x = 1\n")
    assert run(module, repo, "check") == 1
    assert "unmapped-path src/shop/lager/neu.py" in capsys.readouterr().out


def test_renamed_outer_binding_that_captures_an_inner_reference_is_rejected(repo, capsys):
    module = load()
    (repo / "src/shop/shadow.py").write_text(
        "def content():\n    return 1\n\n\ndef f():\n    inhalt = 2\n    return inhalt, lambda: content()\n")
    assert run(module, repo, "apply") == 2
    assert "inhalt -> content shadows content" in capsys.readouterr().err


def test_keywords_that_become_data_keys_stay(repo):
    module = load()
    (repo / "src/shop/data.py").write_text(
        "def build(**change):\n    a = {\"inhalt\": 1}\n    a.update(change)\n    return a\n\n\nbuild(inhalt=2)\n")
    assert run(module, repo, "apply") == 0
    assert (repo / "src/shop/data.py").read_text().endswith("build(inhalt=2)\n")


def test_pyproject_docs_paths_and_bare_file_names(repo):
    module = load()
    run(module, repo, "apply")
    files = snapshot(repo)
    assert (repo / "pyproject.toml").read_text() == '[project.scripts]\nshop-write = "shop.storage.paths:write"\n'
    assert files["docs/tests.md"] == "Tests: storage/test_paths.py, paths.py and test_paths.py::test_write_file; planned: src/shop/storage/plan.py, lager/plan.py.\n"


def test_module_with_kept_leaf_is_bound_under_its_new_name(repo):
    module = load()
    assert run(module, repo, "apply") == 0
    files = snapshot(repo)
    assert files["src/shop/user.py"] == "from shop import course\n\n\ndef f(obj):\n    return course.x(), obj.kurs\n"
    assert files["src/shop/user2.py"] == "from shop import course\n\n\ndef g():\n    return course.x()\n"
