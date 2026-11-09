"""Storage: the only write path (plan §2.3, §2.4; T-14, T-15 part A)."""

import hashlib
import io
import json
import os
import secrets

import pytest

from upb_sync_core.storage.storage import Storage, PathInvalid, SecretInOutput
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import MAX_PENDING, SecretInStream, SecretRegister


@pytest.fixture
def register():
    return SecretRegister()


@pytest.fixture
def root(tmp_path):
    for name in ("data", "state", "logs"):
        (tmp_path / name).mkdir()
    return tmp_path


@pytest.fixture
def log(root, register):
    log = Log.open_in(root / "logs", register, strict=True, stderr=io.StringIO())
    yield log
    log.close()


@pytest.fixture
def storage(root, register, log):
    return Storage(root, register, log)


def _no_temp(root):
    return not any(n.startswith(".tmp-") for _, _, d in os.walk(root) for n in d)


def test_write_atomic(storage, root):
    destination = root / "data" / "WS2026-27" / "Kurs__7" / "kurs.json"
    storage.write(destination, b"{}")
    assert destination.read_bytes() == b"{}"
    storage.write(destination, "neu")
    assert destination.read_text(encoding="utf-8") == "neu"
    assert _no_temp(root)


def test_write_stream(storage, root):
    destination = root / "data" / "x" / "video.mp4"
    storage.write_stream(destination, iter([b"a" * 10, b"b" * 10]))
    assert destination.read_bytes() == b"a" * 10 + b"b" * 10


def test_secret_in_content(storage, root, register):
    secret = secrets.token_hex(10)
    register.remember(secret)
    destination = root / "data" / "k" / "anweisung.md"
    with pytest.raises(SecretInOutput):
        storage.write(destination, f"Text {secret} Ende")
    assert not destination.exists()
    assert _no_temp(root)


def test_secret_in_path_before_the_first_byte(storage, root, register):
    secret = secrets.token_hex(10)
    register.remember(secret)
    with pytest.raises(SecretInOutput):
        storage.write(root / "data" / f"Ordner {secret}" / "a.txt", b"x")
    with pytest.raises(SecretInOutput):
        storage.write(root / "data" / "k" / f"{secret}.pdf", b"x")
    assert list((root / "data").iterdir()) == []


def test_secret_over_chunk_boundary(storage, root, register):
    secret = secrets.token_hex(16).encode()
    register.remember(secret)
    destination = root / "data" / "k" / "datei.bin"
    parts = [b"x" * 100 + secret[:7], secret[7:] + b"y" * 100]
    with pytest.raises(SecretInOutput):
        storage.write_stream(destination, iter(parts))
    assert not destination.exists()
    assert _no_temp(root)


def test_abort_midway_in_stream(storage, root):
    def stream():
        yield b"a" * 1000
        raise RuntimeError("Abbruch")

    destination = root / "data" / "k" / "datei.bin"
    with pytest.raises(RuntimeError):
        storage.write_stream(destination, stream())
    assert not destination.exists()
    assert _no_temp(root)


def test_secret_reports_error_in_log(storage, root, register):
    secret = secrets.token_hex(10)
    register.remember(secret)
    with pytest.raises(SecretInOutput):
        storage.write(root / "data" / "a.txt", secret)
    content = next((root / "logs").glob("*.log")).read_text(encoding="utf-8")
    assert ErrorCode.SECRET_IN_OUTPUT in content
    assert secret not in content


@pytest.mark.parametrize("destination", ["logs/x.txt", "anderes/x.txt", "data/../x.txt", "data/./a/../../x.txt"])
def test_only_under_data_and_state(storage, root, destination):
    with pytest.raises(PathInvalid):
        storage.write(root / destination, b"x")


def test_symlink_in_root_rejected(root, register, log, tmp_path_factory):
    foreign = tmp_path_factory.mktemp("fremd")
    (root / "data").rmdir()
    (root / "data").symlink_to(foreign)
    with pytest.raises(PathInvalid):
        Storage(root, register, log).write(root / "data" / "a.txt", b"x")
    assert list(foreign.iterdir()) == []


def test_symlink_in_path_rejected(storage, root, tmp_path_factory):
    foreign = tmp_path_factory.mktemp("fremd")
    (root / "data" / "link").symlink_to(foreign)
    with pytest.raises(PathInvalid):
        storage.write(root / "data" / "link" / "a.txt", b"x")
    with pytest.raises(PathInvalid):
        storage.delete(root / "data" / "link" / "a.txt")
    assert list(foreign.iterdir()) == []


