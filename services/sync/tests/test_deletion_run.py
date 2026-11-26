"""Deletion phase (spec §5.6; plan deletion §3, §4, §7, §8): DEL1–DEL9, DEL12, DEL14, DEL22, DEL24.

Most cases build a synthetic storage (manifest, state entries and files) and call `deletion.run` with the reading of
one course, as the CLI does after every source wrote. Foreign files are in every scenario: a note, `.stignore`, a
symlink to a file outside the root, a `.stfolder` folder.
"""

import errno
import hashlib
import io
import json
import os
import secrets
from datetime import UTC, datetime

import pytest

from helpers.kills import Injector, injected, snapshot
from upb_sync import deletion
from upb_sync.deletion import CourseReading, Readings
from upb_sync_core.output.log import Log
from upb_sync_core.run import Area, AreaStatus, exit_code
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import state as status
from upb_sync_core.storage.state import FileEntry
from upb_sync_core.storage.storage import Storage

C = 980011
COURSE = "data/WS2026-27/Kurs"
SEC = f"{COURSE}/01 Abschnitt"
NOW = "2026-11-07T10:00:00Z"
FOREIGN = ("notiz.txt", ".stignore", "x.sync-conflict-20261107-1.pdf", ".tmp-x")


# Month-view events for the deletion tests (the builders of the core events tests, which a member test may not import)

EVENTS_NOW = datetime(2026, 10, 27, 10, tzinfo=UTC)


def moodle_event(id, course, time):
    return {"id": id, "name": "Aufgabe", "timestart": int(time.timestamp()), "timeduration": 0, "eventtype": "due",
            "modulename": "assign", "course": {"id": course},
            "url": f"https://panda.uni-paderborn.de/mod/assign/view.php?id={9900000 + id % 1000}"}


class World:
    """A storage with one course: sections, activities and files with state entries."""

    def __init__(self, tmp_path):
        self.root = tmp_path / "root"
        for name in ("data", "state", "logs"):
            (self.root / name).mkdir(parents=True)
        self.outside = tmp_path / "outside.txt"
        self.outside.write_bytes(b"outside")
        self.register = SecretRegister()
        self.stderr = io.StringIO()
        self.log = Log.open_in(self.root / "logs", self.register, strict=True, stderr=self.stderr)
        self.storage = Storage(self.root, self.register, self.log)
        self.state = status.State()
        m = self.state.manifest
        m["courses"][str(C)] = {"path": COURSE, "semester": "WS2026-27", "shortname": "K", "fullname": "Kurs",
                                "url": "u"}
        m["sections"]["10"] = {"course": C, "parent": None, "position": 1, "title": "A", "path": SEC}
        (self.root / SEC).mkdir(parents=True)

    def activity(self, cmid, name, *, flat=False, section=10, module="resource"):
        path = f"{self.state.manifest['sections'][str(section)]['path']}/{name}"
        entry = {"course": C, "section": section, "position": 1, "name": name, "module": module, "url": "u",
                 "path": path}
        if flat:
            entry["file"] = True
        else:
            (self.root / path).mkdir(parents=True, exist_ok=True)
            (self.root / path / "instructions.md").write_text("# A")
        self.state.manifest["activities"][str(cmid)] = entry
        return path

    def file(self, rel, body=None, source=None):
        body = body if body is not None else rel.encode()
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_bytes(body)
        self.state.files.append(FileEntry(source or "/pluginfile.php/1/" + rel.rsplit("/", 1)[1].replace(" ", "_"),
                                          None, len(body), None, hashlib.sha256(body).hexdigest(), rel))
        return rel

    def foreign(self, folder):
        for name in FOREIGN:
            (self.root / folder / name).write_bytes(name.encode())
        (self.root / folder / "link.txt").symlink_to(self.outside)
        (self.root / folder / ".stfolder").mkdir()

    def save(self):
        status.save(self.storage, self.state)

    def baseline(self, *names, **metrics):
        """Health baselines; by default 0 for every metric of the course area: a baseline exists (no first run)
        and H2 and H3 never hit, so only M decides."""
        for name in names or (f"panda:course:{C}",):
            for metric, value in (metrics or {"files": 0, "activities": 0, "sections": 0}).items():
                self.state.health[f"{name}:{metric}"] = value

    def reading(self, **change):
        targets = {f.local_path for f in self.state.files}
        values = dict(course=C, complete=True, sections=frozenset({10}),
                      activities=frozenset(int(k) for k in self.state.manifest["activities"]), seen=frozenset(targets),
                      kept=frozenset(), announcements=frozenset(int(k) for k in self.state.manifest["announcements"]))
        values.update(change)
        values.setdefault("metrics", {"sections": len(values["sections"]), "activities": len(values["activities"]),
                                      "files": len(values["seen"])})
        return CourseReading(**values)

    def run(self, reading=None, *, areas=None, scope="full", readings=None):
        areas = areas if areas is not None else [Area(f"panda:course:{C}", AreaStatus.COMPLETE),
                                                 Area(f"panda:announcements:{C}", AreaStatus.COMPLETE)]
        readings = readings or Readings(courses={C: reading or self.reading()})
        result = deletion.run(self.storage, self.log, areas, readings, scope, now=NOW)
        self.state = status.load(self.storage)
        return result

    def lines(self):
        (file,) = (self.root / "logs").glob("*.log")
        return [json.loads(z) for z in file.read_text().splitlines()]

    def steps(self, step):
        return [z for z in self.lines() if z.get("step") == step]

    def exists(self, rel):
        return os.path.lexists(self.root / rel)


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    yield w
    w.log.close()


def _foreign_unchanged(world, folder):
    for name in FOREIGN:
        assert (world.root / folder / name).read_bytes() == name.encode()
    assert os.readlink(world.root / folder / "link.txt") == str(world.outside)
    assert world.outside.read_bytes() == b"outside" and (world.root / folder / ".stfolder").is_dir()


# DEL3: a vanished file, a part of an unfinished download

def test_vanished_file_goes_with_its_entry_and_logs_a_count_del3(world):
    a = world.activity(1, "Folien")
    keep = world.file(f"{a}/a.pdf")
    gone = world.file(f"{a}/b.pdf")
    world.baseline(files=2)
    world.save()
    areas = world.run(world.reading(seen=frozenset({keep})))
    assert exit_code(areas) == 0
    assert world.exists(keep) and not world.exists(gone)
    assert [f.local_path for f in world.state.files] == [keep]
    (line,) = world.steps("deleted")
    assert (line["comparison"], line["count"], line["ids"], line["source"]) == ("file", 1, [C], "panda")
    assert "data/" not in json.dumps(world.lines())


def test_part_of_an_unfinished_download_goes_with_its_raw_file_ds_r3_del3(world):
    a = world.activity(1, "Folien")
    world.state.parts["a" * 16] = {"target": f"{a}/c.pdf", "source_path": "/pluginfile.php/1/c.pdf", "length": 3}
    (world.root / "state/parts").mkdir()
    (world.root / "state/parts" / ("a" * 16 + ".part")).write_bytes(b"abc")
    world.baseline()
    world.save()
    world.run(world.reading(seen=frozenset()))
    assert world.state.parts == {} and not (world.root / "state/parts" / ("a" * 16 + ".part")).exists()


