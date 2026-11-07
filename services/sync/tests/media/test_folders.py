from pathlib import Path
import pytest
from upb_sync.media.folders import Occupied, destination_name
from upb_sync_core.storage.storage import PathInvalid


def test_mod_folder_subdir_and_collision():
    occupied = Occupied()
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
            "https://panda.uni-paderborn.de/pluginfile.php/55/mod_folder/content/3/" + name, Path("/data/kurs"), Occupied()
        )


# Plan readability §5.3, §5.6 (RD2, RD28)

import hashlib

from upb_sync.media.folders import raw_destination
from upb_sync_core.storage import paths
from helpers.portable import units

_BASE = "https://panda.uni-paderborn.de/pluginfile.php/55/mod_folder/content/3/"


def test_collision_after_casefold():
    occupied = Occupied()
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


# Code review round 1, F1 and F2: the D90 limit holds after collision suffix and `.mp4`

from upb_sync.media.folders import as_video, reserve


def test_collision_suffix_keeps_the_file_limit():
    base = Path("/r/data")
    o = base / ("d" * 150)
    name = "x" * (200 - 151 - 4) + ".pdf"  # exactly 200 units
    occupied = Occupied()
    occupied[o / name] = "/pluginfile.php/1/a/" + name
    result = reserve(o / name, "/pluginfile.php/2/b/" + name, occupied, base=base)
    assert result != o / name and units(result.relative_to(base).as_posix()) <= 200
    assert occupied[result] == "/pluginfile.php/2/b/" + name


def test_video_extension_keeps_the_file_limit_and_dotted_names():
    assert as_video(Path("/r/data/k/Talk 1.2 recording")).name == "Talk 1.2 recording.mp4"
    assert as_video(Path("/r/data/k/clip.mov")).name == "clip.mp4"
    base = Path("/r/data")
    o = base / ("d" * 150)
    original = raw_destination(_BASE + "y" * 60, o, base=base)  # no extension, already at the limit
    assert units(original.relative_to(base).as_posix()) == 200
    result = reserve(as_video(original), "/pluginfile.php/55/mod_folder/content/3/" + "y" * 60, Occupied(), base=base)
    assert result.suffix == ".mp4" and units(result.relative_to(base).as_posix()) <= 200


# Plan quiz-submissions §4.3, §5.1 (QS12): `review-<n>.md` in every activity folder and `online-text.md` in
# my-submission/ belong to the adapter; a download of the same name gets the source hash suffix.

@pytest.mark.parametrize("dir,name,reserved", [
    ("data/kurs/01 Test", "review-1.md", True),
    ("data/kurs/01 Test", "Review-12.md", True),
    ("data/kurs/01 Test", "review-x.md", False),
    ("data/kurs/01 Test", "review__a5.md", False),
    ("data/kurs/01 Aufgabe/my-submission", "online-text.md", True),
    ("data/kurs/01 Aufgabe/my-submission", "Online-Text.md", True),
    ("data/kurs/01 Aufgabe", "online-text.md", False),
])
def test_review_and_online_text_names_are_reserved(dir, name, reserved):
    o = Path("/r") / dir
    got = destination_name(f"https://panda.uni-paderborn.de/pluginfile.php/55/mod_resource/content/0/{name}", o, Occupied())
    assert (got.name != name) is reserved
    assert got.suffix == ".md"


def test_review_folder_and_file_names_are_reserved(tmp_path):
    """UD6: `review-<n>` and `review-<n>.md` in an activity folder are taken by the reviews; a download of that name
    gets the collision suffix."""
    from upb_sync.media.folders import reserve

    occupied = Occupied()
    for name in ("review-1", "review-12.md", "Review-3"):
        got = reserve(tmp_path / name, f"/pluginfile.php/1/mod_resource/content/0/{name}", occupied)
        assert got.name != name and got.name.startswith(name.split(".")[0]) and "~" in got.name
    assert reserve(tmp_path / "review.pdf", "/pluginfile.php/1/mod_resource/content/0/review.pdf", occupied).name \
        == "review.pdf"


# Plan download-passes §6 (DP14, DP15): an index of the occupied paths by folder and folded name. The old `_taken`
# and the old `_view` (a full copy) stay here as the oracle.

import random
import unicodedata
from types import SimpleNamespace

from upb_sync.media import folders, sync as media_sync

_Occupied = folders.Occupied


def _old_taken(destination, source_path, occupied):
    if occupied.get(destination, source_path) != source_path:
        return True
    name = paths.fold(destination.name)
    return any(p != destination and p.parent == destination.parent and paths.fold(p.name) == name and q != source_path
               for p, q in occupied.items())