def test_delete_only_in_data(storage, root):
    destination = root / "data" / "k" / "a.txt"
    storage.write(destination, b"x")
    storage.delete(root / "data" / "k")
    assert not (root / "data" / "k").exists()
    (root / "state" / "s.json").write_text("{}")
    with pytest.raises(PathInvalid):
        storage.delete(root / "state" / "s.json")


def test_rename_moves_and_never_replaces(storage, root, monkeypatch):
    """Plan readability §5.4, §8.3: every rename in data/ and state/ uses RENAME_NOREPLACE."""
    data = root / "data"
    storage.create_folder(data / "WS2026-27" / "Kurs" / "01 Alt")
    storage.write(data / "WS2026-27" / "Kurs" / "01 Alt" / "blatt.pdf", b"pdf")
    inode = (data / "WS2026-27" / "Kurs" / "01 Alt" / "blatt.pdf").stat().st_ino
    storage.move(data / "WS2026-27" / "Kurs" / "01 Alt", data / "SS2027" / "Kurs neu" / "02 Neu")
    moved = data / "SS2027" / "Kurs neu" / "02 Neu" / "blatt.pdf"
    assert moved.stat().st_ino == inode and moved.read_bytes() == b"pdf"
    assert not (data / "WS2026-27" / "Kurs" / "01 Alt").exists()
    storage.create_folder(data / "belegt")
    with pytest.raises(PathInvalid):
        storage.move(data / "SS2027" / "Kurs neu" / "02 Neu", data / "belegt")
    assert moved.exists()
    from upb_sync_core.storage import storage as module
    monkeypatch.setattr(module, "_renameat2", None)  # no renameat2: checked with lstat, then os.rename
    with pytest.raises(PathInvalid):
        storage.move(data / "SS2027" / "Kurs neu" / "02 Neu", data / "belegt")
    storage.move(data / "SS2027" / "Kurs neu" / "02 Neu", data / "frei")
    assert (data / "frei" / "blatt.pdf").stat().st_ino == inode


def test_rename_and_mkdir_not_outside_data_and_state(storage, root):
    (root / "submissions" / "a").mkdir(parents=True)
    with pytest.raises(PathInvalid):
        storage.move(root / "submissions" / "a", root / "submissions" / "b")
    with pytest.raises(PathInvalid):
        storage.move(root / "data" / "x", root / "submissions" / "x")
    with pytest.raises(PathInvalid):
        storage.create_folder(root / "submissions" / "x")
    with pytest.raises(PathInvalid):
        storage.create_folder(root / "logs" / "x")


def test_write_json_checks_values_before_the_serialization(storage, root, register):
    secret = 'x"' + secrets.token_urlsafe(8) + '\\y'
    register.remember(secret)
    destination = root / "data" / "k" / "kurs.json"
    with pytest.raises(SecretInOutput):
        storage.write_json(destination, {"title": secret})
    with pytest.raises(SecretInOutput):
        storage.write(destination, json.dumps({"title": secret}))
    assert not destination.exists()
    storage.write_json(destination, {"title": "frei", "ids": [1, 2]})
    assert json.loads(destination.read_text(encoding="utf-8")) == {"title": "frei", "ids": [1, 2]}


def test_stream_with_html_entities_over_chunk_boundary(storage, root, register):
    secret = secrets.token_urlsafe(18)  # 24 bytes, encoded 216 bytes
    register.remember(secret)
    encoded = "".join(f"&#{ord(z):07d};" for z in secret).encode()
    destination = root / "data" / "k" / "seite.html"
    with pytest.raises(SecretInOutput):
        storage.write_stream(destination, iter([b"<p>" + encoded[:100], encoded[100:] + b"</p>"]))
    assert not destination.exists()
    assert _no_temp(root)


def test_temp_file_contains_before_the_next_chunk_no_secret(storage, root, register):
    secret = secrets.token_urlsafe(18)
    register.remember(secret)
    encoded = "".join(f"&#{ord(z)};" for z in secret)[:-1]  # last entity without semicolon: still open
    dir = root / "data" / "k"
    seen = []

    def stream():
        yield b"<p>" + b"f" * 70000 + encoded.encode()  # > write buffer: released data is on disk immediately
        for temp in dir.glob(".tmp-*"):
            seen.append(temp.read_bytes())
        yield b"x</p>"

    with pytest.raises(SecretInOutput):
        storage.write_stream(dir / "seite.html", stream())
    assert seen, "Temp-Datei vor dem zweiten Chunk nicht gesehen"
    assert not any(register.contains(content) for content in seen)
    assert not (dir / "seite.html").exists()
    assert _no_temp(root)