# DEL2: only own content

def test_foreign_content_stays_and_holds_its_folder_del2(world):
    a = world.activity(1, "Folien")
    world.file(f"{a}/a.pdf")
    world.foreign(a)
    world.baseline()
    world.save()
    world.run(world.reading(activities=frozenset(), seen=frozenset()))
    assert not world.exists(f"{a}/a.pdf") and not world.exists(f"{a}/instructions.md")
    _foreign_unchanged(world, a)
    assert "1" not in world.state.manifest["activities"]  # nothing own is left below its path
    (skip,) = world.steps("deletion_skipped")
    assert (skip["comparison"], skip["ids"], skip["count"]) == ("foreign_content", [C], 1)


def test_own_path_as_symlink_stays_and_its_entry_goes_del2(world):
    a = world.activity(1, "Folien")
    world.file(f"{a}/a.pdf")
    world.file(f"{a}/b.pdf")
    os.unlink(world.root / a / "b.pdf")
    os.symlink(world.outside, world.root / a / "b.pdf")
    world.baseline(files=2)
    world.save()
    world.run(world.reading(seen=frozenset({f"{a}/a.pdf"})))
    assert os.readlink(world.root / a / "b.pdf") == str(world.outside) and world.outside.read_bytes() == b"outside"
    assert [f.local_path for f in world.state.files] == [f"{a}/a.pdf"]
    (skip,) = world.steps("deletion_skipped")
    assert skip["comparison"] == "not_regular"


def test_folder_through_a_symlink_is_never_followed_del2(world, tmp_path):
    outside = tmp_path / "outside-folder"
    outside.mkdir()
    (outside / "a.pdf").write_bytes(b"own name, foreign place")
    a = world.activity(1, "Folien")
    world.file(f"{a}/sub/a.pdf")
    (world.root / a / "sub/a.pdf").unlink()
    (world.root / a / "sub").rmdir()
    (world.root / a / "sub").symlink_to(outside)
    world.baseline()
    world.save()
    world.run(world.reading(activities=frozenset()))
    assert (outside / "a.pdf").read_bytes() == b"own name, foreign place"
    assert (world.root / a / "sub").is_symlink()


# DEL4: parts not read on purpose stay

def test_kept_subtrees_stay_byte_identical_del4(world):
    a = world.activity(1, "Aufgabe", module="assign")
    own = world.file(f"{a}/my-submission/loesung.pdf")
    (world.root / a / "my-submission/online-text.md").write_text("Text")
    q = world.activity(2, "Test", module="quiz")
    world.state.manifest["reviews"]["5"] = {"course": C, "cmid": 2, "number": 1, "path": f"{q}/review-1.md"}
    (world.root / q / "review-1.md").write_text("Review")
    review_file = world.file(f"{q}/review-1/bild.png")
    other = world.file(f"{COURSE}/02 Weg/x.pdf")
    world.baseline()
    world.save()
    before = snapshot(world.root, "data")
    world.run(world.reading(seen=frozenset(), kept=frozenset({a, f"{q}/review-1.md", f"{q}/review-1"})))
    after = snapshot(world.root, "data")
    assert {k: v for k, v in before.items() if k.startswith((a, q))} == {
        k: v for k, v in after.items() if k.startswith((a, q))}
    assert world.exists(own) and world.exists(review_file) and not world.exists(other)


def test_incomplete_announcements_keep_the_folder_and_the_rest_goes_del4(world):
    world.state.manifest["announcements"]["7"] = {"course": C, "date": "2026-10-01", "title": "N",
                                                  "path": f"{COURSE}/announcements/2026-10-01 N.md"}
    (world.root / COURSE / "announcements").mkdir()
    (world.root / COURSE / "announcements/2026-10-01 N.md").write_text("N")
    attachment = world.file(f"{COURSE}/announcements/2026-10-01 N/a.pdf")
    gone = world.file(f"{SEC}/x.pdf")
    world.baseline()
    world.save()
    world.run(world.reading(seen=frozenset(), announcements=None),
              areas=[Area(f"panda:course:{C}", AreaStatus.COMPLETE)])
    assert world.exists(attachment) and world.exists(f"{COURSE}/announcements/2026-10-01 N.md")
    assert "7" in world.state.manifest["announcements"] and not world.exists(gone)


# DEL5: activity, section, D40 content

def test_vanished_activity_folder_and_flat_file_go_with_entries_del5(world):
    a = world.activity(1, "Folien")
    world.file(f"{a}/sub/a.pdf")
    (world.root / a / "my-submission").mkdir()
    (world.root / a / "my-submission/online-text.md").write_text("T")
    flat = world.activity(2, "Blatt.pdf", flat=True)
    world.file(flat)
    world.activity(3, "Bleibt")
    world.baseline(activities=3)
    world.save()
    world.run(world.reading(activities=frozenset({3}), seen=frozenset()))
    assert not world.exists(a) and not world.exists(flat)
    assert set(world.state.manifest["activities"]) == {"3"} and world.state.files == []
    counts = {z["comparison"]: z["count"] for z in world.steps("deleted")}
    assert counts == {"activity": 2, "file": 2}


def test_empty_vanished_section_is_removed_del5(world):
    sub = f"{SEC}/01 Unter"
    world.state.manifest["sections"]["11"] = {"course": C, "parent": 10, "position": 1, "title": "U", "path": sub}
    (world.root / sub).mkdir()
    world.baseline()
    world.save()
    world.run(world.reading(sections=frozenset({10})))
    assert not world.exists(sub) and set(world.state.manifest["sections"]) == {"10"}
    areas = world.run(world.reading(sections=frozenset()))  # 1 → 0 sections: H3 defers
    assert exit_code(areas) == 2 and world.exists(SEC)
    world.run(world.reading(sections=frozenset()))  # confirmed
    assert not world.exists(SEC) and world.state.manifest["sections"] == {}


def test_d40_content_of_a_vanished_activity_stays_with_its_entry_del5(world):
    q = world.activity(2, "Test", module="quiz")
    world.state.manifest["reviews"]["5"] = {"course": C, "cmid": 2, "number": 1, "path": f"{q}/review-1.md"}
    (world.root / q / "review-1.md").write_text("Review")
    (world.root / q / "feedback.md").write_text("Gut")
    review_file = world.file(f"{q}/review-1/bild.png")
    other = world.file(f"{q}/aufgabe.pdf")
    world.baseline()
    world.save()
    world.run(world.reading(activities=frozenset(), sections=frozenset(), seen=frozenset()))
    assert world.exists(f"{q}/review-1.md") and world.exists(review_file) and world.exists(f"{q}/feedback.md")
    assert not world.exists(other) and not world.exists(f"{q}/instructions.md")
    assert "2" in world.state.manifest["activities"] and "5" in world.state.manifest["reviews"]
    assert "10" in world.state.manifest["sections"]  # the D40 content below holds the section


