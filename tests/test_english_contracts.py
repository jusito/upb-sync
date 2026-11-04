"""Contract part of the English codemod (plan english-contracts §6, EC1–EC3)."""

import importlib.util
import textwrap
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

NAMES = '''
[scope]
python = ["src", "tests"]
text = []
exclude = []
module_roots = ["src", "tests"]
first_party = ["shop"]
path_prefixes = [""]

[[embedded_code]]
file = "tests/test_alt.py"
marker = "from shop"
'''

WORDS = '''
[german]
fehler = "error"
kurs = "course"
gesperrt = "blocked"

[english]
words = []
'''

CONTRACTS = '''
[scope]
python = ["src", "tests"]
text = ["compose.yaml", "compose.bind.yaml", "docs/*.md"]
exclude = []
migration_docs = ["docs/decisions.md"]
log_receivers = ["log", "_log"]
log_reader_files = ["src/shop/reader.py"]
log_value_calls = ["_secret_found"]

[env]
PANDA_QUELLE = "PANDA_SOURCE"

[cli]
"--kurs" = "--course"

[compose]
"/srv/panda/abgaben" = "/srv/panda/submissions"
"    source: abgaben" = "    source: submissions"
"  abgaben:" = "  submissions:"
uni_zugang = "uni_credentials"

[paths]
"config/fristen-regeln.yaml" = "config/deadline-rules.yaml"

[log_fields]
zeit = "time"
stufe = "level"
schritt = "step"
fehler = "error"
quelle = "source"

[log_values.level]
warnung = "warning"
fehler = "error"

[log_values.step]
kurs_uebersprungen = "course_skipped"

[log_values.metric]

[log_values.comparison]

[report_keys]
fehler = "errors"

[values]
abgaben = "submissions"

[error_codes]
ffmpeg_fehler = "ffmpeg_error"

[collisions]
names = ["zeit", "fehler", "verworfen", "quelle"]

[[keep]]
file = "src/shop/start.py"
name = "PANDA_QUELLE"
count = 1
reason = "transition lock, plan §4.2"

[[keep]]
file = "src/shop/start.py"
name = "stufe"
count = 1
reason = "kept keyword"

[protected_tokens]
tokens = ["./.local/export/abgaben"]
'''

