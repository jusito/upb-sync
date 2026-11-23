"""Migration of a storage with state version 1 (plan readability §8; RD12–RD15, RD20 old values)."""

import hashlib
import io
import json
import os
import re
import threading
import time
from pathlib import Path

import pytest

from helpers.legacy_storage import COURSE, OTHER, SEM, build, snapshot
from helpers.paths import FIXTURES
from helpers.portable import tree_problems
from upb_sync_core.events import model as events_model
from upb_sync_core.media.download import Loader
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import migration, state as status
from upb_sync_core.storage import storage as storage_module
from upb_sync_core.storage.storage import Storage

NEW_COURSE = f"data/{SEM}/Beispielkurs"
NEW_SECTION = f"{NEW_COURSE}/01 Einführung - Teil 1"


class Abort(Exception):
    pass


@pytest.fixture
def root(tmp_path):
    build(tmp_path)
    return tmp_path


def migrate(root):
    register = SecretRegister()
    stderr = io.StringIO()
    log = Log.open_in(root / "logs", register, strict=True, stderr=stderr)
    try:
        return migration.run(root, register, log), stderr.getvalue()
    finally:
        log.close()


def lines(root):
    return [json.loads(line) for f in sorted((root / "logs").glob("*.log")) for line in f.read_text().splitlines()]


def tree_hash(base: Path) -> str:
    """Names and contents below `base`, without logs/."""
    digest = hashlib.sha256()
    for path in sorted(p for p in base.rglob("*") if "logs" not in p.relative_to(base).parts[:1]):
        digest.update(path.relative_to(base).as_posix().encode())
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def end_state(root):
    """Tree with contents and inodes plus state.json: the picture every completed migration must reach."""
    return {k: v for k, v in snapshot(root).items() if not k.startswith("logs/")}


# RD20: menu text in old values

@pytest.mark.parametrize("old, new", [("8,50 Aktionen Bewertungsanalyse", "8,50"), ("- Aktionen Bewertungsanalyse", "-"),
                                      ("Actions Grade analysis", ""), ("Aktionen  Bewertungsanalyse", ""),
                                      ("7,0 Actions Grade analysis", "7,0"), ("8,50", "8,50")])
def test_menu_text_rule_for_old_values(old, new):
    assert migration.legacy_grade_value(old) == new


# RD12

