from pathlib import Path
import pytest
from upb_sync.media.folders import destination_name
from upb_sync_core.storage.storage import PathInvalid


def test_mod_folder_subdir_and_collision():
    occupied = {}
    o = Path("/data/kurs")
    assert (
        destination_name("https://panda.uni-paderborn.de/pluginfile.php/55/mod_folder/content/3/a/b/x.pdf", o, occupied)
        == o / "a/b/x.pdf"
    )
    a = destination_name("https://panda.uni-paderborn.de/pluginfile.php/55/mod_resource/content/0/Blatt%201.pdf", o, occupied)
    b = destination_name("https://panda.uni-paderborn.de/pluginfile.php/66/mod_resource/content/0/Blatt%201.pdf", o, occupied)
    assert a.name == "Blatt 1.pdf" and b.name.startswith("Blatt 1~") and b.suffix == ".pdf"


@pytest.mark.parametrize("name", ["%2e%2e/x.pdf", "%2E/x.pdf", "%5C..%5Cx.pdf", "../x.pdf"])
def test_traversal_rejected(name):
    with pytest.raises(PathInvalid):
        destination_name(
            "https://panda.uni-paderborn.de/pluginfile.php/55/mod_folder/content/3/" + name, Path("/data/kurs"), {}
        )


# Plan readability §5.3, §5.6 (RD2, RD28)

import hashlib

from upb_sync.media.folders import raw_destination
from upb_sync_core.storage import paths

_BASE = "https://panda.uni-paderborn.de/pluginfile.php/55/mod_folder/content/3/"


def test_collision_after_casefold():
    occupied = {}
    o = Path("/r/data/kurs")
    a = destination_name("https://panda.uni-paderborn.de/pluginfile.php/55/mod_resource/content/0/Sheet.pdf", o, occupied)
    b = destination_name("https://panda.uni-paderborn.de/pluginfile.php/66/mod_resource/content/0/sheet.pdf", o, occupied)
    digest = hashlib.sha256(b"/pluginfile.php/66/mod_resource/content/0/sheet.pdf").hexdigest()[:8]
    assert a.name == "Sheet.pdf" and b.name == f"sheet~{digest}.pdf"


def test_safe_names_per_segment():
    o = Path("/r/data/kurs")
    assert raw_destination(_BASE + "Teil%3A%20A/x%3F.pdf", o) == o / "Teil - A/x.pdf"


def test_file_path_limit_200_units():
    base = Path("/r/data")
    o = base / ("d" * 150)
    exact = "x" * (200 - 151 - 4) + ".pdf"
    assert raw_destination(_BASE + exact, o, base=base).name == exact
    over = "x" * (201 - 151 - 4) + ".pdf"
    result = raw_destination(_BASE + over, o, base=base)
    assert paths.units(result.relative_to(base).as_posix()) == 200
    assert result.name.endswith("~" + hashlib.sha256(over.encode()).hexdigest()[:8] + ".pdf")


def test_emoji_counts_two_units():
    base = Path("/r/data")
    o = base / ("d" * 150)
    name = "😀" * 22 + ".pdf"  # 48 units: 151 + 48 = 199
    assert raw_destination(_BASE + name, o, base=base).name == name
    name = "😀" * 23 + ".pdf"  # 50 units: 201
    assert raw_destination(_BASE + name, o, base=base).name != name


def test_mod_folder_subfolder_shortened_and_without_room():
    base = Path("/r/data")
    o = base / ("d" * 100)
    result = raw_destination(_BASE + ("s" * 80) + "/x.pdf", o, base=base)
    assert paths.units(result.parent.name) == 59  # 160 - 101
    full = base / ("d" * 150)
    with pytest.raises(PathInvalid):
        raw_destination(_BASE + ("s" * 30) + "/x.pdf", full, base=base)
