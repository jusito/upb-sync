"""State schema (notes §4) via the storage write path."""

import io
import json
import secrets

import pytest

STATE_KEYS = {"version", "files", "parts", "courses", "fetches", "health", "deferred", "runs", "encoding_jobs", "manifest",
                            "encoding_reports"}
SERVICE_KEYS = {"version", "epoch", "next_number", "heartbeat", "attempt", "failures", "discarded", "retries"}

from upb_sync_core.storage import state
from upb_sync_core.storage.storage import Storage, SecretInOutput
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister


@pytest.fixture
def environment(tmp_path):
    for name in ("data", "state", "logs"):
        (tmp_path / name).mkdir()
    register = SecretRegister()
    log = Log.open_in(tmp_path / "logs", register, strict=True, stderr=io.StringIO())
    yield tmp_path, register, Storage(tmp_path, register, log)
    log.close()


def test_empty_state(environment):
    root, _, storage = environment
    s = state.load(storage)
    assert s.runs == [] and s.files == []


def test_run_record_and_load(environment):
    root, _, storage = environment
    state.record_run(storage, exit_code=1, scope="full", time="2026-10-27T10:00:00Z")
    state.record_run(storage, exit_code=0, scope="partial", time="2026-10-28T10:00:00Z")
    s = state.load(storage)
    assert [(l.time, l.exit_code) for l in s.runs] == [("2026-10-27T10:00:00Z", 1), ("2026-10-28T10:00:00Z", 0)]
    unparsed = json.loads((root / "state" / "state.json").read_text(encoding="utf-8"))
    assert set(unparsed) == STATE_KEYS


def test_run_scope_recorded_and_missing_scope_is_partial_cs7(environment):
    """Plan calendar-sync §7 (D117): every run records its scope; an entry without scope counts as partial."""
    root, _, storage = environment
    path = root / "state" / "state.json"
    path.write_text(json.dumps({"version": 2, "runs": [{"time": "2026-10-26T10:00:00Z", "exit_code": 0}]}),
                    encoding="utf-8")
    state.record_run(storage, exit_code=0, scope="full", time="2026-10-27T10:00:00Z")
    state.record_run(storage, exit_code=0, scope="partial", time="2026-10-28T10:00:00Z")
    runs = state.load(storage).runs
    assert [(r.time, r.exit_code, r.scope) for r in runs] == [
        ("2026-10-26T10:00:00Z", 0, None), ("2026-10-27T10:00:00Z", 0, "full"), ("2026-10-28T10:00:00Z", 0, "partial")]
    assert [state.run_scope(r) for r in runs] == ["partial", "full", "partial"]
    unparsed = json.loads(path.read_text(encoding="utf-8"))["runs"]
    assert unparsed[0] == {"time": "2026-10-26T10:00:00Z", "exit_code": 0}  # an old entry stays without scope
    assert unparsed[1] == {"time": "2026-10-27T10:00:00Z", "exit_code": 0, "scope": "full"}


@pytest.mark.parametrize("scope", ["", "Full", "all", 1, None])
def test_invalid_scope_rejected_cs7(environment, scope):
    root, _, storage = environment
    path = root / "state" / "state.json"
    path.write_text(json.dumps({"version": 2, "runs": [{"time": "2026-10-26T10:00:00Z", "exit_code": 0,
                                                         "scope": scope}]}), encoding="utf-8")
    with pytest.raises((ValueError, TypeError)):
        state.load(storage)
    with pytest.raises((ValueError, TypeError)):
        state.Run(time="2026-10-26T10:00:00Z", exit_code=0, scope=scope or "x")


def test_file_entry_without_query(environment):
    with pytest.raises(ValueError):
        state.FileEntry(source_path="/pluginfile.php/1/a.pdf?token=x", etag=None, size=1,
                           last_modified=None, sha256="0" * 64, local_path="data/a.pdf")


def test_unknown_field_on_load(environment):
    root, _, storage = environment
    (root / "state" / "state.json").write_text(json.dumps({"version": 1, "fremd": 1}), encoding="utf-8")
    with pytest.raises(ValueError):
        state.load(storage)