def test_migration_probe(root):
    before = snapshot(root)
    submissions = tree_hash(root / "submissions")
    old_state = json.loads((root / "state/state.json").read_text())
    code, _ = migrate(root)
    assert code is None
    assert not (root / "state" / migration.JOURNAL).exists()
    s = status.load(Storage(root, SecretRegister(), Log.only_stderr(SecretRegister(), strict=False)))
    m = s.manifest
    # layout
    assert (root / NEW_SECTION / "01 Blatt 1" / "instructions.md").read_text() == "Aufgabentext\n"
    assert (root / NEW_SECTION / "instructions.md").read_text() == "# Einführung\n\nAbschnittstext\n"
    assert (root / NEW_SECTION / "01 Blatt 1" / "my-submission" / "loesung.pdf").is_file()
    assert (root / NEW_SECTION / "01 Blatt 1" / "Blatt - 1.pdf").read_bytes() == b"pdf-inhalt"
    assert (root / NEW_SECTION / "02 Vorlesung 1" / "Vorlesung 1.mp4").read_bytes() == b"vimp-video"
    assert (root / NEW_COURSE / "announcements" / "2026-10-21 Klausur - Termin.md").is_file()
    assert (root / NEW_COURSE / "announcements" / "2026-10-21 Klausur - Termin" / "anhang.pdf").is_file()
    assert (root / "data/unassigned/Zweiter Kurs/01 Abschnitt").is_dir()
    assert (root / "data/eigene-notiz.txt").read_text() == "vom Nutzer"
    for gone in ("kurs.json", "aktivitaet.json", "bewertung.json", "anweisung.md", "anweisungen.md", "termine.json",
                 "stundenplan.json", "ankuendigungen", "eigene_abgabe", "allgemein", "unzugeordnet", "video.mp4"):
        assert not list((root / "data").rglob(gone)), gone
    assert not (root / NEW_SECTION / "03 Vertiefung" / "instructions.md").exists()  # empty → deleted
    assert tree_problems(root / "data", keep=frozenset({root / "data/eigene-notiz.txt"})) == []
    # every kept file with the same inode and content
    after = snapshot(root)
    by_inode = {v[0]: (k, v[1]) for k, v in after.items() if v}
    deleted = re.compile(r".*/(kurs\.json|aktivitaet\.json|bewertung\.json|termine\.json|stundenplan\.json|"
                         r"anweisungen\.md)$|state/state\.json|state/kodierdienst\.json|state/termine/.*")
    for rel, value in before.items():
        if value is None or deleted.fullmatch(rel) or rel.startswith("logs/"):
            continue
        assert value[0] in by_inode and by_inode[value[0]][1] == value[1], rel
    # state version 2 with the manifest; paths follow
    assert json.loads((root / "state/state.json").read_text())["version"] == 2
    assert m["courses"]["980011"]["path"] == NEW_COURSE and m["courses"]["980013"]["semester"] == "unassigned"
    assert m["activities"]["9900001"]["status"] == {"Abgabestatus": "Keine Abgabe"}
    assert m["grade_items"]["980011"]["cm-9900001"]["values"] == {"grade": "8,50", "range": "0–10"}
    assert "submissions" not in m and "submission_courses" not in m  # UD10 (D154): the old folder is never read
    for kind in ("courses", "sections", "activities", "announcements"):
        assert all((root / e["path"]).exists() for e in m[kind].values()), kind
    assert all((root / e.local_path).is_file() for e in s.files)
    job = s.encoding_jobs["a" * 16]
    assert s.parts["a" * 16]["target"] == f"{NEW_SECTION}/02 Vorlesung 1/Vorlesung 1 (2).mp4"
    assert job["copies"] == [{"target": "data/unassigned/Zweiter Kurs/01 Abschnitt/Abschnitt.mp4", "course": 980013,
                              "cmid": None}]
    assert all((root / p["target"]).parent.is_dir() for p in s.parts.values())
    assert (root / "state/parts/aaaaaaaaaaaaaaaa.part").read_bytes() == b"rohes-video"
    assert not (root / "state/teile").exists() and not (root / "state/termine").exists()
    assert s.courses["980011"]["role"] == "student" and "path" not in s.courses["980011"]
    assert set(s.fetches) == {"panda-ics", "panda-month-view", "panda-html:980011", "paul-ics:2026-10",
                             "paul-exams:WS2026-27", "rules", "uni-web", "uni-web-deadlines"}
    assert s.fetches["uni-web"]["semester_boundaries"] == [{"name": "WS2026-27", "begin": "2026-10-01", "end": "2027-03-31"}]
    assert s.encoding_reports == {"980011": {"epoch": "e" * 32, "number": 1}} and s.runs[0].time
    # events in data and state, written as version 3 (D573)
    events = json.loads((root / NEW_COURSE / "events.json").read_text())
    assert events["version"] == 3 and events["events"][0]["id"] == "panda:cm:9900001:submission"
    assert json.loads((root / f"data/{SEM}/general/events.json").read_text())["events"][0]["id"] == \
        "rules:WS2026-27:lv-phase-1"
    assert json.loads((root / f"data/{SEM}/general/timetable.json").read_text())["events"][0]["id"] == \
        "paul:session:999000000000001"
    assert json.loads((root / "state/events/course-980011.json").read_text()) == events
    assert (root / f"state/events/general-{SEM}.json").is_file()
    # the old submission root stays untouched (D154); the service state is the service's own (§8.4)
    assert tree_hash(root / "submissions") == submissions
    assert (root / "state/kodierdienst.json").is_file()
    # the next run loads nothing again: every file entry is intact (0 downloads, 0 new jobs)
    loader = Loader(None, Storage(root, SecretRegister(), Log.only_stderr(SecretRegister(), strict=False)), s)
    assert all(loader.intact(root / e.local_path, e) for e in s.files)
    assert old_state["dateien"] and len(s.files) == len(old_state["dateien"])
    log = lines(root)
    assert [z["step"] for z in log if z.get("step", "").startswith("migration_")] == [
        "migration_start", "migration_plan", "migration_end"]
    assert next(z for z in log if z.get("step") == "migration_end")["value"] > 0
    # a second run changes nothing
    picture = end_state(root)
    assert migrate(root)[0] is None and end_state(root) == picture