# DEL6: announcements

def test_removed_announcement_goes_with_attachments_and_entry_del6(world):
    world.state.manifest["announcements"]["7"] = {"course": C, "date": "2026-10-01", "title": "N",
                                                  "path": f"{COURSE}/announcements/2026-10-01 N.md"}
    (world.root / COURSE / "announcements").mkdir()
    (world.root / COURSE / "announcements/2026-10-01 N.md").write_text("N")
    world.file(f"{COURSE}/announcements/2026-10-01 N/a.pdf")
    world.baseline(f"panda:announcements:{C}", announcements=0)
    world.baseline()
    world.save()
    world.run(world.reading(announcements=frozenset(), seen=frozenset()))
    assert not world.exists(f"{COURSE}/announcements") and world.state.manifest["announcements"] == {}
    assert world.state.files == []
    assert {z["comparison"] for z in world.steps("deleted")} == {"announcement"}


# DEL8: an incomplete area holds only itself

def test_incomplete_course_keeps_everything_and_a_complete_one_deletes_del8(world):
    a = world.activity(1, "Folien")
    gone = world.file(f"{a}/a.pdf")
    other = 980013
    world.state.manifest["courses"][str(other)] = {"path": "data/WS2026-27/B", "semester": "WS2026-27",
                                                   "shortname": "B", "fullname": "B", "url": "u"}
    b_file = world.file("data/WS2026-27/B/x.pdf")
    world.baseline(f"panda:course:{C}", f"panda:course:{other}")
    world.save()
    before = snapshot(world.root, "data")
    readings = Readings(courses={C: world.reading(seen=frozenset()),
                                 other: world.reading(course=other, sections=frozenset(), activities=frozenset(),
                                                      seen=frozenset())})
    areas = world.run(readings=readings, areas=[Area(f"panda:course:{C}", AreaStatus.INCOMPLETE,
                                                     "download_incomplete"),
                                                Area(f"panda:course:{other}", AreaStatus.COMPLETE)])
    assert exit_code(areas) == 1
    assert world.exists(gone) and not world.exists(b_file)
    assert {k: v for k, v in snapshot(world.root, "data").items() if k.startswith(COURSE)} == {
        k: v for k, v in before.items() if k.startswith(COURSE)}


# DEL12: defer and confirm

def _eight_files(world):
    a = world.activity(1, "Folien")
    return [world.file(f"{a}/{n}.pdf") for n in "abcdefgh"]


def test_mass_deletion_is_deferred_then_confirmed_del12(world):
    files = _eight_files(world)
    world.baseline(files=8)
    world.save()
    tree = snapshot(world.root, "data")
    areas = world.run(world.reading(seen=frozenset(files[5:])))
    assert exit_code(areas) == 2 and snapshot(world.root, "data") == tree
    entry = world.state.deferred[f"panda:course:{C}"]
    assert entry == {"since": NOW, "rule": "h2", "candidates": sorted(f"file:{f}" for f in files[:5])}
    assert world.state.health[f"panda:course:{C}:files"] == 8  # the baseline stays
    (line,) = world.steps("deletion_deferred")
    assert (line["level"], line["error"], line["comparison"], line["metric"], line["value"], line["count"]) == (
        "warning", "deletion_deferred", "h2", "files", 3, 5)
    areas = world.run(world.reading(seen=frozenset(files[5:])))
    assert exit_code(areas) == 0 and all(not world.exists(f) for f in files[:5]) and world.state.deferred == {}
    (line,) = world.steps("deletion_confirmed")
    assert (line["comparison"], line["count"]) == ("h2", 5)
    assert world.state.health[f"panda:course:{C}:files"] == 3


def test_recovered_inventory_drops_the_deferral_del12(world):
    files = _eight_files(world)
    world.baseline()
    world.save()
    world.run(world.reading(seen=frozenset(files[5:])))
    areas = world.run(world.reading())
    assert exit_code(areas) == 0 and world.state.deferred == {} and all(world.exists(f) for f in files)


def test_incomplete_area_keeps_its_deferral_del12(world):
    files = _eight_files(world)
    world.baseline()
    world.save()
    world.run(world.reading(seen=frozenset(files[5:])))
    deferred = world.state.deferred
    world.run(world.reading(seen=frozenset(files[5:])), areas=[Area(f"panda:course:{C}", AreaStatus.INCOMPLETE)])
    assert world.state.deferred == deferred and all(world.exists(f) for f in files)


def test_changing_candidates_are_checked_again_ds_r1_del12(world):
    files = _eight_files(world)
    world.baseline()
    world.save()
    world.run(world.reading(seen=frozenset(files[5:])))
    assert len(world.state.deferred[f"panda:course:{C}"]["candidates"]) == 5
    areas = world.run(world.reading(seen=frozenset(files[:5])))  # A–E back, F–H missing (3 of 8 is < 50 %)
    assert exit_code(areas) == 0 and all(not world.exists(f) for f in files[5:])
    assert world.state.deferred == {}


def test_partial_overlap_confirms_the_overlap_ds_r1_del12(world):
    a = world.activity(1, "Folien")
    files = [world.file(f"{a}/{n}.pdf") for n in "abcdef"]
    world.baseline()
    world.save()
    world.run(world.reading(seen=frozenset(files[3:])))  # A–C deferred (3 of 6)
    areas = world.run(world.reading(seen=frozenset(files[:2])))  # C–F missing: C confirmed, D–F new (3 of 6)
    assert exit_code(areas) == 2
    assert not world.exists(files[2]) and all(world.exists(f) for f in files[3:])
    assert world.state.deferred[f"panda:course:{C}"]["candidates"] == sorted(f"file:{f}" for f in files[3:])
    assert world.state.deferred[f"panda:course:{C}"]["rule"] == "mass"


def test_partial_runs_never_confirm_del12(world):
    files = _eight_files(world)
    world.baseline()
    world.save()
    world.run(world.reading(seen=frozenset(files[5:])))
    before = snapshot(world.root, "data", "state")
    world.run(world.reading(seen=frozenset(files[5:])), scope="partial")
    assert snapshot(world.root, "data", "state") == before


# DEL14: first run, lost state

def test_first_run_deletes_nothing_and_sets_the_baseline_del14(world):
    a = world.activity(1, "Folien")
    gone = world.file(f"{a}/a.pdf")
    world.save()
    areas = world.run(world.reading(seen=frozenset()))
    assert exit_code(areas) == 0 and world.exists(gone)
    assert world.state.health[f"panda:course:{C}:files"] == 0 and world.state.deferred == {}
    world.run(world.reading(seen=frozenset()))
    assert not world.exists(gone)


def test_lost_state_leaves_old_files_as_foreign_del14(world):
    a = world.activity(1, "Folien")
    old = world.file(f"{a}/a.pdf")
    world.baseline()
    world.state.files = []  # the state no longer knows the file
    world.save()
    world.run(world.reading(seen=frozenset(), activities=frozenset()))
    assert world.exists(old) and "1" not in world.state.manifest["activities"]


