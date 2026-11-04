"""OD13: fixed extension class of a source path, never its name (D66, D74; plan ops-diagnostics §4.3)."""

import pytest

from upb_sync_core.media.file_class import CLASSES, classify
from upb_sync_core.output.log import FILE_CLASSES

TABLE = {
    "pdf": "pdf",
    "html": "html htm xhtml",
    "text": "txt md csv tex json xml",
    "office": "doc docx odt rtf xls xlsx ods ppt pptx odp",
    "image": "png jpg jpeg gif svg webp bmp tif tiff",
    "video": "mp4 m4v mov mkv webm avi",
    "audio": "mp3 m4a wav ogg flac aac",
    "archive": "zip tar gz tgz bz2 xz 7z rar",
    "code": "py java c h cpp js ts ipynb sh",
}


def test_table_is_complete_and_matches_the_log_allowlist():
    assert {k: " ".join(v) for k, v in CLASSES.items()} == TABLE
    assert set(CLASSES) | {"none", "other"} == FILE_CLASSES


@pytest.mark.parametrize("klass,extension", [(k, e) for k, v in TABLE.items() for e in v.split()])
def test_every_extension(klass, extension):
    assert classify(f"/pluginfile.php/55/mod_folder/content/0/Blatt%201.{extension}") == klass
    assert classify(f"/pluginfile.php/55/mod_folder/content/0/BLATT.{extension.upper()}") == klass


@pytest.mark.parametrize("path,klass", [
    ("/pluginfile.php/55/mod_resource/content/0/Makefile", "none"),
    ("/pluginfile.php/55/mod_resource/content/0/", "none"),
    ("/pluginfile.php/55/mod_resource/content/0/archiv.tar.gz", "archive"),
    ("/pluginfile.php/55/mod_resource/content/0/setup.exe", "other"),
    ("/pluginfile.php/55/mod_resource/content/0/x.", "none"),
    ("/pluginfile.php/55/mod.pdf/content/0/readme", "none"),
    ("/pluginfile.php/55/mod_resource/content/0/Notiz%2Etxt", "text"),
])
def test_last_segment_only(path, klass):
    assert classify(path) == klass
