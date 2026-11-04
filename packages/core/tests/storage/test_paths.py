"""Path building blocks (notes §2, spec.md §4)."""

import pytest

from upb_sync_core.storage import paths


@pytest.mark.parametrize(
    "unparsed, expected",
    [
        ("Vorlesung\x0b 1", "Vorlesung 1"),
        ("Folien\xa0Teil\xad2", "Folien Teil2"),
        ("A &amp;amp; B", "A & B"),
        ("Übung 1/2", "Übung 1-2"),
        ("a\\b", "a-b"),
        ("  viel   Raum  ", "viel Raum"),
        ("..", "unbenannt"),
        (".versteckt", "versteckt"),
        ("", "unbenannt"),
        ("\x00\x01", "unbenannt"),
    ],
)
def test_clean(unparsed, expected):
    assert paths.clean(unparsed) == expected


def test_segment_with_suffix():
    assert paths.segment("Analysis I", "m", 42) == "Analysis I__m42"
    assert paths.segment("Kurs", "", 7) == "Kurs__7"
    assert paths.segment("Abschnitt", "s", 3, nn=1) == "01_Abschnitt__s3"


def test_segment_at_most_120_byte_suffix_stays():
    lang = "Ä" * 200
    seg = paths.segment(lang, "m", 123456789)
    assert len(seg.encode("utf-8")) <= 120
    assert seg.endswith("__m123456789")
    seg.encode("utf-8").decode("utf-8")  # no half characters


def test_nn_two_digit():
    assert paths.nn(0) == "00"
    assert paths.nn(7) == "07"
    assert paths.nn(123) == "123"


def test_collision_deterministic():
    a = paths.collision("blatt.pdf", "/pluginfile.php/1/mod_folder/content/0/a/blatt.pdf")
    b = paths.collision("blatt.pdf", "/pluginfile.php/1/mod_folder/content/0/b/blatt.pdf")
    assert a != b
    assert a == paths.collision("blatt.pdf", "/pluginfile.php/1/mod_folder/content/0/a/blatt.pdf")
    assert a.startswith("blatt~") and a.endswith(".pdf") and len(a) == len("blatt~12345678.pdf")


def test_id_suffix():
    assert paths.id_suffix("m", 42) == "__m42"
    assert paths.id_from_name("01_Analysis__s3") == ("s", 3)
    assert paths.id_from_name("ohne Suffix") is None