# DEL22: OSError

def test_eacces_keeps_file_and_entry_and_the_rest_goes_del22(world, monkeypatch):
    a = world.activity(1, "Folien")
    files = [world.file(f"{a}/{n}.pdf") for n in "ab"]
    world.baseline()
    world.save()
    with injected(monkeypatch, Injector(at=1, error=errno.EACCES, only={"unlink"})):
        areas = world.run(world.reading(seen=frozenset()))
    assert exit_code(areas) == 1
    assert world.exists(files[0]) and not world.exists(files[1])
    assert [f.local_path for f in world.state.files] == [files[0]]
    (line,) = [z for z in world.lines() if z.get("step") == "delete"]
    assert (line["level"], line["error"], line["ids"]) == ("error", "os_error", [C])
    areas = world.run(world.reading(seen=frozenset()))
    assert exit_code(areas) == 0 and not world.exists(files[0]) and world.state.files == []


def test_eacces_inside_a_vanished_activity_keeps_its_entry_del22(world, monkeypatch):
    a = world.activity(1, "Folien")
    world.file(f"{a}/a.pdf")
    world.baseline()
    world.save()
    with injected(monkeypatch, Injector(at=1, error=errno.EACCES, only={"unlink"})):
        world.run(world.reading(activities=frozenset(), seen=frozenset()))
    assert "1" in world.state.manifest["activities"] and world.exists(f"{a}/a.pdf")
    world.run(world.reading(activities=frozenset(), seen=frozenset()))
    assert "1" not in world.state.manifest["activities"] and not world.exists(a)


# DEL24: secrets in foreign names

def test_secret_in_a_foreign_name_reaches_no_output_del24(world, capsys):
    from helpers.secret_scan import _hit, _variants

    secret = secrets.token_hex(12)
    world.register.remember(secret)
    a = world.activity(1, "Folien")
    world.file(f"{a}/a.pdf")
    (world.root / a / f"notiz-{secret}.txt").write_text("x")
    (world.root / a / f"ordner-{secret}").mkdir()
    world.baseline()
    world.save()
    world.run(world.reading(activities=frozenset(), seen=frozenset()))
    assert world.exists(f"{a}/notiz-{secret}.txt")
    out = capsys.readouterr()
    for text in (out.out, out.err, world.stderr.getvalue(), (world.root / "state/state.json").read_text(),
                 *(p.read_text() for p in (world.root / "logs").glob("*.log"))):
        assert not _hit(text.encode(), _variants(secret))


# DEL1: a partial scope changes nothing at all

def test_partial_scope_changes_neither_tree_nor_state_del1(world):
    a = world.activity(1, "Folien")
    world.file(f"{a}/a.pdf")
    world.baseline()
    world.save()
    before = snapshot(world.root, "data", "state")
    world.run(world.reading(seen=frozenset(), activities=frozenset()), scope="partial")
    assert snapshot(world.root, "data", "state") == before


# DEL1: only a full run deletes (the CLI with sources that report a due deletion)

class _Fake:
    needs_credentials = False

    def __init__(self, name, world, **window):
        self.name, self.world = name, world
        self.readings = {}

    def sync(self, environment):
        if self.name != "panda":
            return [Area(self.name, AreaStatus.COMPLETE)]
        self.readings = {C: self.world.reading(activities=frozenset(), seen=frozenset())}
        return [Area("panda:course-list", AreaStatus.COMPLETE), Area(f"panda:course:{C}", AreaStatus.COMPLETE),
                Area(f"panda:announcements:{C}", AreaStatus.COMPLETE)]


def _mtimes(root):
    return {p: p.lstat().st_mtime_ns for p in (root / "data").rglob("*")}


@pytest.mark.parametrize("arguments", [["--source", "panda"], ["--source", "panda", "--course", str(C)],
                                       ["--source", "paul"]])
def test_partial_runs_delete_nothing_and_a_full_run_deletes_del1(world, monkeypatch, arguments):
    from upb_sync import cli

    a = world.activity(1, "Folien")
    world.file(f"{a}/a.pdf")
    world.foreign(SEC)
    world.baseline()
    world.save()
    (world.root / "config").mkdir()
    monkeypatch.setenv("SYNC_ROOT", str(world.root))
    for name in ("panda", "paul", "uni-web"):
        monkeypatch.setitem(cli.SOURCES, name, lambda name=name, **window: _Fake(name, world, **window))
    tree, mtimes = snapshot(world.root, "data"), _mtimes(world.root)
    before = json.loads((world.root / "state/state.json").read_text())
    assert cli.main(arguments) == 0
    assert snapshot(world.root, "data") == tree and _mtimes(world.root) == mtimes
    after = json.loads((world.root / "state/state.json").read_text())
    assert [r["scope"] for r in after.pop("runs")] == ["partial"] and before.pop("runs") == []
    assert after == before
    assert cli.main([]) == 0
    assert not world.exists(a) and json.loads((world.root / "state/state.json").read_text())["runs"][-1]["scope"] == "full"
    _foreign_unchanged(world, SEC)


# Full runs of the real PANDA source against the test server, then the deletion phase (DEL5, DEL9)

def _full_run(course, root=None, videos=True):
    """`upb-sync` without selection for PANDA: every course, then the deletion phase as the CLI calls it."""
    from upb_sync.sources.panda import PandaSource
    from helpers.media_course import NOW as PANDA_NOW

    u = course.environment(root, videos)
    source = PandaSource(now=PANDA_NOW)
    areas = source.sync(u)
    return deletion.run(u.storage, u.log, areas, Readings.of([source]), "full"), u


def _course_areas_complete(areas):
    bad = [(a.name, a.error) for a in areas if a.status is not AreaStatus.COMPLETE and a.name != "panda:encoding"]
    assert not bad, bad


@pytest.fixture
def media_course(panda, net):
    from helpers.media_course import MediaCourse

    return MediaCourse(panda, net)


def _resource_course(course, *, text=True, version=1):
    from helpers.media_course import source

    course.serve(source("x.pdf", version), f"%PDF Fassung {version}".encode() * 50)
    course.redirects[9900301] = source("x.pdf", version)
    if text:
        course.texts[9900301] = "<p>Bitte lesen.</p>"
    else:
        course.texts.pop(9900301, None)
    course.set([(9700301, "General", []), (9700302, "Teil", [(9900301, "Lecture 1", "resource"),
                                                             (9900302, "Blatt", "page")])])
    course.pages[9900302] = "<p>Seite</p>"


