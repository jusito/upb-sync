"""Kanonische Links nach spec.md §7.1."""

import secrets

import pytest

from panda_sync.ausgabe.links import ENTFERNT, kanonisch, ersetze_links
from panda_sync.geheim.register import SecretRegister

P = "https://panda.uni-paderborn.de"


@pytest.fixture
def register():
    return SecretRegister()


@pytest.mark.parametrize(
    "eingabe, erwartet",
    [
        (f"{P}/course/view.php?id=12&sesskey=<SESSKEY>", f"{P}/course/view.php?id=12"),
        (f"{P}/mod/resource/view.php?id=5&redirect=1", f"{P}/mod/resource/view.php?id=5"),
        (f"{P}/mod/forum/discuss.php?d=9#p3", f"{P}/mod/forum/discuss.php?d=9"),
        (f"{P}/pluginfile.php/1/mod_resource/content/0/a.pdf?forcedownload=1", f"{P}/pluginfile.php/1/mod_resource/content/0/a.pdf"),
        ("https://panda.upb.de/course/view.php?id=3", f"{P}/course/view.php?id=3"),
        (f"{P}/course/view.php?id=abc", ENTFERNT),
        (f"{P}/user/profile.php?id=3", ENTFERNT),
        (f"{P}/calendar/export_execute.php?userid=1&authtoken=<TOKEN>", ENTFERNT),
        ("https://videos.uni-paderborn.de/media/embed?key=<KEY>", ENTFERNT),
        ("https://paul.uni-paderborn.de/scripts/mgrqispi.dll?APPNAME=CampusNet&ARGUMENTS=-N<SESSIONNR>,-N000434", ENTFERNT),
        ("https://www.upb.de/irgendwas", ENTFERNT),
        ("https://example.org/seite?x=1", "https://example.org/seite?x=1"),
        ("mailto:jemand@example.org", ENTFERNT),
        ("javascript:alert(1)", ENTFERNT),
    ],
)
def test_kanonisch(register, eingabe, erwartet):
    assert kanonisch(eingabe, register) == erwartet


def test_fremder_link_mit_secret_wird_entfernt(register):
    geheim = secrets.token_hex(8)
    register.merke(geheim)
    assert kanonisch(f"https://example.org/?t={geheim}", register) == ENTFERNT


def test_pluginfile_mit_secret_im_pfad_wird_entfernt(register):
    geheim = secrets.token_hex(8)
    register.merke(geheim)
    assert kanonisch(f"{P}/pluginfile.php/1/course/x/{geheim}.pdf", register) == ENTFERNT


def test_markdown_links_und_nackte_urls(register):
    geheim = secrets.token_hex(8)
    register.merke(geheim)
    text = (
        f"Siehe [Kurs]({P}/course/view.php?id=4&sesskey={geheim}) und "
        f"<https://videos.uni-paderborn.de/media/embed?key={geheim}> sowie "
        f"https://paul.uni-paderborn.de/x?ARGUMENTS={geheim}, extern https://example.org/a."
    )
    neu = ersetze_links(text, register)
    assert geheim not in neu
    assert f"[Kurs]({P}/course/view.php?id=4)" in neu
    assert neu.count(ENTFERNT) == 2
    assert "https://example.org/a" in neu