def test_stream_with_full_percent_encoded_secret_over_chunk_boundary(storage, root, register):
    secret = secrets.token_urlsafe(12)
    register.remember(secret)
    encoded = "".join(f"%{b:02x}" for b in secret.encode()).encode()
    parts = [b"x" * 50 + encoded[:20], encoded[20:] + b"y" * 50]
    with pytest.raises(SecretInOutput):
        storage.write_stream(root / "data" / "k" / "datei.bin", iter(parts))


@pytest.mark.parametrize("mode", ["strom", "part", "resume"])
@pytest.mark.parametrize(("kind", "comparison"), [
    ("muster", "variant_finding"),
    ("grenze", "open_encoding_boundary"),
    ("beide", "variant_finding_and_encoding_boundary"),
])
def test_stream_reasons_preserve_old_inventory_and_clean_up(storage, root, register, log, mode, kind, comparison):
    # Hex characters allow the simultaneous match only after the first resume chunk.
    secret = b"deadbeefcafebabe"
    register.remember(secret)
    boundary = b"&#x" + b"0" * (MAX_PENDING - 3)
    payload = {"muster": secret, "grenze": boundary + b"0", "beide": boundary + secret}[kind]
    assert register.contains(payload) is (kind != "grenze")
    destination = root / ("data/privater-dateiname.bin" if mode == "strom" else "state/parts/privater-dateiname.part")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if mode == "strom":
        storage.write(destination, b"alt")
    elif mode == "resume":
        destination.write_bytes(payload)  # Synthetic unchecked old inventory.
    with pytest.raises(SecretInOutput) as info:
        if mode == "strom":
            storage.write_stream(destination, [payload])
        else:
            storage.write_part(destination, [] if mode == "resume" else [payload], append=mode == "resume")
    assert info.value.comparison == comparison
    assert info.value.args == ()
    assert info.value.step == {"strom": "secret_stream", "part": "secret_part_stream", "resume": "secret_part_resume"}[mode]
    line = json.loads(next((root / "logs").glob("*.log")).read_text().splitlines()[-1])
    assert line["comparison"] == comparison
    assert line["error"] == "secret_in_output"
    channels = json.dumps(line) + log._stderr.getvalue()
    assert secret.decode() not in channels and "privater-dateiname" not in channels
    assert _no_temp(root)
    if mode == "strom":
        assert destination.read_bytes() == b"alt"
    else:
        assert not destination.exists()


@pytest.mark.parametrize("mode", ["strom", "abschluss", "part", "teilabschluss", "resume"])
def test_legacy_stream_exception_without_diagnosis_stays_safe(storage, root, register, log, monkeypatch, mode):
    class LegacyChecker:
        def release(self, chunk):
            if mode in ("abschluss", "teilabschluss"):
                return chunk
            raise SecretInStream

        def finalize(self):
            raise SecretInStream

    monkeypatch.setattr(register, "stream_checker", LegacyChecker)
    part = mode in ("part", "teilabschluss", "resume")
    destination = root / ("state/parts/x.part" if part else "data/alt.bin")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(b"alt")
    with pytest.raises(SecretInOutput) as info:
        if part:
            storage.write_part(destination, [b"neu"], append=mode == "resume")
        else:
            storage.write_stream(destination, [b"neu"])
    assert info.value.comparison is None
    assert info.value.args == ()
    line = json.loads(next((root / "logs").glob("*.log")).read_text().splitlines()[-1])
    assert "comparison" not in line
    assert "comparison=" not in log._stderr.getvalue()
    assert _no_temp(root)
    if part:
        assert not destination.exists()
    else:
        assert destination.read_bytes() == b"alt"


@pytest.mark.parametrize("comparison", [None, "synthetic-private-diagnostic-text"])
def test_legacy_output_exception_and_unknown_diagnosis(comparison):
    exc = SecretInOutput() if comparison is None else SecretInOutput(comparison=comparison)
    assert exc.comparison is None
    assert exc.args == ()
    assert "synthetic-private" not in repr(exc)