def test_vanished_resource_goes_in_a_full_run_of_the_real_source_del5(media_course):
    course = media_course
    _resource_course(course)
    areas, u = _full_run(course)
    _course_areas_complete(areas)
    state = status.load(u.storage)
    folder = u.storage.root / state.manifest["activities"]["9900301"]["path"]
    assert (folder / "x.pdf").is_file()
    note = folder / "notiz.txt"
    note.write_text("meins")
    course.set([(9700301, "General", []), (9700302, "Teil", [(9900302, "Blatt", "page")])])
    areas, u = _full_run(course)  # its only file goes from 1 to 0: H3 defers
    assert exit_code(areas) == 2 and (folder / "x.pdf").is_file()
    assert {a.name for a in areas if a.status is AreaStatus.DEFERRED} == {"panda:course:980013"}
    areas, u = _full_run(course)  # the same state again: confirmed
    _course_areas_complete(areas)
    state = status.load(u.storage)
    assert "9900301" not in state.manifest["activities"] and not (folder / "x.pdf").exists()
    assert note.read_text() == "meins" and not (folder / "instructions.md").exists()
    assert not any(f.local_path.startswith(folder.relative_to(u.storage.root).as_posix()) for f in state.files)


def test_loaded_videos_survive_full_runs_with_videos_off_eo_f(media_course, clips):
    """Plan env-options §F (D590): SYNC_VIDEOS=off loads nothing, and no deletion phase treats what was loaded
    before as vanished: the file and its state entry stay through every full run, with not one request for it."""
    from helpers.encoding_service import encode_jobs
    from helpers.media_course import source

    course = media_course
    course.serve(source("lecture.mp4"), clips["aac"].read_bytes(), content_type="video/mp4")
    course.redirects[9900301] = source("lecture.mp4")
    course.set([(9700301, "General", []), (9700302, "Teil", [(9900301, "Lecture", "resource"),
                                                             (9900302, "Blatt", "page")])])
    course.pages[9900302] = "<p>Seite</p>"
    areas, u = _full_run(course)
    assert [a for a in areas if a.status is not AreaStatus.COMPLETE and a.name != "panda:encoding"] == []
    encode_jobs(u.storage)
    video = u.storage.root / status.load(u.storage).manifest["activities"]["9900301"]["path"]
    assert video.is_file()
    before = (video.read_bytes(), video.stat().st_ino, status.load(u.storage).files)
    start = len(course.net.server.requests)
    for _ in range(3):  # a deletion phase that miscounts the video would defer (H3) or delete it within three runs
        areas, u = _full_run(course, videos=False)
        assert [a for a in areas if a.status is not AreaStatus.COMPLETE and a.name != "panda:encoding"] == []
        assert (video.read_bytes(), video.stat().st_ino, status.load(u.storage).files) == before
    assert course.file_requests(start) == []
    assert "9900301" in status.load(u.storage).manifest["activities"]


def test_two_resources_of_one_video_source_both_survive_videos_off_eo_r1(media_course, clips):
    """EO-R1: two single-file activities with the same source keep both files through full runs with videos off."""
    from helpers.encoding_service import encode_jobs
    from helpers.media_course import source

    course = media_course
    course.serve(source("lecture.mp4"), clips["aac"].read_bytes(), content_type="video/mp4")
    course.redirects[9900301] = course.redirects[9900303] = source("lecture.mp4")
    course.set([(9700301, "General", []), (9700302, "Teil", [(9900301, "Lecture", "resource"),
                                                             (9900303, "Lecture B", "resource"),
                                                             (9900302, "Blatt", "page")])])
    course.pages[9900302] = "<p>Seite</p>"
    areas, u = _full_run(course)
    assert [a for a in areas if a.status is not AreaStatus.COMPLETE and a.name != "panda:encoding"] == []
    encode_jobs(u.storage)
    manifest = status.load(u.storage).manifest["activities"]
    videos = [u.storage.root / manifest[c]["path"] for c in ("9900301", "9900303")]
    assert all(v.is_file() for v in videos) and videos[0] != videos[1]
    before = [(v.read_bytes(), v.stat().st_ino) for v in videos]
    start = len(course.net.server.requests)
    for _ in range(3):
        areas, u = _full_run(course, videos=False)
        assert [a for a in areas if a.status is not AreaStatus.COMPLETE and a.name != "panda:encoding"] == []
        assert [(v.read_bytes(), v.stat().st_ino) for v in videos] == before
    assert course.file_requests(start) == [] and len(status.load(u.storage).files) == 2


@pytest.mark.parametrize("text", [True, False], ids=["folder", "fold"])
def test_older_version_goes_and_the_new_one_takes_its_name_del9(media_course, text):
    course = media_course
    _resource_course(course)
    areas, u = _full_run(course)  # first full run: baselines only
    _course_areas_complete(areas)
    root = u.storage.root
    state = status.load(u.storage)
    folder = root / state.manifest["activities"]["9900301"]["path"]
    assert (folder / "x.pdf").read_bytes().startswith(b"%PDF Fassung 1")
    _resource_course(course, text=text, version=2)
    areas, u = _full_run(course)  # the new version beside the old one, the old one goes at the end of the run
    _course_areas_complete(areas)
    newer = [p for p in folder.iterdir() if p.name.startswith("x~")]
    assert len(newer) == 1 and newer[0].read_bytes().startswith(b"%PDF Fassung 2")
    assert not (folder / "x.pdf").exists()
    inode = newer[0].stat().st_ino
    start = len(course.file_requests())
    areas, u = _full_run(course)  # the new version takes the name; nothing is loaded again
    _course_areas_complete(areas)
    state = status.load(u.storage)
    entry = state.manifest["activities"]["9900301"]
    if text:
        assert (folder / "x.pdf").stat().st_ino == inode and not newer[0].exists()
    else:
        assert entry.get("file") is True and (root / entry["path"]).stat().st_ino == inode and not folder.exists()
    assert all(r.endswith("x.pdf") for r in course.file_requests(start))  # at most a revalidation
    assert [f for f in state.files if "~" in f.local_path] == []


# DEL10: events per store and candidate (plan §3.5)

def _month_events(course, ids):
    return [moodle_event(i, course, datetime(2026, 10, 5 + i % 20, 10, tzinfo=UTC)) for i in ids]


def _panda_events(world, delivered, listing=None):
    """The PANDA source of one run for events only: prepare and write without release, as `PandaSource.sync`;
    with `listing` also the complete course list of the run."""
    from types import SimpleNamespace
    from upb_sync_core.events.panda import PandaDestinations, PandaEventsRaw, prepare_panda, write_panda

    u = SimpleNamespace(storage=world.storage, register=world.register, log=world.log)
    targets = PandaDestinations({c: world.root / f"data/WS2026-27/K{c}" for c in (980001, 980002)}, {})
    months = {(2026, 10): {"weeks": [{"days": [{"events": [e for c, ids in delivered.items()
                                                            for e in _month_events(c, ids)]}]}]}}
    raw = PandaEventsRaw(b"BEGIN:VCALENDAR\nEND:VCALENDAR", EVENTS_NOW, months, EVENTS_NOW, ())
    plan = prepare_panda(u, raw, targets, now=EVENTS_NOW)
    state = status.load(world.storage)
    areas = write_panda(u, plan, state, complete=plan.complete, delete=frozenset())
    status.save(world.storage, state)
    source = SimpleNamespace(name="panda", readings={}, events_plan=plan, listing=listing)
    if listing is not None:
        areas = [*areas, Area("panda:course-list", AreaStatus.COMPLETE)]
    return deletion.run(world.storage, world.log, list(areas), Readings.of([source]), "full", now=NOW)


