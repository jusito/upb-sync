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