def test_secret_in_state_is_not_written(environment):
    root, register, storage = environment
    secret = secrets.token_hex(10)
    register.remember(secret)
    s = state.load(storage)
    s.files.append(state.FileEntry(source_path=f"/pluginfile.php/1/{secret}.pdf", etag=None, size=1,
                                        last_modified=None, sha256="0" * 64, local_path="data/a.pdf"))
    with pytest.raises(SecretInOutput):
        state.save(storage, s)
    assert not (root / "state" / "state.json").exists()


def test_secret_with_quotes_and_backslash_in_state(environment):
    root, register, storage = environment
    secret = 'x"' + secrets.token_urlsafe(8) + '\\y'
    register.remember(secret)
    s = state.load(storage)
    s.courses["1"] = {"semester": secret}
    with pytest.raises(SecretInOutput):
        state.save(storage, s)
    assert not (root / "state" / "state.json").exists()



@pytest.mark.parametrize("part",[
    {"source_identity":"https://example.org/video?token=syntheticsecret"},
    {"url":"https://example.org/video?token=syntheticsecret"},
    {"source_path":"/video?token=syntheticsecret"},
])
def test_part_allowlist_accepts_no_uri_or_query(environment,part):
    root,_,storage=environment
    with pytest.raises(ValueError):state.save(storage,state.State(parts={"test":part}))
    assert not (root/"state/state.json").exists()


def test_source_identity_is_only_digest_and_roundtrip(environment):
    _,_,storage=environment
    entry=state.FileEntry("vimp/m106",None,3,None,"0"*64,"data/video.mp4",source_identity="1"*64)
    s=state.State(files=[entry],parts={"test":{"source_identity":"2"*64,"source_path":"vimp/m106","target":"data/video.mp4"}})
    state.save(storage,s);loaded=state.load(storage)
    assert loaded.files[0].source_identity=="1"*64 and loaded.parts["test"]["source_identity"]=="2"*64
    with pytest.raises(ValueError):state.FileEntry("vimp/m106",None,3,None,"0"*64,"data/video.mp4",source_identity="uri?secret")



def test_also_subsequently_changed_digest_is_not_written(environment):
    root,_,storage=environment
    e=state.FileEntry("vimp/m106",None,3,None,"0"*64,"data/video.mp4")
    e.source_identity="https://example.org/video?token=syntheticsecret"
    with pytest.raises(ValueError):state.save(storage,state.State(files=[e]))
    assert not (root/"state/state.json").exists()


def test_optional_vimp_source_content_legacy_and_roundtrip(environment):
    root, _, storage = environment
    e = state.FileEntry('vimp/m106', None, 3, None, '0'*64, 'data/video.mp4', encoded=True)
    state.save(storage, state.State(files=[e]))
    unparsed = json.loads((root/'state/state.json').read_text())
    assert 'source_content_sha256' not in unparsed['files'][0]
    assert state.load(storage).files[0].source_content_sha256 is None
    e.source_content_sha256 = '1'*64
    state.save(storage, state.State(files=[e]))
    assert state.load(storage).files[0] == e
    assert json.loads((root/'state/state.json').read_text())['version'] == 2


@pytest.mark.parametrize('val', ['', 'a'*63, 'a'*65, 'G'*64, 'A'*64, 123, False, [], 'uri?secret'])
@pytest.mark.parametrize('channel', ['lesen', 'schreiben'])
def test_source_content_is_exclusively_optional_sha256(environment, val, channel):
    root, _, storage = environment
    e = state.FileEntry('vimp/m106', None, 3, None, '0'*64, 'data/video.mp4', encoded=True)
    if channel == 'schreiben':
        e.source_content_sha256 = val
        with pytest.raises(ValueError): state.save(storage, state.State(files=[e]))
        assert not (root/'state/state.json').exists()
    else:
        from dataclasses import asdict
        payload = asdict(e)
        payload['source_content_sha256'] = val
        (root/'state/state.json').write_text(json.dumps({'version':1,'files':[payload]}))
        with pytest.raises(ValueError): state.load(storage)