def _store(world, course):
    from upb_sync_core.events.store import read

    return {t.id for t in read(world.storage, f"course-{course}", world.root / f"data/WS2026-27/K{course}/events.json")
            .events}


def _ids(*letters, base=9000000):
    return [base + ord(x) - ord("A") + 1 for x in letters]


def test_mixed_case_deferred_events_confirm_new_ones_deferred_again_ds_r6_del10(world):
    eight = _ids(*"ABCDEFGH")
    assert exit_code(_panda_events(world, {980001: eight})) == 0  # first run: baselines only
    areas = _panda_events(world, {980001: _ids(*"FGH")})
    assert exit_code(areas) == 2 and _store(world, 980001) == {f"panda:event:{i}" for i in eight}
    deferred = status.load(world.storage).deferred["events:course-980001"]
    assert deferred["rule"] == "h2" and deferred["candidates"] == sorted(
        f"event:course-980001:panda:event:{i}" for i in _ids(*"ABCDE"))
    areas = _panda_events(world, {980001: _ids(*"ABH")})  # C–G missing
    assert exit_code(areas) == 2
    assert _store(world, 980001) == {f"panda:event:{i}" for i in _ids(*"ABFGH")}
    deferred = status.load(world.storage).deferred["events:course-980001"]
    assert deferred["candidates"] == sorted(f"event:course-980001:panda:event:{i}" for i in _ids(*"FG"))
    (line,) = [z for z in world.steps("deleted") if z["comparison"] == "events"]
    assert (line["count"], line["ids"], line["source"]) == (3, [980001], "panda")


def test_two_stores_of_one_subsource_are_decided_apart_ds_r6_del10(world):
    eight = _ids(*"ABCDEFGH")
    other = _ids(*"ABCDEFGH", base=9000100)
    _panda_events(world, {980001: eight, 980002: other})
    areas = _panda_events(world, {980001: _ids(*"FGH"), 980002: other[1:]})
    assert exit_code(areas) == 2
    assert _store(world, 980001) == {f"panda:event:{i}" for i in eight}
    assert _store(world, 980002) == {f"panda:event:{i}" for i in other[1:]}
    assert set(status.load(world.storage).deferred) == {"events:course-980001"}


def test_a_small_removal_is_executed_at_once_del10(world):
    eight = _ids(*"ABCDEFGH")
    _panda_events(world, {980001: eight})
    _panda_events(world, {980001: eight[:7]})  # one missing, small: deleted
    assert _store(world, 980001) == {f"panda:event:{i}" for i in eight[:7]}


def _tombstones(world, key="course-980001"):
    from upb_sync_core.events import tombstones
    path = world.root / "state" / tombstones.FILE
    return set(json.loads(path.read_text())["removed"].get(key, {})) if path.exists() else set()


def test_released_deletion_leaves_a_tombstone_deferred_and_first_run_none_cc2(world):
    eight = _ids(*"ABCDEFGH")
    _panda_events(world, {980001: eight})  # first run: baselines only
    assert _tombstones(world) == set()
    _panda_events(world, {980001: _ids(*"FGH")})  # five missing: deferred (H2)
    assert _tombstones(world) == set() and status.load(world.storage).deferred
    _panda_events(world, {980001: _ids(*"FGH")})  # confirmed: removed with tombstones
    assert _tombstones(world) == {f"panda:event:{i}" for i in _ids(*"ABCDE")}
    _panda_events(world, {980001: _ids(*"AFGH")})  # A comes back: its tombstone goes
    assert _tombstones(world) == {f"panda:event:{i}" for i in _ids(*"BCDE")}


# DEL15–DEL17, DEL22 (DS-R2): courses outside the window and semester parts (plan §5)

from upb_sync.deletion import CourseListing  # noqa: E402

OLD = "SS2025"


def _course(world, course, *, semester=OLD, role="student", files=1, unassigned=False):
    """A synced course with a section, an activity, files, generated files and its event store."""
    folder = f"data/unassigned/K{course}" if unassigned else f"data/{semester}/K{course}"
    m = world.state.manifest
    m["courses"][str(course)] = {"path": folder, "semester": semester, "shortname": f"K{course}",
                                 "fullname": "K", "url": "u"}
    m["sections"][str(course * 10)] = {"course": course, "parent": None, "position": 1, "title": "S",
                                       "path": f"{folder}/01 S"}
    m["activities"][str(course * 10 + 1)] = {"course": course, "section": course * 10, "position": 1, "name": "A",
                                             "module": "resource", "url": "u", "path": f"{folder}/01 S/A"}
    (world.root / folder / "01 S/A").mkdir(parents=True)
    for name in ("instructions.md", "grades.md", "events.json", "events.md"):
        (world.root / folder / name).write_text(name)
    (world.root / folder / "01 S/A/instructions.md").write_text("i")
    for n in range(files):
        world.file(f"{folder}/01 S/A/f{n}.pdf")
    (world.root / "state/events").mkdir(exist_ok=True)
    (world.root / f"state/events/course-{course}.json").write_text('{"events": []}')
    world.state.courses[str(course)] = {"semester": semester, "shortname": f"K{course}", "inprogress": False,
                                        "role": role}
    return folder


def _general(world, semester):
    (world.root / f"data/{semester}/general").mkdir(parents=True, exist_ok=True)
    for name in ("events.json", "events.md", "timetable.json"):
        (world.root / f"data/{semester}/general/{name}").write_text(name)
    (world.root / "state/events").mkdir(exist_ok=True)
    for key in (f"general-{semester}", f"timetable-{semester}"):
        (world.root / f"state/events/{key}.json").write_text('{"events": []}')


def _listing(listed=(), kept=(), oldest="WS2026-27", delivered=()):
    return CourseListing(frozenset(listed), frozenset(kept), oldest, frozenset(delivered))


def _course_list_run(world, listing, *, complete=True, baseline=True):
    if baseline:
        world.state.health["panda:course-list:courses"] = 0
        world.save()
    areas = [Area("panda:course-list", AreaStatus.COMPLETE if complete else AreaStatus.INCOMPLETE)]
    return world.run(areas=areas, readings=Readings(listing=listing))


def _without_course_section(world):
    """The fixture's own course C stays (row 4) and is not part of the scenarios here."""
    world.state.manifest["courses"].clear()
    world.state.manifest["sections"].clear()


