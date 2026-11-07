"""Path building blocks (notes §2, spec.md §4)."""

import pytest

from upb_sync_core.storage import paths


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


# Plan readability §5 (RD1, RD2, RD28, RD29)

import hashlib
import random
import unicodedata

from helpers.portable import segment_problems


@pytest.mark.parametrize(
    "unparsed, expected",
    [
        ("a: b", "a - b"),
        ("10:15", "10-15"),
        ("x?", "x"),
        ('"q"', "'q'"),
        ("a<b>c|d*e", "a-b-c-de"),
        ("CON", "CON_"),
        ("COM1", "COM1_"),
        ("LPT9", "LPT9_"),
        ("COM¹", "COM¹_"),
        ("nul", "nul_"),
        ("x. ", "x"),
        (".x", "x"),
        ("", "unnamed"),
        ("..", "unnamed"),
        ("\x00\x01", "unnamed"),
        ("Folien\xa0Teil\xad2", "Folien Teil2"),
        ("A &amp;amp; B", "A & B"),
        ("  viel   Raum  ", "viel Raum"),
        ("Übung 1/2", "Übung 1-2"),
        ("CONSOLE", "CONSOLE"),
    ],
)
def test_safe_name(unparsed, expected):
    assert paths.safe_name(unparsed) == expected


def test_safe_name_reserved_stem_with_extension():
    assert paths.safe_name("con.txt", file=True) == "con_.txt"
    assert paths.safe_name("CON.tar.gz", file=True) == "CON_.tar.gz"


def test_safe_name_nfc():
    nfd = unicodedata.normalize("NFD", "Übung")
    assert paths.safe_name(nfd) == unicodedata.normalize("NFC", "Übung")


def test_safe_name_byte_limit_keeps_extension_and_characters():
    name = "a" + "😀" * 40 + ".pdf"
    result = paths.safe_name(name, file=True)
    assert len(result.encode()) <= 120 and result.endswith(".pdf")
    result.encode().decode()
    assert paths.safe_name("x" * 119 + "😀") == "x" * 119


def test_extension_only_for_files():
    assert paths.split_extension("x.tar.gz", file=True) == ("x.tar", ".gz")
    assert paths.split_extension("L.079.05704", file=False) == ("L.079.05704", "")
    assert paths.split_extension("Version 1.2", file=False) == ("Version 1.2", "")
    assert paths.split_extension("a.verylongextension123", file=True) == ("a.verylongextension123", "")
    assert paths.with_counter("Sheet.pdf", 2, file=True) == "Sheet (2).pdf"
    assert paths.with_counter("Version 1.2", 2) == "Version 1.2 (2)"


_ALPHABET = "aZ09 .:<>|/\\\"?*\x00\x07\xa0​\xadÄé😀&;#-_()" + "́"


def test_safe_name_idempotent_and_valid():
    """Seeded random texts instead of Hypothesis (not in the lockfile)."""
    rng = random.Random(4)
    samples = ["".join(rng.choice(_ALPHABET) for _ in range(rng.randrange(0, 160))) for _ in range(3000)]
    samples += ["con", "Com3.x", "LPT¹ .txt", "a" * 200 + ".pdf", "😀" * 50, "&amp;", ". .", "con .txt"]
    for text in samples:
        for file in (False, True):
            name = paths.safe_name(text, file=file)
            assert paths.safe_name(name, file=file) == name, text
            assert segment_problems(name) == [], (text, name)


def test_units_utf16():
    assert paths.units("ä") == 1
    assert paths.units("😀") == 2
    assert paths.units("a/b") == 3


def test_shorten_keeps_fitting_names():
    assert paths.shorten("05 Exercise", 64) == "05 Exercise"
    name = "x" * 116 + ".pdf"
    assert paths.shorten(name, 120, file=True) == name
    assert paths.shorten(name, 119, file=True) != name


def test_shorten_form_hash_over_full_name():
    name = "07 " + "Lange Aktivität " * 10
    name = paths.safe_name(name)
    result = paths.shorten(name, 40)
    digest = hashlib.sha256(name.encode()).hexdigest()[:8]
    assert paths.units(result) <= 40 and result.startswith("07 Lange") and result.endswith("~" + digest)
    assert not result[: -9].endswith((" ", "."))
    file = "Blatt " * 50 + ".pdf"
    file = paths.safe_name(file, file=True)
    short = paths.shorten(file, 30, file=True)
    assert short.endswith("~" + hashlib.sha256(file.encode()).hexdigest()[:8] + ".pdf") and paths.units(short) <= 30
    assert paths.shorten(short, 30, file=True) == short


def test_shorten_counts_utf16_and_keeps_bytes():
    name = "😀" * 40
    result = paths.shorten(name, 64)
    assert paths.units(result) <= 64 and len(result.encode()) <= 120


def test_shorten_minimum():
    assert paths.shorten("x" * 40, 15) is None
    assert len(paths.shorten("x" * 40, 16)) == 16
    assert paths.shorten("x" * 40 + ".pdf", 12, file=True) is None
    assert paths.shorten("x" * 40 + ".pdf", 13, file=True) == "~" + hashlib.sha256(("x" * 40 + ".pdf").encode()).hexdigest()[:8] + ".pdf"


