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
        ("https://www.upb.de/irgendwas", "www.upb.de"),  # moodle-coverage D232: only the host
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


# Plan moodle-coverage §7.1 (D232, option A; MC28): a public university web server keeps only its host.

KEYS = ["/s/AbCdEfGhIjKlMnO", "/S/AbCdEfGhIjKlMnO", "/Share/AbCdEfGhIjKlMnO", "/%53hare/AbCdEfGhIjKlMnO",
        "/index.php/s/AbCdEfGhIjKlMnO", "/s/aB3dE5gH7jK9mN1", "/s/123456789012345", "/s/abcdefghijklmno",
        "/s/aB-dE_gH-jK_mN1", "/studium/fristen-und-termine", "/studium/vorlesungsverzeichnis"]


@pytest.mark.parametrize("path", KEYS)
@pytest.mark.parametrize("host", ["www.uni-paderborn.de", "uni-paderborn.de", "www.upb.de", "upb.de"])
def test_public_university_host_without_path_mc28(register, host, path):
    from upb_sync_core.output.links import public_host
    url = f"https://{host}{path}?token=Q1w2E3r4#abschnitt"
    assert canonical(url, register) == host and public_host(url) == host
    for form in (url, url.replace("https://", "HTTPS://"), url.replace("https://", "http://")):
        text = replace_links(f"Siehe {form} bitte.", register)
        assert text == f"Siehe {host} bitte.", text
        segment = path.rsplit("/", 1)[1]
        assert segment not in text and "Q1w2E3r4" not in text and "abschnitt" not in text


@pytest.mark.parametrize("url, expected", [
    ("http://WWW.UPB.DE:80/a", "www.upb.de"),
    ("https://nutzer:geheim@www.upb.de/a", REMOVED),
    ("https://nutzer@www.uni-paderborn.de/a", REMOVED),
    ("ftp://www.upb.de/a", REMOVED),
    ("https://cs.uni-paderborn.de/s/AbCdEfGhIjKlMnO", REMOVED),
    ("https://nextcloud.uni-paderborn.de/s/AbCdEfGhIjKlMnO", REMOVED),
    ("https://videos.uni-paderborn.de/video/Titel/AbCdEfGh", REMOVED),
    ("https://paul.uni-paderborn.de/scripts/mgrqispi.dll?APPNAME=CampusNet", REMOVED),
    ("https://evilupb.de/a", "https://evilupb.de/a"),
    ("https://example.org/a?b=1", "https://example.org/a?b=1"),
    (f"{P}/course/view.php?id=3&x=1", f"{P}/course/view.php?id=3"),
])
def test_other_hosts_unchanged_mc28(register, url, expected):
    assert canonical(url, register) == expected


@pytest.mark.parametrize("text, expected", [
    ("https://www.upb.de/download/(ProbeToken)", "www.upb.de"),
    ("(https://www.upb.de/a/T)", "(www.upb.de)"),
    ("(HTTPS://www.upb.de/a/T).", "(www.upb.de)."),
    ("https://www.upb.de/a/T.", "www.upb.de."),
    ("https://www.upb.de/a/T, und", "www.upb.de, und"),
    ("<https://www.upb.de/a/T>", "<www.upb.de>"),
    ("[ref]: https://www.upb.de/a/T", "[ref]: www.upb.de"),
    ("[Seite](https://www.upb.de/a/T)", "[Seite](www.upb.de)"),
    ("Text (siehe https://www.upb.de/a/T)", "Text (siehe www.upb.de)"),
    ("(siehe https://panda.uni-paderborn.de/course/view.php?id=3)",
     "(siehe https://panda.uni-paderborn.de/course/view.php?id=3)"),
    ("https://de.wikipedia.org/wiki/Paderborn_(Stadt).", "https://de.wikipedia.org/wiki/Paderborn_(Stadt)."),
])
def test_url_ends_in_text_mc28(register, text, expected):
    """Befund MC-R4: brackets inside belong to the URL; only trailing punctuation and a closing bracket without its
    opening one in the URL are split off."""
    assert replace_links(text, register) == expected


@pytest.mark.parametrize("text, expected", [
    ("https://example.org/x(https://www.upb.de/s/AbCdEfGhIjKlMnO)", "https://example.org/x(www.upb.de)"),
    ("[a](https://example.org/)[b](https://www.upb.de/s/AbCdEfGhIjKlMnO)", "[a](https://example.org/)[b](www.upb.de)"),
    ("https://example.org/a,https://www.upb.de/s/AbCdEfGhIjKlMnO", "https://example.org/a,www.upb.de"),
    ("https://example.org/a?u=HTTPS://www.upb.de/s/AbCdEfGhIjKlMnO", "https://example.org/a?u=www.upb.de"),
    ("https://panda.uni-paderborn.de/course/view.php?id=3https://www.upb.de/s/AbCdEfGhIjKlMnO",
     f"{P}/course/view.php?id=3www.upb.de"),
], ids=["bracket", "markdown", "comma", "query", "glued"])
def test_url_ends_before_an_embedded_url_mcr_r1(register, text, expected):
    """Review round 1, MCR-R1: a URL directly followed by another one ends before it; each part is checked alone."""
    result = replace_links(text, register)
    assert result == expected and "AbCdEfGhIjKlMnO" not in result