def test_no_write_path_below_submissions_ud12(storage, root):
    """UD12 (D154): below <root>/submissions every write path is PathInvalid like any foreign path; the storage has no
    submission operations any more."""
    old = root / "submissions"
    old.mkdir(exist_ok=True)
    (old / "a").mkdir()
    (old / "a" / "f.txt").write_bytes(b"x")
    for call in (lambda: storage.put(old / "a" / "g.txt", b"y"), lambda: storage.put(old / "a" / "f.txt", None),
                 lambda: storage.move(old / "a", old / "b"), lambda: storage.move(root / "data" / "x", old / "x"),
                 lambda: storage.create_folder(old / "x"), lambda: storage.delete(old / "a"),
                 lambda: storage.write(old / "w.txt", b"w"), lambda: storage.delete_file(old / "a" / "f.txt")):
        with pytest.raises(PathInvalid):
            call()
    assert (old / "a" / "f.txt").read_bytes() == b"x" and sorted(p.name for p in old.iterdir()) == ["a"]
    for name in ("submission_dir", "add_submission_copy", "remove_copy_leftovers"):
        assert not hasattr(Storage, name)
    import upb_sync_core.storage.storage as module
    assert not hasattr(module, "SUBMISSIONS") and not hasattr(module, "SubmissionsProtected")


# Leftovers `.tmp-<8 hex>` of write_stream in data/ (plan user-decisions §6b, D159 (7); UD20; code review rounds 1 to 3,
# UD-R1, UD-R5): only journaled paths are touched; a journaled leftover is deleted (temp data is synced again, user
# 2026-11-06), only a regular file, never a folder, never through a symlink.

def _killed_write(storage, monkeypatch, destination, payload, point):
    """A write_stream into data/ killed `before_rename` (temp file complete) or `after_temp_create` (temp file
    empty); returns the temp files left."""
    from helpers.kills import Injector, Killed, injected
    storage.write(destination, payload)  # folders and journal folder exist: the counted run equals the killed one
    counter = Injector()
    with monkeypatch.context() as m, injected(m, counter):
        storage.write(destination, payload)
    kinds = counter.kinds
    if point == "before_rename":
        at = kinds.index("rename") + 1
    else:
        at = [i for i, k in enumerate(kinds) if k == "create"][1] + 2
    destination.unlink()
    before = {p.name for p in destination.parent.iterdir()}
    injector = Injector(at)
    with monkeypatch.context() as m, injected(m, injector):
        with pytest.raises(Killed):
            storage.write(destination, payload)
    return [p for p in destination.parent.iterdir() if p.name.startswith(".tmp-") and p.name not in before]


def _journal(root):
    folder = root / "state" / "temp-journal"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def _lines(log_path, step):
    import json
    return [json.loads(z) for z in log_path.read_text().splitlines() if f'"step": "{step}"' in z]


def test_user_look_alikes_are_never_touched_ud_r1(storage, root, tmp_path):
    """UD-R1: a file of the user named exactly `.tmp-<8 hex>` has no journal entry and stays, like every other
    look-alike, a symlink and a folder of that name; `data/.stignore` stays."""
    folder = root / "data" / "WS2026-27" / "Kurs" / "01 Abschnitt"
    folder.mkdir(parents=True)
    keep = {".tmp-0123abcd": b"Nutzerdatei", ".tmp-move-1": b"m", ".tmp-abc": b"a", "x.tmp-0123abcd": b"x",
            ".tmp-0123ABCD": b"G", ".tmp-0123abcde": b"9", ".tmp-0123abcd.pdf": b"p"}
    for name, payload in keep.items():
        (folder / name).write_bytes(payload)
    (root / "data" / ".tmp-fedcba98").write_bytes(b"")
    (folder / ".tmp-11111111").mkdir()
    outside = tmp_path / "outside"
    outside.write_bytes(b"Ziel")
    (folder / ".tmp-22222222").symlink_to(outside)
    (root / "data" / ".stignore").write_bytes(b"(?d).tmp-*\n")
    assert storage.remove_temp_leftovers() == 0
    assert {n: (folder / n).read_bytes() for n in keep} == keep
    assert (root / "data" / ".tmp-fedcba98").exists() and (folder / ".tmp-11111111").is_dir()
    assert (folder / ".tmp-22222222").is_symlink() and outside.read_bytes() == b"Ziel"
    assert (root / "data" / ".stignore").read_bytes() == b"(?d).tmp-*\n"
    assert not (root / "state" / "temp-quarantine").exists()


def test_journaled_leftover_is_deleted_beside_a_user_look_alike_d159_7(storage, root, monkeypatch, log):
    folder = root / "data" / "Kurs"
    folder.mkdir()
    (folder / ".tmp-0123abcd").write_bytes(b"Nutzerdatei")
    (left,) = _killed_write(storage, monkeypatch, folder / "a.pdf", b"neu" * 100, "before_rename")
    assert storage.remove_temp_leftovers() == 1
    assert not left.exists() and _journal(root) == [] and not (root / "state" / "temp-quarantine").exists()
    assert (folder / ".tmp-0123abcd").read_bytes() == b"Nutzerdatei"
    log.close()
    (line,) = _lines(next((root / "logs").glob("*.log")), "temp_cleanup")
    assert line["count"] == 1


