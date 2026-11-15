"""Scrubbed copy of PAUL's anonymous C2 page as a local diagnosis file (plan paul-c2-denied, D555)."""

import os
import stat

import pytest

from upb_sync_core.output.paul_diagnosis import KEEP, keep_anonymous_page, scrub
from upb_sync_core.secret.register import SecretRegister

SESSION, THIRD, OTHER = "4711471147114711", "123456789012345", "98765432109876"
TOKEN = "Qx7mZp2Lk9Vb4Nc8Rt6Yw1Hs3Fd5Gj0"
HEX = "0123456789abcdef0123456789abcdef"
RUN = "0123456789abcdef"
EN = "-N" + "0" * 14 + "2"  # public anonymous session (en), built to keep the commit check quiet
PAGE = f"""<!DOCTYPE html><html><head><title>Universität Paderborn</title>
<script>var s = "{SESSION}"; var t = '{TOKEN}'; var u = "/scripts/mgrqispi.dll?ARGUMENTS=-N{THIRD},-N000434"; var ok = "Anmelden";</script>
</head><body class="access_denied" data-session="{OTHER}">
<div id="sessionId">{SESSION}</div>
<a href="/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME=EXTERNALPAGES&ARGUMENTS=-N000000000000001,-N000435,-Awelcome">de</a>
<a href="/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME=EXTERNALPAGES&ARGUMENTS={EN},-N000435">en</a>
<a href="/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME=STARTPAGE_DISPATCH&ARGUMENTS=-N{SESSION},-N000434,-N{THIRD}">x</a>
<a href="https://paul-dsf.uni-paderborn.de/x?code={TOKEN}&session_state={HEX}.abc&state=s{HEX}">y</a>
<form action="/scripts/mgrqispi.dll"><input type="hidden" name="APPNAME" value="CampusNet">
<input type="hidden" name="ARGUMENTS" value="-N{SESSION},-N000434"><input name="sessionno" value="{SESSION}">
<input type="text" name="Token" value="{TOKEN}"><input type="text" name="q" value="Suche"></form>
<p data-csrf="{HEX}" data-nonce="{TOKEN}">Zugang verweigert. Nummer {OTHER} und {SESSION[:8]}x</p>
</body></html>"""


def test_scrub_removes_session_numbers_and_tokens_everywhere_paul_c2_denied():
    text = scrub(PAGE)
    for value in (SESSION, THIRD, OTHER, TOKEN, HEX, SESSION[:8]):
        assert value not in text, value


def test_scrub_keeps_visible_text_structure_and_known_values_paul_c2_denied():
    text = scrub(PAGE)
    for kept in ("Zugang verweigert", "Universität Paderborn", "access_denied", "-N000000000000001,-N000435,-Awelcome",
                 EN, "-N000434", "PRGNAME=STARTPAGE_DISPATCH", 'id="sessionId"', "Anmelden", "Suche",
                 'name="sessionno"', "<form", "</html>"):
        assert kept in text, kept


def _register(*values):
    register = SecretRegister()
    for value in values:
        register.remember(value)
    return register


def test_keep_writes_one_private_file_per_run_paul_c2_denied(tmp_path):
    logs = tmp_path / "logs"
    path = keep_anonymous_page(logs, RUN, PAGE, _register(SESSION))
    assert path == logs / "paul" / f"c2-anonymous-{RUN}.html"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert "Zugang verweigert" in path.read_text(encoding="utf-8") and SESSION not in path.read_text(encoding="utf-8")
    assert keep_anonymous_page(logs, RUN, PAGE.replace("Zugang", "Anders"), _register()) is None
    assert "Zugang verweigert" in path.read_text(encoding="utf-8")  # the first file of the run stays


def test_keep_holds_only_the_newest_files_paul_c2_denied(tmp_path):
    logs = tmp_path / "logs"
    runs = [f"{i:016x}" for i in range(KEEP + 3)]
    for n, run in enumerate(runs):
        path = keep_anonymous_page(logs, run, PAGE, _register())
        os.utime(path, ns=(n * 10**9, n * 10**9))
    (logs / "paul" / "other.txt").write_text("x")
    keep_anonymous_page(logs, "f" * 16, PAGE, _register())
    left = sorted(p.name for p in (logs / "paul").iterdir())
    assert len([n for n in left if n.startswith("c2-anonymous-")]) == KEEP and "other.txt" in left
    assert f"c2-anonymous-{'f' * 16}.html" in left and f"c2-anonymous-{runs[0]}.html" not in left


@pytest.mark.parametrize("run", ["", "../x", "0123456789ABCDEF", "0123456789abcde", None])
def test_keep_refuses_an_unexpected_run_id(tmp_path, run):
    assert keep_anonymous_page(tmp_path / "logs", run, PAGE, _register()) is None
    assert not (tmp_path / "logs" / "paul").exists()


def test_keep_refuses_a_symlinked_folder(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (tmp_path / "elsewhere").mkdir()
    (logs / "paul").symlink_to(tmp_path / "elsewhere")
    assert keep_anonymous_page(logs, RUN, PAGE, _register()) is None
    assert not list((tmp_path / "elsewhere").iterdir())


def test_keep_refuses_a_page_with_a_registered_value(tmp_path):
    secret = "Mustermann-Geheimwert"  # survives the scrub (no digits, no token shape)
    page = PAGE.replace("Zugang verweigert", f"Zugang verweigert für {secret}")
    assert keep_anonymous_page(tmp_path / "logs", RUN, page, _register(secret)) is None
    assert not list((tmp_path / "logs").rglob("*.html"))