def test_course_of_row_6_goes_with_everything_and_its_store_is_retired_del15(world):
    _without_course_section(world)
    folder = _course(world, 1, files=2)
    world.save()
    book = {"version": 1, "removed": {k: {"panda:event:1": {"at": NOW, "activity": None, "type": "other"}}
                                      for k in ("course-1", "course-2")}}
    (world.root / "state/event-tombstones.json").write_text(json.dumps(book))
    areas = _course_list_run(world, _listing(listed={1}))
    assert exit_code(areas) == 0
    assert set(json.loads((world.root / "state/event-tombstones.json").read_text())["removed"]) == {"course-2"}  # CC3
    assert not world.exists(folder) and not world.exists(f"data/{OLD}")
    s = world.state
    assert s.manifest["courses"] == {} and s.manifest["sections"] == {} and s.manifest["activities"] == {}
    assert s.files == [] and "1" not in s.courses and not (world.root / "state/events/course-1.json").exists()
    assert s.retired_stores == {"course-1": NOW}
    (line,) = [z for z in world.steps("deleted") if z["comparison"] == "course"]
    assert (line["ids"], line["count"]) == ([1], 2)


@pytest.mark.parametrize("case", ["teaching", "unclear", "no_role", "kept", "unassigned", "incomplete_list"])
def test_protected_courses_stay_byte_identical_del15(world, case):
    _without_course_section(world)
    role = {"teaching": "teaching", "unclear": "unclear", "no_role": None}.get(case, "student")
    folder = _course(world, 1, role=role, unassigned=case == "unassigned")
    if role is None:
        del world.state.courses["1"]["role"]
    world.save()
    before = snapshot(world.root, "data", "state")
    _course_list_run(world, _listing(listed={1}, kept={1} if case == "kept" else ()),
                     complete=case != "incomplete_list")
    after = snapshot(world.root, "data", "state")
    assert {k: v for k, v in after.items() if k != "state/state.json"} == {
        k: v for k, v in before.items() if k != "state/state.json"}
    assert world.exists(folder) and "1" in world.state.manifest["courses"]


def test_course_vanished_from_the_list_goes_unless_unassigned_or_teaching_del15(world):
    _without_course_section(world)
    gone = _course(world, 1)
    unassigned = _course(world, 2, unassigned=True)
    teaching = _course(world, 3, role="teaching")
    world.save()
    _course_list_run(world, _listing())
    assert not world.exists(gone) and world.exists(unassigned) and world.exists(teaching)


def test_first_run_of_the_course_list_deletes_no_course_ds_r5_del14(world):
    _without_course_section(world)
    folder = _course(world, 1)
    world.save()
    _course_list_run(world, _listing(listed={1}), baseline=False)
    assert world.exists(folder) and world.state.health["panda:course-list:courses"] == 1
    _course_list_run(world, _listing(listed={1}), baseline=False)
    assert not world.exists(folder)


def test_window_protection_defers_then_confirms_exactly_these_del16(world):
    _without_course_section(world)
    for c in range(1, 7):
        _course(world, c, semester="WS2026-27" if c > 4 else OLD)
    world.save()
    listing = _listing(listed=range(1, 7), kept={5, 6})
    areas = _course_list_run(world, listing)
    assert exit_code(areas) == 2 and len(world.state.manifest["courses"]) == 6
    entry = world.state.deferred["panda:course-list"]
    assert entry["rule"] == "window" and entry["candidates"] == ["course:1", "course:2", "course:3", "course:4"]
    (line,) = world.steps("deletion_deferred")
    assert (line["comparison"], line["count"]) == ("window", 4)
    areas = _course_list_run(world, _listing(listed=range(1, 7), kept={6}))  # 5 is due now, too: new
    assert exit_code(areas) == 0  # 1 new of 2 units left: released
    assert set(world.state.manifest["courses"]) == {"6"} and world.state.deferred == {}


def test_one_course_of_six_goes_at_once_del16(world):
    _without_course_section(world)
    for c in range(1, 7):
        _course(world, c, semester="WS2026-27" if c > 1 else OLD)
    world.save()
    assert exit_code(_course_list_run(world, _listing(listed=range(1, 7), kept=range(2, 7)))) == 0
    assert "1" not in world.state.manifest["courses"]


def test_last_course_of_a_semester_takes_its_general_part_along_del17(world):
    _without_course_section(world)
    _course(world, 1)
    _general(world, OLD)
    world.save()
    _course_list_run(world, _listing(listed={1}))
    assert not world.exists(f"data/{OLD}") and not (world.root / f"state/events/general-{OLD}.json").exists()
    assert set(world.state.retired_stores) == {"course-1", f"general-{OLD}", f"timetable-{OLD}"}
    assert {z["comparison"] for z in world.steps("deleted")} == {"course", "semester"}


def test_semester_part_takes_modules_md_along(world):
    """Plan paul-modules (D566): general/modules.md is a known generated file of the semester part, no foreign content."""
    _without_course_section(world)
    _course(world, 1)
    _general(world, OLD)
    (world.root / f"data/{OLD}/general/modules.md").write_text("# Module und Aufwand")
    world.save()
    _course_list_run(world, _listing(listed={1}))
    assert not world.exists(f"data/{OLD}")
    assert not [z for z in world.steps("skipped") if z.get("comparison") == "foreign_content"]


def test_an_extra_course_of_the_semester_keeps_the_general_part_del17(world):
    _without_course_section(world)
    _course(world, 1)
    extra = _course(world, 2)
    _general(world, OLD)
    world.save()
    _course_list_run(world, _listing(listed={1, 2}, kept={2}))
    assert world.exists(extra) and world.exists(f"data/{OLD}/general/events.json")


def test_a_semester_a_source_delivers_again_stays_del17(world):
    _without_course_section(world)
    _general(world, OLD)
    world.save()
    _course_list_run(world, _listing(delivered={f"general-{OLD}"}))
    assert world.exists(f"data/{OLD}/general/events.json")
    _course_list_run(world, _listing())
    assert not world.exists(f"data/{OLD}")


@pytest.mark.parametrize("confirmed", [False, True])
def test_eacces_in_a_course_deletion_keeps_what_holds_the_file_ds_r2_del22(world, monkeypatch, confirmed):
    _without_course_section(world)
    folder = _course(world, 1, files=2)
    if confirmed:
        world.state.deferred["panda:course-list"] = {"since": NOW, "rule": "window", "candidates": ["course:1"]}
    world.save()
    failing = f"{folder}/01 S/A/f0.pdf"
    real = os.unlink

    def unlink(path, *a, **kw):
        if str(path).endswith(failing):
            raise OSError(errno.EACCES, "nein")
        return real(path, *a, **kw)

    from upb_sync_core.storage import storage as storage_module
    monkeypatch.setattr(storage_module.os, "unlink", unlink)
    areas = _course_list_run(world, _listing(listed={1}))
    assert exit_code(areas) == 1
    s = world.state
    assert world.exists(failing) and not world.exists(f"{folder}/01 S/A/f1.pdf")
    assert not (world.root / "state/events/course-1.json").exists() and "course-1" in s.retired_stores
    assert "1" in s.manifest["courses"] and "1" in s.courses and [f.local_path for f in s.files] == [failing]
    assert "11" in s.manifest["activities"] and "10" in s.manifest["sections"]
    assert (s.deferred.get("panda:course-list", {}).get("candidates") == ["course:1"]) is confirmed
    monkeypatch.undo()
    areas = _course_list_run(world, _listing(listed={1}))
    assert exit_code(areas) == 0 and not world.exists(folder) and world.state.manifest["courses"] == {}
    assert world.state.deferred == {} and "1" not in world.state.courses