def test_syncthing_markers_at_the_storage_root_stay_ds10(storage, root, monkeypatch):
    """DS10 (plan device-sync §10; D281, D393): cleaning up temp files leaves `data/.stfolder/` and `data/.stignore`."""
    (root / "data" / ".stfolder").mkdir()
    (root / "data" / ".stignore").write_bytes(b"(?d).tmp-*\n")
    folder = root / "data" / "Kurs"
    folder.mkdir()
    (left,) = _killed_write(storage, monkeypatch, folder / "a.pdf", b"neu" * 100, "before_rename")
    assert storage.remove_temp_leftovers() == 1 and not left.exists()
    assert (root / "data" / ".stfolder").is_dir() and list((root / "data" / ".stfolder").iterdir()) == []
    assert (root / "data" / ".stignore").read_bytes() == b"(?d).tmp-*\n"


def test_part_leftovers_go_only_without_a_reference_kb2(storage, root, tmp_path, log):
    """Plan known-bugs: a regular `<16 hex>.part` below state/parts/ without a reference goes; a referenced one, other
    names, a folder and a symlink stay, and no symlink is followed."""
    folder = root / "state" / "parts"
    folder.mkdir()
    keep = ["fedcba9876543210.part", "rest.part", "0123456789abcdef.part.x", "0123456789ABCDEF.part"]
    for name in ["0123456789abcdef.part", *keep]:
        (folder / name).write_bytes(b"roh")
    (folder / "1111111111111111.part").mkdir()
    outside = tmp_path / "outside"
    outside.write_bytes(b"Ziel")
    (folder / "2222222222222222.part").symlink_to(outside)
    assert storage.remove_part_leftovers({"fedcba9876543210"}) == 1
    assert sorted(p.name for p in folder.iterdir()) == sorted([*keep, "1111111111111111.part", "2222222222222222.part"])
    assert outside.read_bytes() == b"Ziel"
    assert storage.remove_part_leftovers({"fedcba9876543210"}) == 0
    log.close()
    (line,) = _lines(next((root / "logs").glob("*.log")), "part_cleanup")
    assert line["count"] == 1


def test_part_leftovers_without_folder_or_through_a_symlink_kb2(storage, root, tmp_path):
    assert storage.remove_part_leftovers(set()) == 0
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "0123456789abcdef.part").write_bytes(b"roh")
    (root / "state" / "parts").symlink_to(elsewhere)
    assert storage.remove_part_leftovers(set()) == 0
    assert (elsewhere / "0123456789abcdef.part").read_bytes() == b"roh"


def test_user_file_at_exactly_a_journaled_path_is_deleted_accepted_residual_d159_7(storage, root, monkeypatch):
    """The residual the user accepted (D159 (7), 2026-11-06): after a crash, a file created at exactly a journaled
    random temp path is deleted with the leftover, even when the file system reuses the inode."""
    folder = root / "data" / "Kurs"
    folder.mkdir()
    (left,) = _killed_write(storage, monkeypatch, folder / "a.pdf", b"neu" * 100, "before_rename")
    left.unlink()
    left.write_bytes(b"vom Nutzer")
    assert storage.remove_temp_leftovers() == 1 and not left.exists() and _journal(root) == []


def test_empty_leftover_without_content_is_deleted_d159_7(storage, root, monkeypatch):
    folder = root / "data" / "Kurs"
    folder.mkdir()
    (left,) = _killed_write(storage, monkeypatch, folder / "a.pdf", b"neu", "after_temp_create")
    assert left.stat().st_size == 0
    assert storage.remove_temp_leftovers() == 1 and not left.exists() and _journal(root) == []


@pytest.mark.parametrize("kind", ["folder", "symlink_file", "symlink_folder"])
def test_only_regular_files_go_never_a_folder_never_through_a_symlink_d159_7(storage, root, monkeypatch, tmp_path, kind):
    folder = root / "data" / "Kurs"
    folder.mkdir()
    (left,) = _killed_write(storage, monkeypatch, folder / "a.pdf", b"neu" * 100, "before_rename")
    left.unlink()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "x").write_bytes(b"Ziel")
    if kind == "folder":
        left.mkdir()
        (left / "inhalt").write_bytes(b"i")
    elif kind == "symlink_file":
        left.symlink_to(outside / "x")
    else:
        left.symlink_to(outside)
    assert storage.remove_temp_leftovers() == 0
    assert os.path.lexists(left) and (outside / "x").read_bytes() == b"Ziel" and _journal(root) == []
    if kind == "folder":
        assert (left / "inhalt").read_bytes() == b"i"


