from pathlib import Path
import pytest
from panda_sync.medien.ordner import zielname
from panda_sync.ablage.ablage import PfadUngueltig


def test_mod_folder_unterordner_und_kollision():
    belegt = {}
    o = Path("/data/kurs")
    assert (
        zielname("https://panda.uni-paderborn.de/pluginfile.php/55/mod_folder/content/3/a/b/x.pdf", o, belegt)
        == o / "a/b/x.pdf"
    )
    a = zielname("https://panda.uni-paderborn.de/pluginfile.php/55/mod_resource/content/0/Blatt%201.pdf", o, belegt)
    b = zielname("https://panda.uni-paderborn.de/pluginfile.php/66/mod_resource/content/0/Blatt%201.pdf", o, belegt)
    assert a.name == "Blatt 1.pdf" and b.name.startswith("Blatt 1~") and b.suffix == ".pdf"


@pytest.mark.parametrize("name", ["%2e%2e/x.pdf", "%2E/x.pdf", "%5C..%5Cx.pdf", "../x.pdf"])
def test_traversal_abgelehnt(name):
    with pytest.raises(PfadUngueltig):
        zielname(
            "https://panda.uni-paderborn.de/pluginfile.php/55/mod_folder/content/3/" + name, Path("/data/kurs"), {}
        )