def test_helper_matches_the_old_layout_snapshot(tmp_path):
    """RD12 Gegenprobe: every path form and state key of the 2b snapshot also occurs in the helper."""
    build(tmp_path)
    old = json.loads((FIXTURES / "legacy/storage-dbfee4f.json").read_text())

    def form(rel):
        out = []
        for part in rel.split("/"):
            part = re.sub(r"^[0-9]{2}_.*__s[0-9]+$", "NN_x__s<id>", part)
            part = re.sub(r"^[0-9]{2}_.*__m[0-9]+$", "NN_x__m<id>", part)
            part = re.sub(r"^.*__m[0-9]+$", "x__m<id>", part)
            part = re.sub(r"^.*__[0-9]+$", "x__<id>", part)
            part = re.sub(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}__d[0-9]+", "<date>__d<id>", part)
            part = re.sub(r"^(WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})$", "<sem>", part)
            out.append(part)
        return "/".join(out)

    helper = {form(p.relative_to(tmp_path / "data").as_posix()) for p in (tmp_path / "data").rglob("*")}
    snapshot_forms = {form(p) for part in old.values() for p in part["data"]}
    assert snapshot_forms <= helper, snapshot_forms - helper

    def key_paths(node, prefix=""):
        found = set()
        if isinstance(node, dict):
            for k, v in node.items():
                name = "<hash>" if re.fullmatch(r"[0-9a-f]{16,}", k) else k
                found.add(f"{prefix}.{name}" if prefix else name)
                found |= key_paths(v, f"{prefix}.{name}" if prefix else name)
        elif isinstance(node, list):
            for v in node:
                found |= key_paths(v, f"{prefix}[]")
        return found

    helper_keys = key_paths(json.loads((tmp_path / "state/state.json").read_text()))
    def normalize(keys):
        out = set()
        for k in keys:
            k = re.sub(r"(WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})", "<sem>", k)
            k = re.sub(r"paul-ics:[0-9]{4}-[0-9]{2}", "paul-ics:<month>", k)
            out.add(re.sub(r"98[0-9]{4}", "<id>", k))
        return out

    snapshot_keys = {k for part in old.values() for k in (part["state"]["state.json"] or [])}
    assert normalize(snapshot_keys) <= normalize(helper_keys), normalize(snapshot_keys) - normalize(helper_keys)


# RD13: resumable and idempotent

def _count_checkpoints(tmp_path):
    seen = []
    probe = tmp_path / "probe"
    build(probe)
    original = migration._checkpoint
    migration._checkpoint = lambda label: seen.append(label)
    try:
        assert migrate(probe)[0] is None
    finally:
        migration._checkpoint = original
    return seen, end_state(probe)


def _relative_picture(root, picture):
    """End picture without inodes (different builds) but with contents."""
    return {k: (v[1] if v else None) for k, v in picture.items()}


def test_abort_after_every_operation_resumes_to_the_same_end(tmp_path, monkeypatch):
    labels, reference = _count_checkpoints(tmp_path)
    assert len(labels) > 40
    for k in range(len(labels)):
        root = tmp_path / f"r{k}"
        build(root)
        inodes = {v[0]: v[1] for v in snapshot(root).values() if v}
        calls = []

        def checkpoint(label):
            calls.append(label)
            if len(calls) == k + 1:
                raise Abort(label)

        monkeypatch.setattr(migration, "_checkpoint", checkpoint)
        with pytest.raises(Abort):
            migrate(root)
        monkeypatch.setattr(migration, "_checkpoint", lambda label: None)
        assert migrate(root)[0] is None, labels[k]
        picture = end_state(root)
        assert _relative_picture(root, picture) == _relative_picture(tmp_path / "probe", reference), labels[k]
        assert not (root / "state" / migration.JOURNAL).exists()
        assert not list(root.rglob(".tmp-move-*"))
        for rel, value in picture.items():  # a renamed file keeps its inode and content
            if value and rel.startswith("data/") and not rel.endswith(("events.json", "timetable.json")):
                assert inodes.get(value[0]) == value[1], (labels[k], rel)
        assert not any(z.get("error") == "migration_failed" for z in lines(root)), labels[k]