@pytest.mark.parametrize('source_path,encoded', [('vimp/m106',False), ('vimp/m106',1),
    ('vimp/m0',True), ('youtube/AbCdEfGhIj0',False), ('youtube/kurz',True), ('/pluginfile.php/55/a.mp4',True)])
def test_source_content_only_for_confirmed_vimp_encode(environment, source_path, encoded):
    _, _, storage = environment
    e = state.FileEntry(source_path, None, 3, None, '0'*64, 'data/video.mp4', encoded=encoded)
    e.source_content_sha256 = '1'*64
    with pytest.raises(ValueError): state.save(storage, state.State(files=[e]))


# Medien-zweistufig (plan §4, M3, M19)

TIME = "2026-11-03T10:00:00.000000Z"


def job(**change):
    a = {
        "inputs": ["a" * 16],
        "source_content_sha256": "1" * 64,
        "source_path": "vimp/m106",
        "version": {"etag": None, "size": 3, "last_modified": "Mon, 26 Oct 2026 12:00:00 GMT"},
        "source_identity": "2" * 64,
        "tracks": [],
        "audio": None,
        "duration": 3.5,
        "course": 980011,
        "cmid": 106,
        "copies": [],
        "since": TIME,
    }
    a.update(change)
    return a


def test_youtube_source_content_allowed(environment):
    _, _, storage = environment
    e = state.FileEntry('youtube/AbCdEfGhIj0', None, 3, None, '0'*64, 'data/v.mp4', encoded=True,
                           source_content_sha256='1'*64)
    state.save(storage, state.State(files=[e]))
    assert state.load(storage).files[0] == e


def test_queue_roundtrip_and_empty_fields(environment):
    root, _, storage = environment
    yt = job(inputs=["b" * 16, "c" * 16], source_path="youtube/AbCdEfGhIj0", audio="copy", duration=None,
                 cmid=None, tracks=[{"format_id": "137", "size": 3, "etag": None, "last_modified": None,
                                     "source_identity": "3" * 64}],
                 copies=[{"target": "data/kurs2/youtube__AbCdEfGhIj0.mp4", "course": 2, "cmid": 7}])
    s = state.State(encoding_jobs={"a" * 16: job(), "b" * 16: yt},
                    encoding_reports={"980011": {"epoch": "e" * 32, "number": 4}})
    state.save(storage, s)
    assert state.load(storage) == s
    state.save(storage, state.State())
    unparsed = json.loads((root / "state/state.json").read_text())
    assert unparsed["encoding_jobs"] == {} and unparsed["encoding_reports"] == {}


@pytest.mark.parametrize("change", [
    {"fremd": 1},
    {"inputs": []},
    {"inputs": ["a" * 16, "a" * 16]},
    {"inputs": ["a" * 16, "b" * 16, "c" * 16]},
    {"inputs": ["b" * 16]},  # key is the first input
    {"inputs": ["A" * 16]},
    {"source_content_sha256": "x"},
    {"source_path": "/video.mp4?token=syntheticsecret"},
    {"source_path": "/video.mp4#frag"},
    {"version": {"etag": None, "size": 3}},
    {"version": {"etag": None, "size": "3", "last_modified": None}},
    {"version": {"etag": None, "size": 3, "last_modified": None, "url": "https://x/?t=1"}},
    {"source_identity": "https://example.org/video?token=syntheticsecret"},
    {"tracks": [{"url": "https://example.org/?t=1"}]},
    {"audio": "mp3"},
    {"duration": "3"},
    {"duration": -1},
    {"duration": True},
    {"course": 0},
    {"course": "980011"},
    {"cmid": True},
    {"copies": [{"target": "abgaben/x.mp4", "course": 1, "cmid": None}]},
    {"copies": [{"target": "data/../state/x.mp4", "course": 1, "cmid": None}]},
    {"copies": [{"target": "/data/x.mp4", "course": 1, "cmid": None}]},
    {"copies": [{"target": "data/x.mp4", "course": 1}]},
    {"copies": [{"target": "data/x.mp4", "course": 1, "cmid": None, "url": "u"}]},
    {"since": "gestern"},
    {"since": None},
])
@pytest.mark.parametrize("channel", ["lesen", "schreiben"])
def test_job_schema_strict(environment, change, channel):
    root, _, storage = environment
    a = job(**change)
    state_path = root / "state/state.json"
    if channel == "schreiben":
        with pytest.raises(ValueError):
            state.save(storage, state.State(encoding_jobs={"a" * 16: a}))
        assert not state_path.exists()
    else:
        state_path.write_text(json.dumps({"version": 1, "encoding_jobs": {"a" * 16: a}}))
        before = state_path.read_bytes()
        with pytest.raises(ValueError):
            state.load(storage)
        assert state_path.read_bytes() == before


