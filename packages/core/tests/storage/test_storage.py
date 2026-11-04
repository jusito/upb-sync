"""Storage: the only write path (plan §2.3, §2.4; T-14, T-15 part A)."""

import hashlib
import io
import json
import os
import secrets

import pytest

from upb_sync_core.storage.storage import Storage, SubmissionsProtected, PathInvalid, SecretInOutput
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import MAX_PENDING, SecretInStream, SecretRegister


@pytest.fixture
def register():
    return SecretRegister()


@pytest.fixture
def root(tmp_path):
    for name in ("data", "submissions", "state", "logs"):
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


def _tree(path):
    h = hashlib.sha256()
    for root, dir, dateien in sorted(os.walk(path)):
        dir.sort()
        h.update(os.path.relpath(root, path).encode())
        for d in sorted(dateien):
            h.update(d.encode())
            h.update((os.path.join(root, d) and open(os.path.join(root, d), "rb").read()))
    return h.hexdigest()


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
    teile = [b"x" * 100 + secret[:7], secret[7:] + b"y" * 100]
    with pytest.raises(SecretInOutput):
        storage.write_stream(destination, iter(teile))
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
    content = next((root / "logs").iterdir()).read_text(encoding="utf-8")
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


def test_find_and_place_rename_reorder_move(storage, root):
    data = root / "data"
    old = storage.place(data / "WS2026-27" / "Kurs__7" / "01_Alt__s3" / "02_Blatt__m42", "__m42")
    storage.write(old / "blatt.pdf", b"pdf")
    inode = (old / "blatt.pdf").stat().st_ino
    # rename and reorder
    new = data / "WS2026-27" / "Kurs__7" / "01_Alt__s3" / "05_Blatt neu__m42"
    assert storage.find("__m42", data) == old
    assert storage.place(new, "__m42") == new
    assert not old.exists()
    # move into another section and another semester
    further = data / "SS2027" / "Kurs neu__7" / "02_Anderer__s9" / "01_Blatt neu__m42"
    assert storage.place(further, "__m42") == further
    assert (further / "blatt.pdf").stat().st_ino == inode
    assert (further / "blatt.pdf").read_bytes() == b"pdf"
    assert storage.find("__m42", data) == further
    assert storage.find("__m4", data) is None


def test_place_not_outside_data(storage, root):
    with pytest.raises(SubmissionsProtected):
        storage.place(root / "submissions" / "x__m1", "__m1")
    with pytest.raises(PathInvalid):
        storage.place(root / "state" / "x__m1", "__m1")


def test_submission_dir_and_protection(storage, root):
    submissions = root / "submissions"
    dir = storage.submission_dir("WS2026-27", "Analysis", 7, "Blatt 1", 42)
    assert dir == submissions / "WS2026-27" / "Analysis__7" / "Blatt 1__m42"
    assert dir.is_dir()
    (dir / "meine_loesung.pdf").write_bytes(b"eigene Arbeit")  # by the user
    before = _tree(submissions)
    # twice, course renamed, other semester: nothing new
    assert storage.submission_dir("WS2026-27", "Analysis", 7, "Blatt 1", 42) == dir
    assert storage.submission_dir("WS2026-27", "Analysis neu", 7, "Blatt eins", 42) == dir
    assert storage.submission_dir("SS2027", "Analysis", 7, "Blatt 1", 42) == dir
    for attempt in (
        lambda: storage.write(dir / "meine_loesung.pdf", b"x"),
        lambda: storage.write(dir / "neu.txt", b"x"),
        lambda: storage.write_stream(dir / "neu.bin", iter([b"x"])),
        lambda: storage.delete(dir / "meine_loesung.pdf"),
        lambda: storage.delete(dir),
        lambda: storage.place(submissions / "WS2026-27" / "Analysis__7" / "Umbenannt__m42", "__m42"),
    ):
        with pytest.raises(SubmissionsProtected):
            attempt()
    assert _tree(submissions) == before
    # new submission folder in the renamed course ends up in the existing course folder
    second = storage.submission_dir("WS2026-27", "Analysis neu", 7, "Blatt 2", 43)
    assert second == submissions / "WS2026-27" / "Analysis__7" / "Blatt 2__m43"


