"""Canonical links per spec.md §7.1."""

import secrets

import pytest

from upb_sync_core.output.links import REMOVED, canonical, replace_links
from upb_sync_core.secret.register import SecretRegister

P = "https://panda.uni-paderborn.de"


@pytest.fixture
def register():
    return SecretRegister()


@pytest.mark.parametrize(
    "input, expected",
    [
        (f"{P}/course/view.php?id=12&sesskey=<SESSKEY>", f"{P}/course/view.php?id=12"),
        (f"{P}/mod/resource/view.php?id=5&redirect=1", f"{P}/mod/resource/view.php?id=5"),
        (f"{P}/mod/forum/discuss.php?d=9#p3", f"{P}/mod/forum/discuss.php?d=9"),
        (f"{P}/pluginfile.php/1/mod_resource/content/0/a.pdf?forcedownload=1", f"{P}/pluginfile.php/1/mod_resource/content/0/a.pdf"),
        ("https://panda.upb.de/course/view.php?id=3", f"{P}/course/view.php?id=3"),
        (f"{P}/course/view.php?id=abc", REMOVED),
        (f"{P}/user/profile.php?id=3", REMOVED),
        (f"{P}/calendar/export_execute.php?userid=1&authtoken=<TOKEN>", REMOVED),
        ("https://videos.uni-paderborn.de/media/embed?key=<KEY>", REMOVED),
        ("https://paul.uni-paderborn.de/scripts/mgrqispi.dll?APPNAME=CampusNet&ARGUMENTS=-N<SESSIONNR>,-N000434", REMOVED),
        ("https://www.upb.de/irgendwas", REMOVED),
        ("https://example.org/seite?x=1", "https://example.org/seite?x=1"),
        ("mailto:jemand@example.org", REMOVED),
        ("javascript:alert(1)", REMOVED),
    ],
)
def test_canonical(register, input, expected):
    assert canonical(input, register) == expected


def test_foreign_link_with_secret_is_removed(register):
    secret = secrets.token_hex(8)
    register.remember(secret)
    assert canonical(f"https://example.org/?t={secret}", register) == REMOVED


def test_pluginfile_with_secret_in_path_is_removed(register):
    secret = secrets.token_hex(8)
    register.remember(secret)
    assert canonical(f"{P}/pluginfile.php/1/course/x/{secret}.pdf", register) == REMOVED


def test_markdown_links_and_bare_urls(register):
    secret = secrets.token_hex(8)
    register.remember(secret)
    text = (
        f"Siehe [Kurs]({P}/course/view.php?id=4&sesskey={secret}) und "
        f"<https://videos.uni-paderborn.de/media/embed?key={secret}> sowie "
        f"https://paul.uni-paderborn.de/x?ARGUMENTS={secret}, extern https://example.org/a."
    )
    new = replace_links(text, register)
    assert secret not in new
    assert f"[Kurs]({P}/course/view.php?id=4)" in new
    assert new.count(REMOVED) == 2
    assert "https://example.org/a" in new