def _old_view(occupied, held, owner):
    mine = media_sync._held("activities", owner) if owner is not None else None
    view = dict(occupied)
    for path, holder in held.items():
        if holder != mine:
            view[path] = holder
    return view


_NAMES = ["Blatt.pdf", "blatt.PDF", "BLATT.pdf", unicodedata.normalize("NFC", "Blätter.pdf"),
          unicodedata.normalize("NFD", "Blätter.pdf"), "instructions.md", "Instructions.MD", "review-3.md",
          "review-12", "online-text.md", "x" * 230 + ".pdf", "Übung 1.pdf", "events.json", "a.mp4", "A.MP4"]
_SOURCES = [f"/pluginfile.php/{n}/mod_resource/content/0/f" for n in range(4)] + ["youtube/abc", "vimp/m7"]


def _replay(seed, old):
    """One random sequence; returns the results (path or 'invalid') and the final occupied and held content."""
    rng = random.Random(seed)
    base = Path("/r/data")
    folders_ = [base / "k0", base / "k0" / "my-submission", base / "k1" / "Sub", base / "k2"]
    run = SimpleNamespace(occupied=dict() if old else _Occupied(), held=dict() if old else _Occupied())
    results = []
    for _ in range(120):
        action = rng.choice(["reserve", "reserve", "reserve", "view", "follow", "setdefault", "hold", "rebuild"])
        destination = rng.choice(folders_) / rng.choice(_NAMES)
        source = rng.choice(_SOURCES)
        try:
            if action == "reserve":
                with_base = rng.random() < 0.5
                if old:
                    with pytest.MonkeyPatch.context() as m:
                        m.setattr(folders, "_taken", _old_taken)
                        got = folders.reserve(destination, source, run.occupied, base=base if with_base else None)
                else:
                    got = folders.reserve(destination, source, run.occupied, base=base if with_base else None)
                results.append(got)
            elif action == "view":
                owner = rng.choice([None, 1, 2])
                if old:
                    with pytest.MonkeyPatch.context() as m:
                        m.setattr(folders, "_taken", _old_taken)
                        got = folders.reserve(destination, source, _old_view(run.occupied, run.held, owner), base=base)
                    run.occupied[got] = source
                else:
                    got = media_sync._reserve(run, destination, source, owner, base)
                results.append(got)
            elif action == "follow" and run.occupied:
                old_path = rng.choice(sorted(run.occupied))
                new_path = rng.choice(folders_) / rng.choice(_NAMES)
                run.occupied[new_path] = run.occupied.pop(old_path)
                if old_path in run.held:
                    run.held[new_path] = run.held.pop(old_path)
            elif action == "setdefault":
                results.append(run.occupied.setdefault(destination, source))
            elif action == "hold":
                run.held[destination] = media_sync._held("activities", rng.choice([1, 2, 3]))
            elif action == "rebuild":
                content, held = dict(run.occupied), dict(run.held)
                run.occupied, run.held = (dict(), dict()) if old else (_Occupied(), _Occupied())
                for p, q in sorted(content.items()):
                    run.occupied.setdefault(p, q)
                run.held.update(held)
        except PathInvalid:
            results.append("invalid")
    return results, dict(run.occupied), dict(run.held)


@pytest.mark.parametrize("seed", range(40))
def test_index_gives_the_same_names_as_the_full_scan_dp14(seed):
    assert _replay(seed, old=False) == _replay(seed, old=True)


def test_taken_never_scans_all_occupied_paths_dp15(monkeypatch):
    from upb_sync.media.folders import Occupied

    base = Path("/r/data")
    run = SimpleNamespace(occupied=Occupied(), held=Occupied())
    for n in range(2000):
        run.occupied[base / f"k{n % 40}" / f"f{n}.pdf"] = f"/pluginfile.php/{n}/x"
    run.held[base / "k1" / "instructions.md"] = media_sync._held("activities", 1)

    def forbidden(*a, **kw):
        raise AssertionError("full scan of the occupied paths")

    for name in ("items", "keys", "values", "__iter__", "__len__"):
        monkeypatch.setattr(Occupied, name, forbidden)
    got = media_sync._reserve(run, base / "k1" / "F41.pdf", "/pluginfile.php/neu/x", None, base)
    assert got != base / "k1" / "F41.pdf" and "~" in got.name  # f41.pdf of another source: a collision
    assert folders.reserve(base / "k2" / "neu.pdf", "/pluginfile.php/neu/y", run.occupied, base=base) \
        == base / "k2" / "neu.pdf"