def test_symlinked_folder_on_the_journaled_path_is_never_followed_d159_7(storage, root, monkeypatch, tmp_path):
    """A folder of the journaled path replaced by a symlink: the entry is rejected as invalid, nothing is followed."""
    folder = root / "data" / "Kurs"
    folder.mkdir()
    (left,) = _killed_write(storage, monkeypatch, folder / "a.pdf", b"neu" * 100, "before_rename")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / left.name).write_bytes(b"fremd")
    moved = root / "data" / "Kurs-alt"
    folder.rename(moved)
    folder.symlink_to(elsewhere)
    assert storage.remove_temp_leftovers() == 0
    assert (elsewhere / left.name).read_bytes() == b"fremd" and (moved / left.name).exists()


def test_stale_entry_after_the_rename_touches_nothing_else_d159_7(storage, root, monkeypatch):
    """A kill after the rename, before the entry went: the temp path is free, the target holds the new version; the
    cleanup only drops the entry."""
    from helpers.kills import Injector, Killed, injected
    folder = root / "data" / "Kurs"
    folder.mkdir()
    storage.write(folder / "a.pdf", b"alt")
    counter = Injector()
    with monkeypatch.context() as m, injected(m, counter):
        storage.write(folder / "a.pdf", b"neu" * 100)
    with monkeypatch.context() as m, injected(m, Injector(counter.kinds.index("rename") + 2)):
        with pytest.raises(Killed):
            storage.write(folder / "a.pdf", b"neuer" * 100)
    assert _journal(root)
    assert storage.remove_temp_leftovers() == 0
    assert (folder / "a.pdf").read_bytes() == b"neuer" * 100 and _journal(root) == []


@pytest.mark.parametrize("text", [
    "data/Kurs/.tmp-0123abcd",  # torn: no newline
    "data/Kurs/.tmp-0123abcd\n" + "9" * 5000 + " " + "9" * 5000 + "\n",  # UD-R5: digits without limit
    "../outside/.tmp-0123abcd\n", "data/Kurs/../Kurs/.tmp-0123abcd\n", "data/Kurs/Lösung.pdf\n",
    "state/.tmp-0123abcd\n", "\x00\xff\n", "",
], ids=["torn", "digits", "outside", "dotdot", "name", "state", "binary", "empty"])
def test_invalid_journal_entries_touch_no_file_ud_r5(storage, root, text, log):
    """UD-R5: a corrupt or foreign entry never touches a file and never raises; it goes with a warning."""
    folder = root / "data" / "Kurs"
    folder.mkdir()
    for name in (".tmp-0123abcd", "Lösung.pdf"):
        (folder / name).write_bytes(b"Nutzer")
    (root / "state" / ".tmp-0123abcd").write_bytes(b"Zustand")
    journal = root / "state" / "temp-journal"
    journal.mkdir()
    (journal / "0123456789abcdef").write_bytes(text.encode("utf-8", "surrogateescape") if text != "\x00\xff\n"
                                               else b"\x00\xff\n")
    assert storage.remove_temp_leftovers() == 0
    assert all((folder / n).read_bytes() == b"Nutzer" for n in (".tmp-0123abcd", "Lösung.pdf"))
    assert (root / "state" / ".tmp-0123abcd").read_bytes() == b"Zustand"
    assert _journal(root) == []
    log.close()
    assert [z.get("comparison") for z in _lines(next((root / "logs").glob("*.log")), "temp_cleanup")] == ["journal_invalid"]


def test_temp_leftover_removal_error_is_a_warning_and_goes_on_ud20(storage, root, monkeypatch, log):
    folder = root / "data" / "Kurs"
    folder.mkdir()
    lefts = [*_killed_write(storage, monkeypatch, folder / "a.pdf", b"a" * 10, "before_rename"),
             *_killed_write(storage, monkeypatch, folder / "b.pdf", b"b" * 10, "before_rename")]
    assert len(lefts) == 2
    from upb_sync_core.storage import storage as module
    unlink = module.os.unlink

    def failing(path, *a, **kw):
        if str(path) == str(lefts[0]):
            raise PermissionError(13, "denied")
        return unlink(path, *a, **kw)

    monkeypatch.setattr(module.os, "unlink", failing)
    assert storage.remove_temp_leftovers() == 1
    assert lefts[0].exists() and not lefts[1].exists()
    assert len(_journal(root)) == 1  # the entry stays for the next run
    monkeypatch.setattr(module.os, "unlink", unlink)
    assert storage.remove_temp_leftovers() == 1 and _journal(root) == []