def _journal(root, renames):
    """A journal with only the given renames (relative to root) and an empty state of version 2."""
    ops = []
    for i, (source, target) in enumerate(renames):
        ops.append({"kind": "rename", "from": source, "to": target, "tmp": source.rsplit("/", 1)[0] + f"/.tmp-move-{i}",
                    "ino": os.lstat(root / source).st_ino})
    s = Storage(root, SecretRegister(), Log.only_stderr(SecretRegister(), strict=False))
    status.save(s, status.State())
    payload = json.loads((root / "state/state.json").read_text())
    (root / "state/state.json").write_text(json.dumps({"version": 1}))
    migration.write_journal(s, migration.Plan(ops + [{"kind": "state"}], payload, 0))
    return ops


@pytest.fixture
def plain(tmp_path):
    for name in ("data", "submissions", "state", "logs"):
        (tmp_path / name).mkdir()
    return tmp_path


@pytest.mark.parametrize("renames", [
    [("a", "b"), ("b", "a")],  # cycle
    [("a", "b"), ("b", "c")],  # chain
    [("x", "X")],  # only the case changes
])
def test_cycles_chains_and_case_with_aborts_before_and_after_every_rename(plain, monkeypatch, renames):
    base = "data/f"
    names = {source for source, _ in renames}
    for k in range(4 * len(renames) + 2):
        root = plain / f"k{k}"
        for name in ("data", "submissions", "state", "logs"):
            (root / name).mkdir(parents=True)
        (root / base).mkdir()
        for name in names:
            (root / base / name).write_text(name)
        inodes = {name: os.lstat(root / base / name).st_ino for name in names}
        _journal(root, [(f"{base}/{s}", f"{base}/{t}") for s, t in renames])
        calls = []

        def checkpoint(label):
            calls.append(label)
            if len(calls) == k + 1:
                raise Abort(label)

        monkeypatch.setattr(migration, "_checkpoint", checkpoint)
        try:
            migrate(root)
        except Abort:
            pass
        monkeypatch.setattr(migration, "_checkpoint", lambda label: None)
        assert migrate(root)[0] is None
        for source, target in renames:
            assert (root / base / target).read_text() == source
            assert os.lstat(root / base / target).st_ino == inodes[source]
        assert not list((root / base).glob(".tmp-move-*"))


def test_ancestor_rule_by_path_not_by_text_prefix(plain, monkeypatch):
    """Review M6 with L6: `Kurs` in phase 2 makes its own children done, never those of the sibling `Kurs 2`."""
    root = plain
    for rel in ("data/s/Kurs/x", "data/s/Kurs 2/x"):
        (root / rel).mkdir(parents=True)
    _journal(root, [("data/s/Kurs/x", "data/s/Kurs/y"), ("data/s/Kurs 2/x", "data/s/Kurs 2/z"),
                    ("data/s/Kurs", "data/s/K1"), ("data/s/Kurs 2", "data/s/K2")])
    # state after an abort: the children are still open, the parent `Kurs` already lies under its temporary name
    journal = json.loads((root / "state/migration.json").read_text())
    os.rename(root / "data/s/Kurs/x", root / "data/s/Kurs/y")
    os.rename(root / "data/s/Kurs", root / journal["operations"][2]["tmp"])
    assert migrate(root)[0] is None
    assert (root / "data/s/K1/y").is_dir() and (root / "data/s/K2/z").is_dir()
    assert not (root / "data/s/K2/x").exists()