def test_missing_job_field_rejected(environment):
    _, _, storage = environment
    a = job()
    del a["copies"]
    with pytest.raises(ValueError):
        state.save(storage, state.State(encoding_jobs={"a" * 16: a}))


@pytest.mark.parametrize("reports", [
    {"x": {"epoch": "e" * 32, "number": 1}},
    {"0": {"epoch": "e" * 32, "number": 1}},
    {"1": {"epoch": "kurz", "number": 1}},
    {"1": {"epoch": "e" * 32, "number": -1}},
    {"1": {"epoch": "e" * 32, "number": 1, "fremd": 1}},
    [],
])
def test_reported_marker_schema(environment, reports):
    _, _, storage = environment
    with pytest.raises(ValueError):
        state.save(storage, state.State(encoding_reports=reports))


def test_synthetic_secrets_in_job_never_in_state(environment):
    root, register, storage = environment
    secret = secrets.token_hex(10)
    register.remember(secret)
    a = job(copies=[{"target": f"data/{secret}.mp4", "course": 1, "cmid": None}])
    with pytest.raises(SecretInOutput):
        state.save(storage, state.State(encoding_jobs={"a" * 16: a}))
    assert not (root / "state/state.json").exists()


@pytest.mark.parametrize("version", [1, 3])
def test_other_state_versions_rejected_outside_the_migration(environment, version):
    """RD8: only version 2 is read; version 1 is read only by the migration (plan readability §8.5)."""
    root, _, storage = environment
    (root / "state/state.json").write_text(json.dumps({"version": version, "files": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        state.load(storage)


# service state state/encoding-service.json (plan §4.3)

def service_state(**change):
    d = {
        "version": 2,
        "epoch": "e" * 32,
        "next_number": 3,
        "heartbeat": TIME,
        "attempt": {"job": "a" * 16, "source_content_sha256": "1" * 64, "started": TIME, "interrupted": None},
        "failures": {"a" * 16: {"source_content_sha256": "1" * 64, "since": TIME, "count": 1}},
        "discarded": [{"number": 1, "job": "b" * 16, "course": 980011, "cmid": None, "error": "ffmpeg_error",
                       "time": TIME}],
        "retries": {"a" * 16: {"number": 2, "course": 980011, "cmid": 106, "error": "encoding_crash",
                                      "count": 1, "last": TIME}},
    }
    d.update(change)
    return d


def test_service_state_roundtrip_and_missing(environment):
    root, _, storage = environment
    assert state.load_service_state(storage) is None
    d = service_state()
    state.save_service_state(storage, d)
    assert state.load_service_state(storage) == d
    assert (root / "state/encoding-service.json").is_file()
    assert set(json.loads((root / "state/encoding-service.json").read_text())) == SERVICE_KEYS
    new = state.newer_service_state()
    assert new["epoch"] != state.newer_service_state()["epoch"]
    state.save_service_state(storage, new)
    assert state.load_service_state(storage) == new


@pytest.mark.parametrize("change", [
    {"fremd": 1},
    {"version": 1},
    {"version": 3},
    {"epoch": "x"},
    {"next_number": 0},
    {"heartbeat": "jetzt"},
    {"attempt": {"job": "a" * 16}},
    {"failures": {"a" * 16: {"source_content_sha256": "1" * 64, "since": TIME, "count": 0}}},
    {"discarded": [{"number": 1, "job": "b" * 16, "course": 1, "cmid": None, "error": "freitext", "time": TIME}]},
    {"discarded": [{"number": 1, "job": "b" * 16, "course": 1, "cmid": None, "error": "ffmpeg_error",
                    "time": TIME, "text": "x"}]},
    {"retries": {"zz": {}}},
])
def test_service_state_unknown_field_invalid(environment, change):
    root, _, storage = environment
    d = service_state(**change)
    with pytest.raises(ValueError):
        state.save_service_state(storage, d)
    assert not (root / "state/encoding-service.json").exists()
    (root / "state/encoding-service.json").write_text(json.dumps(d))
    assert state.load_service_state(storage) is None
    (root / "state/encoding-service.json").write_text("{kaputt")
    assert state.load_service_state(storage) is None


def test_written_keys_are_the_english_schema(environment):
    """RD8 (replaces EC13): written keys equal plan readability §3.3, version 2; a second save is byte-identical."""
    root, _, storage = environment
    s = state.State(encoding_jobs={"a" * 16: job()}, encoding_reports={"980011": {"epoch": "e" * 32, "number": 4}})
    state.save(storage, s)
    path = root / "state/state.json"
    before = path.read_bytes()
    assert set(json.loads(before)) == STATE_KEYS and json.loads(before)["version"] == 2
    assert set(json.loads(before)["encoding_jobs"]["a" * 16]) == {
        "inputs", "source_content_sha256", "source_path", "version", "source_identity", "tracks", "audio", "duration",
        "course", "cmid", "copies", "since"}
    state.save(storage, state.load(storage))
    assert path.read_bytes() == before


@pytest.mark.parametrize("key, ok", [("4" * 64, True), (None, True), ("x", False), (7, False)])
def test_track_content_key_is_a_digest(environment, key, ok):
    """F10 (D152): a track may carry `content_key`, only as a SHA-256 digest."""
    _, _, storage = environment
    track = {"format_id": "137", "size": 3, "etag": None, "last_modified": None, "source_identity": "3" * 64,
             "content_key": key}
    if not ok:
        with pytest.raises(ValueError):
            state.FileEntry('youtube/AbCdEfGhIj0', None, 3, None, '0'*64, 'data/v.mp4', True, [track])
        return
    e = state.FileEntry('youtube/AbCdEfGhIj0', None, 3, None, '0'*64, 'data/v.mp4', True, [track])
    state.save(storage, state.State(files=[e]))
    assert state.load(storage).files[0] == e


# Plan deletion §4.1, §4.5, §6 (DEL19): health, deferred candidates and retired stores

RETIRED = "2026-11-07T10:00:00Z"


def _write_state(root, **fields):
    (root / "state/state.json").write_text(json.dumps({"version": 2, **fields}), encoding="utf-8")


def test_retired_stores_roundtrip_and_optional_del19(environment):
    root, _, storage = environment
    _write_state(root)
    assert state.load(storage).retired_stores == {}
    s = state.State(retired_stores={"course-980011": RETIRED, "general-WS2025-26": RETIRED,
                                    "timetable-SS2026": RETIRED})
    state.save(storage, s)
    unparsed = json.loads((root / "state/state.json").read_text())
    assert unparsed["retired_stores"]["course-980011"] == RETIRED
    assert state.load(storage).retired_stores == s.retired_stores
    state.save(storage, state.State())
    assert "retired_stores" not in json.loads((root / "state/state.json").read_text())  # empty: not written


@pytest.mark.parametrize("retired", [
    [],
    {"course-0": RETIRED},
    {"courses-1": RETIRED},
    {"course-1": "2026-11-07T10:00:00"},
    {"course-1": "2026-11-07T10:00:00.000000Z"},
    {"course-1": 1},
    {"course-1": "gestern"},
])
def test_retired_stores_invalid_del19(environment, retired):
    root, _, storage = environment
    _write_state(root, retired_stores=retired)
    with pytest.raises(ValueError):
        state.load(storage)
    with pytest.raises((ValueError, TypeError, AttributeError)):
        state.save(storage, state.State(retired_stores=retired))


def test_retired_stores_bounded_to_500_oldest_go_del19(environment):
    root, _, storage = environment
    many = {f"course-{i}": f"2026-11-07T10:{i // 60 % 60:02d}:{i % 60:02d}Z" for i in range(1, 502)}
    _write_state(root, retired_stores=many)
    with pytest.raises(ValueError):
        state.load(storage)
    s = state.State(retired_stores=dict(many))
    state.save(storage, s)
    kept = state.load(storage).retired_stores
    assert len(kept) == 500 and "course-1" not in kept and "course-501" in kept
    s = state.State()
    for i in range(1, 502):
        state.retire_store(s, f"course-{i}", f"2026-11-07T10:{i // 60 % 60:02d}:{i % 60:02d}Z")
    assert len(s.retired_stores) == 500 and "course-1" not in s.retired_stores


def test_health_with_foreign_legacy_keys_loads_and_save_drops_them_del19(environment):
    root, _, storage = environment
    _write_state(root, health={"kurse": 3, "panda:course-list:courses": 4, "panda:course:980011:files": 7,
                               "panda:announcements:980011:announcements": 2,
                               "events:course-980011:panda-ics:events": 5,
                               "events:general-WS2026-27:uni-web:events": 1, "uni-web:table:rows": 9,
                               "events:course-1:fremd:events": 1})
    s = state.load(storage)
    assert s.health["kurse"] == 3
    state.save(storage, s)
    assert json.loads((root / "state/state.json").read_text())["health"] == {
        "panda:course-list:courses": 4, "panda:course:980011:files": 7,
        "panda:announcements:980011:announcements": 2, "events:course-980011:panda-ics:events": 5,
        "events:general-WS2026-27:uni-web:events": 1, "uni-web:table:rows": 9}


def test_health_values_are_numbers_del19(environment):
    root, _, storage = environment
    _write_state(root, health={"panda:course-list:courses": "4"})
    with pytest.raises(ValueError):
        state.load(storage)


def test_deferred_empty_list_loads_as_empty_and_object_roundtrip_del19(environment):
    root, _, storage = environment
    _write_state(root, deferred=[])
    assert state.load(storage).deferred == {}
    s = state.State(deferred={"panda:course:980011": {"since": RETIRED, "rule": "mass",
                                                      "candidates": ["file:data/a/b.pdf", "activity:9900001"]}})
    state.save(storage, s)
    written = json.loads((root / "state/state.json").read_text())["deferred"]
    assert written["panda:course:980011"]["candidates"] == ["activity:9900001", "file:data/a/b.pdf"]  # sorted
    assert state.load(storage).deferred == written


@pytest.mark.parametrize("deferred", [
    ["panda:course-list"],
    {"panda:course-list": {"since": RETIRED, "rule": "kh2", "candidates": ["course:1"]}},
    {"panda:course-list": {"since": RETIRED, "rule": "window", "candidates": ["1"]}},
    {"panda:course-list": {"since": RETIRED, "rule": "window", "candidates": ["fremd:1"]}},
    {"panda:course-list": {"since": RETIRED, "rule": "window", "candidates": ["course:1", "course:1"]}},
    {"panda:course-list": {"since": RETIRED, "rule": "window", "candidates": ["course:"]}},
    {"panda:course-list": {"since": "gestern", "rule": "window", "candidates": ["course:1"]}},
    {"panda:course-list": {"since": RETIRED, "rule": "window", "candidates": ["course:1"], "x": 1}},
    {"panda:course-list": {"since": RETIRED, "rule": "window", "candidates": []}},
    {"": {"since": RETIRED, "rule": "window", "candidates": ["course:1"]}},
])
def test_deferred_invalid_del19(environment, deferred):
    root, _, storage = environment
    _write_state(root, deferred=deferred)
    with pytest.raises(ValueError):
        state.load(storage)