def _fresh(tmp_path, name):
    r = tmp_path / name
    for d in ("data/Kurs", "state", "logs"):
        (r / d).mkdir(parents=True)
    (r / "data/Kurs/.tmp-0123abcd").write_bytes(b"Nutzerdatei")
    reg = SecretRegister()
    s = Storage(r, reg, Log.only_stderr(reg, strict=False, stderr=io.StringIO()))
    s.write(r / "data/Kurs/a.pdf", b"alt")
    return r, s


def test_kill_and_error_at_every_point_of_a_data_write_then_cleanup_ud_r1(tmp_path, monkeypatch):
    """Every mutating operation of a write into data/ (journal entry, temp file, fsync, rename, entry removal) is a
    kill point, writes also torn, plus EACCES/ENOSPC/EIO: afterwards the target is the old or the new version, never
    half; the cleanup leaves no temp file and no journal entry; the user's look-alike stays byte-identical."""
    import errno
    import shutil
    from helpers.kills import Injector, Killed, injected

    new = b"neu" * 50000
    root0, s0 = _fresh(tmp_path, "count")
    counter = Injector()
    with monkeypatch.context() as m, injected(m, counter):
        s0.write(root0 / "data/Kurs/a.pdf", new)
    kinds = counter.kinds
    assert {"create", "write", "fsync", "rename", "unlink"} <= set(kinds), kinds
    cases = [(at, False, None) for at in range(1, len(kinds) + 1)]
    cases += [(at, True, None) for at, k in enumerate(kinds, 1) if k == "write"]
    cases += [(at, False, e) for e in (errno.EACCES, errno.ENOSPC, errno.EIO) for at in range(1, len(kinds) + 1)]
    failures = []
    for at, torn, error in cases:
        r, s = _fresh(tmp_path, f"c-{at}-{torn}-{error}")
        with monkeypatch.context() as m, injected(m, Injector(at, torn=torn, error=error)):
            try:
                s.write(r / "data/Kurs/a.pdf", new)
            except (Killed, OSError):
                pass
        if (r / "data/Kurs/a.pdf").read_bytes() not in (b"alt", new):
            failures.append((at, torn, error, "half"))
        s.remove_temp_leftovers()
        names = sorted(p.name for p in (r / "data/Kurs").iterdir())
        if names != [".tmp-0123abcd", "a.pdf"] or _journal(r):
            failures.append((at, torn, error, kinds[at - 1], names, _journal(r)))
        if (r / "data/Kurs/.tmp-0123abcd").read_bytes() != b"Nutzerdatei":
            failures.append((at, torn, error, "user file"))
        shutil.rmtree(r)
    assert not failures, (kinds, failures)


def test_kill_and_error_at_every_point_of_the_cleanup_d159_7(tmp_path, monkeypatch):
    """The cleanup itself (delete the leftover, drop the entry) at every point, kill and EACCES/ENOSPC/EIO: a second
    cleanup ends with no leftover and no entry; the target and the user's look-alike stay."""
    import errno
    import shutil
    from helpers.kills import Injector, Killed, injected

    def leftover(name):
        r, s = _fresh(tmp_path, name)
        _killed_write(s, monkeypatch, r / "data/Kurs/b.pdf", b"neu" * 1000, "before_rename")
        return r, s

    r0, s0 = leftover("count")
    counter = Injector()
    with monkeypatch.context() as m, injected(m, counter):
        s0.remove_temp_leftovers()
    kinds = counter.kinds
    assert kinds == ["unlink", "unlink"], kinds
    failures = []
    for at, error in [(at, e) for e in (None, errno.EACCES, errno.ENOSPC, errno.EIO) for at in (1, 2)]:
        r, s = leftover(f"m-{at}-{error}")
        with monkeypatch.context() as m, injected(m, Injector(at, error=error)):
            try:
                s.remove_temp_leftovers()
            except Killed:
                pass
        s.remove_temp_leftovers()
        names = sorted(p.name for p in (r / "data/Kurs").iterdir())
        if names != [".tmp-0123abcd", "a.pdf"] or _journal(r):
            failures.append((at, error, names, _journal(r)))
        if (r / "data/Kurs/.tmp-0123abcd").read_bytes() != b"Nutzerdatei" or \
                (r / "data/Kurs/a.pdf").read_bytes() != b"alt":
            failures.append((at, error, "touched"))
        shutil.rmtree(r)
    assert not failures, failures