def test_dry_run_writes_nothing(root, register, log):
    storage = Storage(root, register, log, dry_run=True)
    storage.write(root / "data" / "k" / "a.txt", b"x")
    storage.write_stream(root / "data" / "k" / "b.bin", iter([b"x"]))
    storage.place(root / "data" / "k__m1", "__m1")
    storage.submission_dir("WS2026-27", "K", 7, "A", 1)
    (root / "data" / "alt").mkdir()
    storage.delete(root / "data" / "alt")
    assert [o for o, _ in storage.planned] == ["schreibe", "schreibe", "platziere", "abgabeordner", "loesche"]
    assert sorted(p.name for p in (root / "data").iterdir()) == ["alt"]
    assert list((root / "submissions").iterdir()) == []


def test_write_json_checks_values_before_the_serialization(storage, root, register):
    secret = 'x"' + secrets.token_urlsafe(8) + '\\y'
    register.remember(secret)
    destination = root / "data" / "k" / "kurs.json"
    with pytest.raises(SecretInOutput):
        storage.write_json(destination, {"titel": secret})
    with pytest.raises(SecretInOutput):
        storage.write(destination, json.dumps({"titel": secret}))
    assert not destination.exists()
    storage.write_json(destination, {"titel": "frei", "ids": [1, 2]})
    assert json.loads(destination.read_text(encoding="utf-8")) == {"titel": "frei", "ids": [1, 2]}


def test_stream_with_html_entities_over_chunk_boundary(storage, root, register):
    secret = secrets.token_urlsafe(18)  # 24 bytes, encoded 216 bytes
    register.remember(secret)
    kodiert = "".join(f"&#{ord(z):07d};" for z in secret).encode()
    destination = root / "data" / "k" / "seite.html"
    with pytest.raises(SecretInOutput):
        storage.write_stream(destination, iter([b"<p>" + kodiert[:100], kodiert[100:] + b"</p>"]))
    assert not destination.exists()
    assert _no_temp(root)


def test_temp_file_contains_before_the_next_chunk_no_secret(storage, root, register):
    secret = secrets.token_urlsafe(18)
    register.remember(secret)
    kodiert = "".join(f"&#{ord(z)};" for z in secret)[:-1]  # last entity without semicolon: still open
    dir = root / "data" / "k"
    seen = []

    def stream():
        yield b"<p>" + b"f" * 70000 + kodiert.encode()  # > write buffer: released data is on disk immediately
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
    kodiert = "".join(f"%{b:02x}" for b in secret.encode()).encode()
    teile = [b"x" * 50 + kodiert[:20], kodiert[20:] + b"y" * 50]
    with pytest.raises(SecretInOutput):
        storage.write_stream(root / "data" / "k" / "datei.bin", iter(teile))


@pytest.mark.parametrize("mode", ["strom", "teil", "resume"])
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
    destination = root / ("data/privater-dateiname.bin" if mode == "strom" else "state/teile/privater-dateiname.teil")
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
    assert info.value.step == {"strom": "secret_stream", "teil": "secret_part_stream", "resume": "secret_part_resume"}[mode]
    line = json.loads(next((root / "logs").iterdir()).read_text().splitlines()[-1])
    assert line["comparison"] == comparison
    assert line["error"] == "secret_in_output"
    channels = json.dumps(line) + log._stderr.getvalue()
    assert secret.decode() not in channels and "privater-dateiname" not in channels
    assert _no_temp(root)
    if mode == "strom":
        assert destination.read_bytes() == b"alt"
    else:
        assert not destination.exists()


@pytest.mark.parametrize("mode", ["strom", "abschluss", "teil", "teilabschluss", "resume"])
def test_legacy_stream_exception_without_diagnosis_stays_safe(storage, root, register, log, monkeypatch, mode):
    class LegacyChecker:
        def release(self, chunk):
            if mode in ("abschluss", "teilabschluss"):
                return chunk
            raise SecretInStream

        def finalize(self):
            raise SecretInStream

    monkeypatch.setattr(register, "stream_checker", LegacyChecker)
    part = mode in ("teil", "teilabschluss", "resume")
    destination = root / ("state/teile/x.teil" if part else "data/alt.bin")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(b"alt")
    with pytest.raises(SecretInOutput) as info:
        if part:
            storage.write_part(destination, [b"neu"], append=mode == "resume")
        else:
            storage.write_stream(destination, [b"neu"])
    assert info.value.comparison is None
    assert info.value.args == ()
    line = json.loads(next((root / "logs").iterdir()).read_text().splitlines()[-1])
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