def test_shorten_same_start_different_hash():
    a = paths.shorten("Gleicher langer Anfang " * 4 + "A", 30)
    b = paths.shorten("Gleicher langer Anfang " * 4 + "B", 30)
    assert a != b and a[:20] == b[:20]


def test_unique_counter_by_source_id_independent_of_order():
    entries = [(9, "Tutorial 1"), (3, "tutorial 1"), (5, "Other")]
    for order in (entries, entries[::-1]):
        result = paths.unique(order)
        assert result == {3: "tutorial 1", 9: "Tutorial 1 (2)", 5: "Other"}


def test_unique_reserved_and_occupied_names():
    result = paths.unique([(1, "general"), (2, "Announcements"), (3, "instructions.md")],
                          occupied={"general", "announcements", "instructions.md"})
    assert result == {1: "general (2)", 2: "Announcements (2)", 3: "instructions.md (2)"}
    files = paths.unique([(1, "Sheet.pdf"), (2, "sheet.pdf")], file=True)
    assert files == {1: "Sheet.pdf", 2: "sheet (2).pdf"}


def test_unique_depends_only_on_group():
    a = paths.unique([(1, "X"), (2, "X"), (3, "Y")])
    b = paths.unique([(1, "X"), (2, "X"), (4, "Z"), (0, "W")])
    assert a[1] == b[1] and a[2] == b[2] == "X (2)"


def test_folder_budget_reserve_worst_case():
    parent = paths.units("unassigned")
    course = paths.folder_budget(parent, levels_below=3)
    assert course == 64
    section = paths.folder_budget(parent + 1 + 64, levels_below=2)
    assert section == 36
    sub = paths.folder_budget(parent + 1 + 64 + 1 + 36, levels_below=1)
    assert sub == 16
    activity = paths.folder_budget(parent + 1 + 64 + 1 + 36 + 1 + 16, levels_below=0)
    assert activity == 16
    assert parent + 1 + 64 + 1 + 36 + 1 + 16 + 1 + 16 + len("/my-submission") == 160
    assert paths.folder_budget(10, levels_below=None) == 64
    assert paths.file_budget(150) == 49


def test_shortening_depends_only_on_full_name_and_parent():
    name = "03 " + "Sehr langer Abschnittstitel " * 3
    assert paths.shorten(name, 36) == paths.shorten(name, 36)
    assert paths.units(paths.shorten(name, 36)) <= 36
    assert paths.shorten(name, 120) == name


@pytest.mark.parametrize(
    "fullname, shortname, expected",
    [
        ("L.079.05704 Real World Crypto Engineering(in English)", "L.079.05704.WS2627", "Real World Crypto Engineering"),
        ("L.079.05800.SS24 - Program Analysis", "x", "Program Analysis"),
        ("L.079.05704/L.079.05705 X", "x", "X"),
        ("Seminar X (auf Deutsch)", "x", "Seminar X"),
        ("Y (in German)", "x", "Y"),
        ("Z (Englisch)", "x", "Z"),
        ("Z (ENGLISH) (dt.)", "x", "Z"),
        ("Analysis (Part 2)", "x", "Analysis (Part 2)"),
        ("L.079.05704 (in English)", "L.079.05704.WS2627", "L.079.05704.WS2627"),
        ("A &amp; B:  Teil 2", "x", "A & B - Teil 2"),
    ],
)
def test_course_name(fullname, shortname, expected):
    assert paths.course_name(fullname, shortname) == expected


def test_review_folder_fits_the_reserve_at_k_999999():
    """UD6 (plan user-decisions §5.2): `review-<k>/` up to k = 999999 uses the reserve of `my-submission/`; in the worst
    path of readability §5.6 the folder stays ≤ 160 and a file in it ≤ 200 units."""
    parent = paths.units("unassigned")
    activity = parent + 1 + 64 + 1 + 36 + 1 + 16 + 1 + 16
    folder = activity + paths.units("/review-999999")
    assert paths.units("/review-999999") == paths.SUBMISSION_RESERVE and folder <= 160
    name = paths.shorten("Ein sehr langer Dateiname einer Abbildung in einer Frage " * 4 + ".png",
                         paths.file_budget(folder), file=True)
    assert name.endswith(".png") and folder + 1 + paths.units(name) <= 200


# OC8 (plan operator-config §5; D174, D216): an element numbers itself.

@pytest.mark.parametrize('name', ['00 Intro', '01_Certificates2', '03-TLS', '03 TLS', '1. Einführung', '7',
                                  '12–Teil', 'L1 Intro', 'L1', 'W2-Übung', 'V01', 'T01_Intro', 'KW12 Plan',
                                  'MP3 Player', 'H2 Database'])  # the last two: documented false hits (D216)
def test_numbered_oc8(name):
    assert paths.numbered(name), name


@pytest.mark.parametrize('name', ['Lecture 1', 'TLS', 'General', 'ABC1', 'Lab1', 'KW 12', 'L 1 Intro', 'L1a Intro',
                                  'L1234 x', 'Ü1 Intro', '3D-Druck', '2026 Rückblick', 'WS2026-27 Intro',
                                  'Exercise 04', '١ Intro', 'L١ Intro', '', ' 01 Intro', '1234'])
def test_not_numbered_oc8(name):
    assert not paths.numbered(name), name