def test_changed_device_number_between_abort_and_resume(root, monkeypatch):
    """Review L5: st_dev is not in the journal; a new device number of data/ (same inodes) resumes."""
    calls = []

    def checkpoint(label):
        calls.append(label)
        if len(calls) == 10:
            raise Abort(label)

    monkeypatch.setattr(migration, "_checkpoint", checkpoint)
    with pytest.raises(Abort):
        migrate(root)
    monkeypatch.setattr(migration, "_checkpoint", lambda label: None)
    real = migration._lstat

    class Shifted:
        def __init__(self, stat):
            self.st_ino, self.st_dev = stat.st_ino, stat.st_dev + 1

    monkeypatch.setattr(migration, "_lstat", lambda path: Shifted(real(path)))
    assert migrate(root)[0] is None
    assert (root / NEW_SECTION / "01 Blatt 1" / "Blatt - 1.pdf").is_file()


# RD14: conflicts; without a dry run (D158) the first run migrates

def test_first_run_migrates_and_logs_the_plan_ud17(root):
    code, stderr = migrate(root)
    assert code is None and "migration_pending" not in stderr
    plan = next(z for z in lines(root) if z.get("step") == "migration_plan")
    assert plan["metric"] == "migration_operations" and plan["value"] > 0 and plan["count"] >= 1
    assert any(z.get("step") == "migration_end" for z in lines(root))


@pytest.mark.parametrize("payload", [{"version": 3}, {"version": 1, "dateien": "kaputt"}])
def test_unknown_version_or_invalid_old_state(plain, payload):
    (plain / "state/state.json").write_text(json.dumps(payload))
    before = tree_hash(plain)
    code, stderr = migrate(plain)
    assert code == 4 and "migration_failed" in stderr and tree_hash(plain) == before
    assert not (plain / "state" / migration.JOURNAL).exists()


@pytest.mark.parametrize("text", ["{kaputt", "[1]", '"text"'])
def test_unreadable_state_is_not_a_migration(plain, text):
    """Review F5: an unreadable state.json gets the normal state error of the run, not migration_failed."""
    (plain / "state/state.json").write_text(text)
    code, stderr = migrate(plain)
    assert code is None and "migration" not in stderr


def test_version_2_and_missing_state_do_nothing(plain):
    assert migrate(plain)[0] is None
    status.save(Storage(plain, SecretRegister(), Log.only_stderr(SecretRegister(), strict=False)), status.State())
    assert migrate(plain)[0] is None


def _setup_target_taken_by_staying_entry(root):
    (root / f"data/{SEM}/general").write_text("bleibt")  # `allgemein` would become `general`


def _setup_casefold(root):
    (root / "data/UNASSIGNED").mkdir()  # equal to `unassigned` only after casefold


def _setup_symlink(root):
    os.symlink(root / "data/eigene-notiz.txt", root / COURSE / "verweis.txt")


def _setup_tmp(root):
    (root / COURSE / ".tmp-move-7").mkdir()


def _setup_too_long(root):
    deep = root / OTHER / ("y" * 60) / ("z" * 60) / ("w" * 60)
    deep.mkdir(parents=True)
    (deep / "d.pdf").write_bytes(b"d")
    state = json.loads((root / "state/state.json").read_text())
    state["dateien"].append({"quellpfad": "/pluginfile.php/1/mod_folder/content/0/d.pdf", "etag": None, "groesse": 1,
                             "last_modified": None, "sha256": hashlib.sha256(b"d").hexdigest(),
                             "lokaler_pfad": (deep / "d.pdf").relative_to(root).as_posix()})
    (root / "state/state.json").write_text(json.dumps(state))


@pytest.mark.parametrize("setup", [_setup_target_taken_by_staying_entry, _setup_casefold, _setup_symlink, _setup_tmp,
                                   _setup_too_long])
def test_precheck_changes_nothing(root, setup):
    setup(root)
    before = tree_hash(root)
    code, stderr = migrate(root)
    assert code == 4 and "error=migration_failed" in stderr and "step=migration_plan" in stderr
    assert tree_hash(root) == before and not (root / "state" / migration.JOURNAL).exists()