def test_full_run_sets_the_baseline_of_the_uni_web_table_del14(world):
    from types import SimpleNamespace

    plan = SimpleNamespace(metrics={"uniweb_rows": 4}, files={}, complete=frozenset(), area_sources={})
    world.save()
    world.run(areas=[Area("uni-web:table", AreaStatus.COMPLETE)], readings=Readings(events=[("uni-web", plan)]))
    assert world.state.health["uni-web:table:rows"] == 4


def test_course_leaving_the_window_goes_in_the_second_full_run_of_the_real_source_del15(panda, net):
    from sources.panda.test_run_panda import NOW as PANDA_NOW, fresh_run, window_scenario
    from upb_sync.sources.panda import PandaSource

    u, r = panda
    window_scenario(r)

    def full(environment, semesters):
        source = PandaSource(now=PANDA_NOW, semesters=semesters)
        areas = source.sync(environment)
        return deletion.run(environment.storage, environment.log, areas, Readings.of([source]), "full", now=NOW)

    assert exit_code(full(u, 2)) == 0  # 980020 in the window; the first full run sets the baselines
    root = u.storage.root
    folder = root / status.load(u.storage).manifest["courses"]["980020"]["path"]
    assert folder.is_dir() and (root / "state/events/course-980020.json").is_file()
    assert exit_code(full(fresh_run(u, net), 1)) == 0
    state = status.load(u.storage)
    assert "980020" not in state.manifest["courses"] and "980020" not in state.courses and not folder.exists()
    assert not (root / "state/events/course-980020.json").exists() and "course-980020" in state.retired_stores
    assert {"980011", "980013"} <= set(state.manifest["courses"])


def test_scheduled_and_once_runs_are_full_runs_with_the_deletion_phase_del1():
    """A slot of the scheduler and `--once` start `upb-sync-start` without arguments; without SYNC_SOURCE
    that is `upb-sync` without selection, i.e. `scope: full` (plan deletion §11, plan scheduler)."""
    import importlib.util
    from helpers.paths import SYNC_SCRIPTS
    from upb_sync import scheduler

    spec = importlib.util.spec_from_file_location("start_sync", SYNC_SCRIPTS / "start_sync.py")
    start = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(start)
    env = {"SYNC_SOURCE": "", "SYNC_SEMESTERS": "1"}
    assert scheduler._call([])[:2] == ("service", []) and scheduler._call(["--once"])[:2] == ("manual", [])
    assert start.arguments([], env) == []  # → cli scope "full"
    assert start.arguments([], {**env, "SYNC_SOURCE": "panda"}) == ["--source", "panda"]  # → "partial"


def test_semester_part_removed_with_its_store_areas_is_no_candidate_again_del_r1(world):
    """Code review round 1, DEL-R1: a semester part whose general store was also an event area of the same run goes
    once; its baselines do not come back, so the next run has no candidate for it."""
    from upb_sync_core.events.store import write

    world.state.manifest["courses"].clear()
    world.state.manifest["sections"].clear()
    world.state.health["panda:course-list:courses"] = 0
    world.save()
    write(world.storage, world.register, "general-SS2024", world.root / "data/SS2024/general/events.json", [])
    listing = CourseListing(frozenset(), frozenset(), "WS2026-27")
    _panda_events(world, {980001: _ids(*"AB")}, listing)
    state = status.load(world.storage)
    assert not world.exists("data/SS2024") and "general-SS2024" in state.retired_stores
    assert not [k for k in state.health if "SS2024" in k] and not [k for k in state.deferred if "SS2024" in k]
    assert [z["comparison"] for z in world.steps("deleted")] == ["semester"]
    _panda_events(world, {980001: _ids(*"AB")}, listing)
    assert [z["comparison"] for z in world.steps("deleted")] == ["semester"]  # no second deletion line
    assert not [k for k in status.load(world.storage).health if "SS2024" in k]


@pytest.mark.parametrize("cause", ["unknown_page", "no_url"])
def test_skipped_element_never_counts_as_vanished_moodle_coverage(media_course, cause):
    """moodle-coverage D234, D255 with plan deletion §3.3: a skipped activity keeps its course area incomplete, so the
    deletion phase deletes nothing in it, not even an activity that really vanished; the reading keeps the skipped
    activity's folder."""
    from upb_sync.sources.panda import PandaSource
    from helpers.media_course import NOW as PANDA_NOW, PANDA

    course = media_course
    _resource_course(course)
    areas, u = _full_run(course)
    _course_areas_complete(areas)
    state = status.load(u.storage)
    paths = {cmid: state.manifest["activities"][cmid]["path"] for cmid in ("9900301", "9900302")}
    root = u.storage.root
    before = {p: p.read_bytes() for p in (root / "data").rglob("*") if p.is_file()}
    course.set([(9700301, "General", []), (9700302, "Teil", [(9900301, "Lecture 1", "resource")])])  # 9900302 vanished
    if cause == "unknown_page":
        del course.redirects[9900301]
        course.pages[9900301] = '<div class="neu">x</div>'
        expected = "page_unrecognized"
    else:
        course.scenario.exact.add(980013)  # get_state as it is: no `url` for the resource (D255)
        expected = "structure_deviation"
    for _ in range(3):  # more runs than a deferral needs
        source = PandaSource(now=PANDA_NOW)
        env = course.environment()
        areas = source.sync(env)
        reading = source.readings[980013]
        assert not reading.complete and paths["9900301"] in reading.kept
        areas = deletion.run(env.storage, env.log, areas, Readings.of([source]), "full")
        area = next(a for a in areas if a.name == "panda:course:980013")
        assert (area.status, area.error.value) == (AreaStatus.INCOMPLETE, expected)
    state = status.load(u.storage)
    assert {"9900301", "9900302"} <= set(state.manifest["activities"])
    assert all(p.read_bytes() == b for p, b in before.items() if p.name != "events.json" and p.name != "events.md")
    assert (root / paths["9900302"]).is_dir() and (root / paths["9900301"] / "x.pdf").is_file()
    assert not [z for z in course.net.log_lines() if z.get("step") == "deleted"]


# DS10 (plan device-sync §10; D281, D393): the markers of the device sync at the top of data/ are foreign files.

MARKER_RULES = b"// Vorlage\n(?d).tmp-*\n"


def test_syncthing_markers_at_the_storage_root_stay_ds10(world):
    """A semester outside the window goes with its last course; `data/.stfolder/` and `data/.stignore` stay."""
    _without_course_section(world)
    (world.root / "data/.stfolder").mkdir()
    (world.root / "data/.stignore").write_bytes(MARKER_RULES)
    _course(world, 1, files=2)
    world.save()
    _course_list_run(world, _listing(listed={1}))
    assert not world.exists(f"data/{OLD}")
    assert (world.root / "data/.stfolder").is_dir() and list((world.root / "data/.stfolder").iterdir()) == []
    assert (world.root / "data/.stignore").read_bytes() == MARKER_RULES