FILES = {
    "src/shop/__init__.py": "",
    "src/shop/a.py": '''\
        def run(log, k, d):
            log.event(stufe="fehler" if k == "verworfen" else "warnung", fehler="ffmpeg_fehler",
                      schritt="kurs_uebersprungen")
            d.update(zeit=1)
            x = dict(zeit=2)
            event(zeit=3)
            Log.only_stderr(None, strict=False).event(fehler="x")
            return x, "ffmpeg_fehler", "fehler", f"fehler={k}", "abgaben", "PANDA_QUELLE", "config/fristen-regeln.yaml"
        ''',
    "src/shop/start.py": 'OLD = "PANDA_QUELLE"\n\n\ndef f(log):\n    log.event(stufe=1)\n',
    "src/shop/reader.py": 'def read(z):\n    return z["fehler"], z["zeit"]\n',
    "src/shop/net/client.py": '''\
        class Client:
            def go(self):
                self._log_event(stufe="warnung")
        ''',
    "src/shop/output/log.py": '''\
        class Log:
            def done(self):
                self.event(schritt="kurs_uebersprungen")
        ''',
    "tests/test_alt.py": '''\
        def test_x(z):
            assert "fehler" not in z and z["quelle"] and z.get("fehler")
            code = "from shop import a; a.log.event(stufe='warnung')"
            z.update(schritt=1)
            assert b"stufe=info" in z and b"ffmpeg_fehler" in z and '{"schritt":"x"}' in z
        ''',
    "compose.yaml": textwrap.dedent('''\
        x-storage: &storage
          - type: volume
            source: abgaben
            target: /srv/panda/abgaben
        services:
          sync:
            environment:
              PANDA_QUELLE: "${PANDA_QUELLE:-}"
            volumes: *storage
            secrets:
              - uni_zugang
        volumes:
          abgaben:
        configs:
          rules:
            file: ./config/fristen-regeln.yaml
        '''),
    "compose.bind.yaml": "- source: ./.local/export/abgaben\n  target: /srv/panda/abgaben\n",
    "docs/x.md": "Prosa: stufe fehler PANDA_QUELLE. Code: `stufe=warnung`, `./.local/export/abgaben`, `--kurs`.\n",
    "docs/decisions.md": "PANDA_QUELLE `stufe`\n",
    "config/fristen-regeln.yaml": "regeln: []\n",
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
    (tmp_path / "contracts.toml").write_text(CONTRACTS, encoding="utf-8")
    return tmp_path


def run(module, repo, command):
    return module.main([command, "--root", str(repo), "--names", str(repo / "names.toml"),
                        "--words", str(repo / "words.toml"), "--contracts", str(repo / "contracts.toml")])


def snapshot(repo):
    return {p.relative_to(repo).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(repo.rglob("*")) if p.is_file() and not p.name.endswith(".toml")}


def test_python_rules(repo):
    module = load()
    assert run(module, repo, "apply-contracts") == 0
    files = snapshot(repo)
    a = files["src/shop/a.py"]
    assert 'log.event(level="error" if k == "verworfen" else "warning", error="ffmpeg_error",' in a
    assert 'step="course_skipped")' in a
    assert "d.update(zeit=1)" in a and "dict(zeit=2)" in a and "event(zeit=3)" in a
    assert 'Log.only_stderr(None, strict=False).event(error="x")' in a
    assert ('return x, "ffmpeg_error", "fehler", f"fehler={k}", "submissions", "PANDA_SOURCE", '
            '"config/deadline-rules.yaml"') in a
    assert files["src/shop/start.py"] == 'OLD = "PANDA_QUELLE"\n\n\ndef f(log):\n    log.event(stufe=1)\n'
    assert files["src/shop/reader.py"] == 'def read(z):\n    return z["fehler"], z["zeit"]\n'
    assert 'self._log_event(level="warning")' in files["src/shop/net/client.py"]
    assert 'self.event(step="course_skipped")' in files["src/shop/output/log.py"]
    assert "a.log.event(level='warning')" in files["tests/test_alt.py"]


def test_text_rules_and_moved_path(repo):
    module = load()
    run(module, repo, "apply-contracts")
    files = snapshot(repo)
    compose = files["compose.yaml"]
    assert 'PANDA_SOURCE: "${PANDA_SOURCE:-}"' in compose
    assert "    source: submissions\n    target: /srv/panda/submissions" in compose
    assert "  - uni_credentials" in compose and "volumes:\n  submissions:\n" in compose
    assert compose.endswith("    file: ./config/deadline-rules.yaml\n")
    assert files["compose.bind.yaml"] == "- source: ./.local/export/abgaben\n  target: /srv/panda/submissions\n"
    assert files["docs/x.md"] == (
        "Prosa: stufe fehler PANDA_SOURCE. Code: `level=warning`, `./.local/export/abgaben`, `--course`.\n")
    assert files["docs/decisions.md"] == "PANDA_QUELLE `stufe`\n"
    assert "config/deadline-rules.yaml" in files and "config/fristen-regeln.yaml" not in files


def test_second_run_changes_nothing(repo):
    module = load()
    run(module, repo, "apply-contracts")
    first = snapshot(repo)
    assert run(module, repo, "apply-contracts") == 0
    assert snapshot(repo) == first


def test_check_reports_old_names_and_presence_tests(repo, capsys):
    module = load()
    assert run(module, repo, "check-contracts") == 1
    out = capsys.readouterr().out
    for line in ("log-keyword src/shop/a.py:2 stufe", "old-literal src/shop/a.py:8 ffmpeg_fehler",
                 "compact-field src/shop/a.py:8 fehler", "reader-literal src/shop/reader.py:2 fehler",
                 "test-presence tests/test_alt.py:2 fehler", "test-presence tests/test_alt.py:2 quelle",
                 "log-keyword tests/test_alt.py:3 stufe", "old-token compose.yaml:8 PANDA_QUELLE",
                 "data-keyword tests/test_alt.py:4 schritt", "old-literal tests/test_alt.py:5 ffmpeg_fehler",
                 "compact-field tests/test_alt.py:5 stufe", "compact-field tests/test_alt.py:5 schritt",
                 "old-token docs/x.md:1 --kurs"):
        assert line in out
    assert "src/shop/start.py" not in out and "decisions.md" not in out
    run(module, repo, "apply-contracts")
    capsys.readouterr()
    assert run(module, repo, "check-contracts") == 1
    out = capsys.readouterr().out.splitlines()
    assert sorted(o.split()[0] for o in out) == ["compact-field", "compact-field", "compact-field", "data-keyword",
                                                 "old-literal",
                                                 "reader-literal", "reader-literal",
                                                 "test-presence", "test-presence", "test-presence"]


@pytest.mark.parametrize("patch, message", [
    (('[report_keys]\nfehler = "errors"', '[report_keys]\nfehler = "errors"'), "two targets"),
    (('PANDA_QUELLE = "PANDA_SOURCE"', 'PANDA_QUELLE = "panda_source"'), "convention"),
    (('kurs_uebersprungen = "course_skipped"', 'kurs_uebersprungen = "lauf_x"\nlauf_x = "run_x"'), "chain"),
])
def test_invalid_table_is_rejected_without_changes(repo, capsys, patch, message):
    module = load()
    path = repo / "contracts.toml"
    text = path.read_text().replace(*patch)
    if message == "two targets":
        text = text.replace('names = ["zeit", "fehler", "verworfen", "quelle"]', 'names = ["zeit", "verworfen", "quelle"]')
    path.write_text(text)
    before = snapshot(repo)
    assert run(module, repo, "apply-contracts") == 2
    assert message in capsys.readouterr().err
    assert snapshot(repo) == before


def test_repository_table_names_every_code_and_field():
    from upb_sync_core.output.errors import ErrorCode
    from upb_sync_core.output.log import CHECKER

    table = tomllib.loads((ROOT / "scripts/dev/english_contracts.toml").read_text(encoding="utf-8"))
    codes, fields = table["error_codes"], table["log_fields"]
    assert {c.value for c in ErrorCode} <= set(codes.values()) | set(codes)
    assert set(CHECKER) <= set(fields.values()) | set(fields)
    for old, new in codes.items():
        if old == "lauf_abgebrochen":
            continue  # RUN_HALTED, the one exception (D79)
        assert new == old or new == next((m.name.lower() for m in ErrorCode if m.value in (old, new)), new)
    assert codes["lauf_abgebrochen"] == "run_halted"
    module = load()
    names = module.load_tables(ROOT / "scripts/dev/english_names.toml", ROOT / "scripts/dev/english_words.toml")
    contracts = module.load_contracts(ROOT / "scripts/dev/english_contracts.toml", names,
                                      ROOT / "scripts/dev/english_words.toml")
    assert module.validate_contracts(contracts) == []
    assert {r["file"] for r in contracts.embedded} >= {"services/sync/tests/test_live_check.py",
                                                         "packages/core/tests/net/test_ytdlp.py"}


def run_repo(module, root, command):
    return module.main([command, "--root", str(root)])


def test_repository_has_no_old_contract_names(capsys):
    module = load()
    assert run_repo(module, ROOT, "check-contracts") == 0, capsys.readouterr().out


@pytest.mark.parametrize("injected, kind", [
    ('def f(log):\n    log.event(fehler="x")\n', "log-keyword"),
    ('STEP = "kurs_uebersprungen"\n', "old-literal"),
])
def test_check_finds_injected_old_names(tmp_path, capsys, injected, kind):
    module = load()
    for rel in ("scripts/dev", "packages", "services", "tests", "docs", "config"):
        source = ROOT / rel
        if source.is_dir():
            import shutil
            shutil.copytree(source, tmp_path / rel, ignore=shutil.ignore_patterns("__pycache__"))
    for rel in ("README.md", "template.env", "compose.yaml", "compose.bind.yaml", "Dockerfile"):
        (tmp_path / rel).write_text((ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "packages/core/src/upb_sync_core/injected.py").write_text(injected, encoding="utf-8")
    assert module.main(["check-contracts", "--root", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert f"{kind} packages/core/src/upb_sync_core/injected.py:" in out


def test_migration_docs_keep_old_names(repo, capsys):
    """Plans with old -> new tables are listed in [scope].migration_docs: neither rewritten nor reported."""
    module = load()
    (repo / "docs/plan-x.md").write_text("| `PANDA_QUELLE` | `PANDA_SOURCE` |\n", encoding="utf-8")
    path = repo / "contracts.toml"
    path.write_text(path.read_text().replace('migration_docs = ["docs/decisions.md"]',
                                             'migration_docs = ["docs/decisions.md", "docs/plan-x.md"]'))
    run(module, repo, "apply-contracts")
    assert (repo / "docs/plan-x.md").read_text() == "| `PANDA_QUELLE` | `PANDA_SOURCE` |\n"
    capsys.readouterr()
    run(module, repo, "check-contracts")
    assert "plan-x.md" not in capsys.readouterr().out


def test_repository_migration_docs_exist():
    table = tomllib.loads((ROOT / "scripts/dev/english_contracts.toml").read_text(encoding="utf-8"))
    docs = table["scope"]["migration_docs"]
    assert {"docs/decisions.md", "docs/plans/english-contracts.md", "docs/plans/readability.md"} <= set(docs)
    assert all((ROOT / d).is_file() for d in docs)