# Plan download-passes §3.1, §4 (DP1): the digest is formed while writing, over every released byte; it equals the
# bytes of the file, also when a resume withholds an open encoding at the end of the existing part.

MIB = 1024 * 1024


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _split(data: bytes, rng, low=1, high=65536):
    i = 0
    while i < len(data):
        n = rng.randint(low, high)
        yield data[i:i + n]
        i += n


def _blocks_match(proof, data: bytes) -> bool:
    """The blocks cover the file in order: each block is `(length, SHA-256)` of the next bytes."""
    offset = 0
    for length, digest in proof.blocks:
        if hashlib.sha256(data[offset:offset + length]).digest() != digest:
            return False
        offset += length
    return offset == len(data)


@pytest.fixture
def remembered(register):
    register.remember(secrets.token_hex(12))  # a non-empty register: the checker withholds open encodings
    return register


def test_write_part_returns_the_digest_of_the_written_bytes_dp1(storage, root, remembered):
    part = root / "state" / "parts" / ("a" * 16 + ".part")
    import random
    data = random.Random(1).randbytes(3 * MIB + 12345)
    proof = storage.write_part(part, _split(data, random.Random(1), 65536, 65536))
    assert part.read_bytes() == data
    assert proof.sha256 == _digest(data) and proof.length == len(data) == sum(n for n, _ in proof.blocks)
    assert _blocks_match(proof, data)
    # each block ends at the first release boundary from 1 MiB on; withheld encodings may shift the boundaries
    assert all(n >= MIB for n, _ in proof.blocks[:-1]) and len(proof.blocks) in (3, 4)


@pytest.mark.parametrize("tail", [b"%2", b"&am", b"\\u00"])
def test_resume_digest_covers_the_withheld_end_of_the_part_dp1(storage, root, remembered, tail):
    part = root / "state" / "parts" / ("b" * 16 + ".part")
    first = b"Anfang " * 1000 + tail
    storage.write_part(part, [first[:3000], first[3000:]])
    stored = part.read_bytes()
    assert stored == first
    rest = b"0 Ende" * 500
    proof = storage.write_part(part, [rest[:7], rest[7:]], append=True)
    assert part.read_bytes() == first + rest
    assert proof.sha256 == _digest(first + rest) and proof.length == len(first + rest)
    assert _blocks_match(proof, first + rest)


def test_empty_stream_and_release_only_at_the_end_dp1(storage, root, remembered):
    part = root / "state" / "parts" / ("c" * 16 + ".part")
    proof = storage.write_part(part, [])
    assert proof.sha256 == _digest(b"") and proof.length == 0 and proof.blocks == ()
    proof = storage.write_part(part, [b"&am"])  # withheld until finalize
    assert part.read_bytes() == b"&am" and proof.sha256 == _digest(b"&am") and _blocks_match(proof, b"&am")


@pytest.mark.parametrize("seed", range(6))
def test_random_splits_and_resumes_dp1(storage, root, remembered, seed):
    import random
    rng = random.Random(seed)
    part = root / "state" / "parts" / ("d" * 16 + ".part")
    alphabet = [b"x", b"%", b"2", b"&", b"amp;", b"\\", b"u0", b"0", b"A"]
    data = b"".join(rng.choice(alphabet) for _ in range(rng.randint(0, 300_000)))
    cut = rng.randint(0, len(data))
    storage.write_part(part, _split(data[:cut], rng))
    proof = storage.write_part(part, _split(data[cut:], rng), append=True)
    content = part.read_bytes()
    assert content == data
    assert proof.sha256 == _digest(content) and proof.length == len(content) and _blocks_match(proof, content)
    checked = storage.check_part(part)
    assert checked.sha256 == proof.sha256 and checked.length == proof.length and _blocks_match(checked, content)


def test_write_stream_returns_the_digest_it_gives_before_replace_dp1(storage, root, remembered):
    destination = root / "data" / "k" / "datei.bin"
    seen = []
    data = __import__("random").Random(2).randbytes(200_000) + b"&am"
    result = storage.write_stream(destination, [data[:70_000], data[70_000:]],
                                  before_replace=lambda temp, digest: seen.append((temp.read_bytes(), digest)))
    assert result == _digest(destination.read_bytes()) == _digest(data)
    assert seen == [(data, result)]


def test_abort_midway_gives_no_proof_dp1(storage, root):
    def stream():
        yield b"a" * 1000
        raise RuntimeError("Abbruch")

    with pytest.raises(RuntimeError):
        storage.write_part(root / "state" / "parts" / ("e" * 16 + ".part"), stream())