def test_conflict_during_execution_keeps_the_journal(root, monkeypatch):
    """A foreign object at a target before phase 2 → migration_failed with the index; every later run the same."""
    monkeypatch.setattr(migration, "_checkpoint",
                        lambda label: (_ for _ in ()).throw(Abort()) if label == "journal" else None)
    with pytest.raises(Abort):
        migrate(root)
    monkeypatch.setattr(migration, "_checkpoint", lambda label: None)
    journal = json.loads((root / "state/migration.json").read_text())
    index, op = next((i, o) for i, o in enumerate(journal["operations"]) if o["kind"] == "rename"
                     and o["to"].endswith("Blatt - 1.pdf"))
    foreign = root / op["to"]
    foreign.write_text("fremd")
    for _ in range(2):
        code, stderr = migrate(root)
        assert code == 4 and "error=migration_failed" in stderr and f"count={index}" in stderr
        assert foreign.read_text() == "fremd" and (root / "state/migration.json").exists()


def test_object_from_the_journal_nowhere(root, monkeypatch):
    monkeypatch.setattr(migration, "_checkpoint",
                        lambda label: (_ for _ in ()).throw(Abort()) if label == "journal" else None)
    with pytest.raises(Abort):
        migrate(root)
    monkeypatch.setattr(migration, "_checkpoint", lambda label: None)
    journal = json.loads((root / "state/migration.json").read_text())
    op = next(o for o in journal["operations"] if o["kind"] == "rename" and o["from"].endswith("Blatt: 1?.pdf"))
    (root / op["from"]).unlink()
    before = tree_hash(root / "data")
    code, stderr = migrate(root)
    assert code == 4 and "error=migration_failed" in stderr and tree_hash(root / "data") == before


def test_without_renameat2_and_never_onto_an_existing_path(root, monkeypatch):
    real = storage_module.rename_noreplace
    targets = []

    def spy(source, destination):
        assert not os.path.lexists(destination)
        targets.append(destination)
        return real(source, destination)

    monkeypatch.setattr(storage_module, "rename_noreplace", spy)
    monkeypatch.setattr(storage_module, "_renameat2", None)
    assert migrate(root)[0] is None and targets
    assert (root / NEW_SECTION / "02 Vorlesung 1" / "Vorlesung 1.mp4").is_file()


# RD15: old storage lock

def test_waits_for_the_old_lock_and_removes_it(root, monkeypatch):
    import fcntl
    old = root / "state" / migration.OLD_LOCK
    old.write_text("")
    fd = os.open(old, os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX)
    released = []

    def release():
        time.sleep(0.6)
        released.append(time.monotonic())
        os.close(fd)

    threading.Thread(target=release).start()
    from upb_sync_core.storage import lock
    monkeypatch.setattr(lock, "_sleep", lambda s: time.sleep(0.05))
    assert migrate(root)[0] is None
    assert released and not old.exists()
    assert json.loads((root / "state/state.json").read_text())["version"] == 2


# RD10: the mapping of old event IDs is bijective

def test_event_id_mapping_is_bijective():
    old = ["panda:event:1", "panda:cm:5:abgabe", "panda:cm:5:oeffnet", "panda:cm:5:beurteilung-schliesst",
           "paul:sitzung:999000000000001", "paul:pruefung:42", "paul:pruefung:L.999.00001:Klausur",
           "uni-web:WS2026-27:semester", "uni-web:WS2026-27:vorlesungszeit",
           "uni-web:WS2026-27:vorlesungsfrei-weihnachten", "uni-web:WS2026-27:sonstiges-tag",
           "regeln:WS2026-27:lv-phase-1", "regeln:WS2026-27:pruefung-abmeldung:L.999.00001:Klausur"]
    new = [migration.event_id(i) for i in old]
    assert len(set(new)) == len(old)
    assert new[1] == "panda:cm:5:submission" and new[4] == "paul:session:999000000000001"
    assert new[8] == "uni-web:WS2026-27:lecture-period" and new[10] == "uni-web:WS2026-27:other-tag"
    assert new[12] == "rules:WS2026-27:pruefung-abmeldung:L.999.00001:Klausur"
    fixture = json.loads((FIXTURES / "legacy/storage-dbfee4f.json").read_text())
    assert fixture  # the old snapshot stays for the cross-check


