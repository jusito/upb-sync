"""Pfadbausteine (Notizen §2, spec.md §4)."""

import pytest

from panda_sync.ablage import pfade


@pytest.mark.parametrize(
    "roh, erwartet",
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
def test_bereinige(roh, erwartet):
    assert pfade.bereinige(roh) == erwartet


def test_segment_mit_suffix():
    assert pfade.segment("Analysis I", "m", 42) == "Analysis I__m42"
    assert pfade.segment("Kurs", "", 7) == "Kurs__7"
    assert pfade.segment("Abschnitt", "s", 3, nn=1) == "01_Abschnitt__s3"


def test_segment_hoechstens_120_byte_suffix_bleibt():
    lang = "Ä" * 200
    seg = pfade.segment(lang, "m", 123456789)
    assert len(seg.encode("utf-8")) <= 120
    assert seg.endswith("__m123456789")
    seg.encode("utf-8").decode("utf-8")  # keine halben Zeichen


def test_nn_zweistellig():
    assert pfade.nn(0) == "00"
    assert pfade.nn(7) == "07"
    assert pfade.nn(123) == "123"


def test_kollision_deterministisch():
    a = pfade.kollision("blatt.pdf", "/pluginfile.php/1/mod_folder/content/0/a/blatt.pdf")
    b = pfade.kollision("blatt.pdf", "/pluginfile.php/1/mod_folder/content/0/b/blatt.pdf")
    assert a != b
    assert a == pfade.kollision("blatt.pdf", "/pluginfile.php/1/mod_folder/content/0/a/blatt.pdf")
    assert a.startswith("blatt~") and a.endswith(".pdf") and len(a) == len("blatt~12345678.pdf")


def test_id_suffix():
    assert pfade.id_suffix("m", 42) == "__m42"
    assert pfade.id_aus_name("01_Analysis__s3") == ("s", 3)
    assert pfade.id_aus_name("ohne Suffix") is None