def test_old_inventory_fixture_converts(tmp_path):
    payload = {"version": 1, "termine": [{"id": "regeln:WS2026-27:lv-phase-1", "quelle": "regeln", "herkunft": ["regeln"],
                                          "typ": "anmeldung", "titel": "Phase 1",
                                          "zeit": {"art": "datum", "start": "2026-08-17", "ende": "2026-09-15"},
                                          "verbindlich": False, "zuordnung": "offen",
                                          "abgerufen": "2026-10-20T10:00:00Z", "geltungsbereich": "allgemein",
                                          "vorbehalt": ["stichtag-unklar"]}]}
    new = migration.events_v2(payload)
    (event,) = events_model.from_json(new)
    assert event.source == "rules" and event.scope == "general" and event.caveats == {"cutoff-date-unclear"}


def test_old_panda_titles_are_decoded_once_field_fixes_6():
    """Plan field-fixes-6 §2 (D573): version 1 held the PANDA titles as HTML like version 2; converted, they are read
    like every store of version 2 (decoded once), the titles of other sources stay."""
    day = {"art": "datum", "start": "2026-11-08", "ende": "2026-11-08"}
    payload = {"version": 1, "termine": [
        {"id": "panda:event:9000001", "quelle": "panda", "herkunft": ["panda-ics"], "typ": "sonstiges",
         "titel": "Q&amp;A &amp;lt;b&amp;gt;", "zeit": day, "verbindlich": True, "zuordnung": "offen",
         "abgerufen": "2026-10-20T10:00:00Z"},
        {"id": "regeln:WS2026-27:lv-phase-1", "quelle": "regeln", "herkunft": ["regeln"], "typ": "anmeldung",
         "titel": "A &amp; B", "zeit": day, "verbindlich": False, "zuordnung": "offen",
         "abgerufen": "2026-10-20T10:00:00Z", "geltungsbereich": "allgemein"}]}
    new = migration.events_v2(payload)
    assert new["version"] == 3
    assert {e.id: e.title for e in events_model.from_json(new)} == {
        "panda:event:9000001": "Q&A &lt;b&gt;", "rules:WS2026-27:lv-phase-1": "A &amp; B"}


# CC26 (plan calendar-confirmation §3.1, D326): the migration writes stores without tombstones and removes a
# tombstone file before its first store write; the first run afterwards records only IDs it removes

def test_migration_removes_a_tombstone_file_before_the_first_store_write_cc26(root, monkeypatch):
    from upb_sync_core.events import store, tombstones
    book = root / "state" / tombstones.FILE
    book.write_text(json.dumps({"version": 1, "removed": {"course-980011": {"panda:cm:9900001:submission": {
        "at": "2026-11-07T10:00:00Z", "activity": 9900001, "type": "submission"}}}}))
    seen = []
    original = Storage.write_json

    def spy(self, path, payload):
        if "/state/events/" in path.as_posix():
            seen.append(book.exists())
        return original(self, path, payload)
    monkeypatch.setattr(Storage, "write_json", spy)
    code, _ = migrate(root)
    monkeypatch.setattr(Storage, "write_json", original)
    assert code is None and seen and not any(seen) and not book.exists()
    register = SecretRegister()
    storage = Storage(root, register, Log.only_stderr(register, strict=True, stderr=io.StringIO()))
    key = "course-980011"
    (kept,) = store.read(storage, key, root / "data/x/events.json").events
    store.write(storage, register, key, root / f"{NEW_COURSE}/events.json", [kept], now="2026-11-07T10:00:00Z")
    assert not book.exists()  # nothing removed: no tombstone
    store.write(storage, register, key, root / f"{NEW_COURSE}/events.json", [], now="2026-11-07T10:00:00Z")
    assert set(json.loads(book.read_text())["removed"][key]) == {kept.id}
