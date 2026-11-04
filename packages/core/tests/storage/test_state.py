"""State schema (notes §4) via the storage write path."""

import io
import json
import secrets

import pytest

from upb_sync_core.storage import state
from upb_sync_core.storage.storage import Storage, SecretInOutput
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister


@pytest.fixture
def environment(tmp_path):
    for name in ("data", "submissions", "state", "logs"):
        (tmp_path / name).mkdir()
    register = SecretRegister()
    log = Log.open_in(tmp_path / "logs", register, strict=True, stderr=io.StringIO())
    yield tmp_path, register, Storage(tmp_path, register, log)
    log.close()


def test_empty_state(environment):
    root, _, storage = environment
    s = state.load(storage)
    assert s.laeufe == [] and s.dateien == []


def test_run_record_and_load(environment):
    root, _, storage = environment
    state.record_run(storage, exit_code=1, zeit="2026-10-27T10:00:00Z")
    state.record_run(storage, exit_code=0, zeit="2026-10-28T10:00:00Z")
    s = state.load(storage)
    assert [(l.zeit, l.exit_code) for l in s.laeufe] == [("2026-10-27T10:00:00Z", 1), ("2026-10-28T10:00:00Z", 0)]
    unparsed = json.loads((root / "state" / "state.json").read_text(encoding="utf-8"))
    assert set(unparsed) == {"version", "dateien", "teile", "kurse", "abrufe", "health", "zurueckgestellt", "laeufe"}


def test_file_entry_without_query(environment):
    with pytest.raises(ValueError):
        state.FileEntry(quellpfad="/pluginfile.php/1/a.pdf?token=x", etag=None, groesse=1,
                           last_modified=None, sha256="0" * 64, lokaler_pfad="data/a.pdf")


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
    s.dateien.append(state.FileEntry(quellpfad=f"/pluginfile.php/1/{secret}.pdf", etag=None, groesse=1,
                                        last_modified=None, sha256="0" * 64, lokaler_pfad="data/a.pdf"))
    with pytest.raises(SecretInOutput):
        state.save(storage, s)
    assert not (root / "state" / "state.json").exists()


def test_secret_with_quotes_and_backslash_in_state(environment):
    root, register, storage = environment
    secret = 'x"' + secrets.token_urlsafe(8) + '\\y'
    register.remember(secret)
    s = state.load(storage)
    s.kurse["1"] = {"semester": secret}
    with pytest.raises(SecretInOutput):
        state.save(storage, s)
    assert not (root / "state" / "state.json").exists()



@pytest.mark.parametrize("part",[
    {"quellidentitaet":"https://example.org/video?token=syntheticsecret"},
    {"url":"https://example.org/video?token=syntheticsecret"},
    {"quellpfad":"/video?token=syntheticsecret"},
])
def test_part_allowlist_accepts_no_uri_or_query(environment,part):
    root,_,storage=environment
    with pytest.raises(ValueError):state.save(storage,state.State(teile={"test":part}))
    assert not (root/"state/state.json").exists()


def test_source_identity_is_only_digest_and_roundtrip(environment):
    _,_,storage=environment
    entry=state.FileEntry("vimp/m106",None,3,None,"0"*64,"data/video.mp4",quellidentitaet="1"*64)
    s=state.State(dateien=[entry],teile={"test":{"quellidentitaet":"2"*64,"quellpfad":"vimp/m106","ziel":"data/video.mp4"}})
    state.save(storage,s);loaded=state.load(storage)
    assert loaded.dateien[0].quellidentitaet=="1"*64 and loaded.teile["test"]["quellidentitaet"]=="2"*64
    with pytest.raises(ValueError):state.FileEntry("vimp/m106",None,3,None,"0"*64,"data/video.mp4",quellidentitaet="uri?secret")



def test_also_subsequently_changed_digest_is_not_written(environment):
    root,_,storage=environment
    e=state.FileEntry("vimp/m106",None,3,None,"0"*64,"data/video.mp4")
    e.quellidentitaet="https://example.org/video?token=syntheticsecret"
    with pytest.raises(ValueError):state.save(storage,state.State(dateien=[e]))
    assert not (root/"state/state.json").exists()


def test_optional_vimp_source_content_legacy_and_roundtrip(environment):
    root, _, storage = environment
    e = state.FileEntry('vimp/m106', None, 3, None, '0'*64, 'data/video.mp4', kodiert=True)
    state.save(storage, state.State(dateien=[e]))
    unparsed = json.loads((root/'state/state.json').read_text())
    assert 'quellinhalt_sha256' not in unparsed['dateien'][0]
    assert state.load(storage).dateien[0].quellinhalt_sha256 is None
    e.quellinhalt_sha256 = '1'*64
    state.save(storage, state.State(dateien=[e]))
    assert state.load(storage).dateien[0] == e
    assert json.loads((root/'state/state.json').read_text())['version'] == 1


@pytest.mark.parametrize('val', ['', 'a'*63, 'a'*65, 'G'*64, 'A'*64, 123, False, [], 'uri?secret'])
@pytest.mark.parametrize('channel', ['lesen', 'schreiben'])
def test_source_content_is_exclusively_optional_sha256(environment, val, channel):
    root, _, storage = environment
    e = state.FileEntry('vimp/m106', None, 3, None, '0'*64, 'data/video.mp4', kodiert=True)
    if channel == 'schreiben':
        e.quellinhalt_sha256 = val
        with pytest.raises(ValueError): state.save(storage, state.State(dateien=[e]))
        assert not (root/'state/state.json').exists()
    else:
        from dataclasses import asdict
        payload = asdict(e)
        payload['quellinhalt_sha256'] = val
        (root/'state/state.json').write_text(json.dumps({'version':1,'dateien':[payload]}))
        with pytest.raises(ValueError): state.load(storage)


@pytest.mark.parametrize('quellpfad,kodiert', [('vimp/m106',False), ('vimp/m106',1),
    ('vimp/m0',True), ('youtube/AbCdEfGhIj0',False), ('youtube/kurz',True), ('/pluginfile.php/55/a.mp4',True)])
def test_source_content_only_for_confirmed_vimp_encode(environment, quellpfad, kodiert):
    _, _, storage = environment
    e = state.FileEntry(quellpfad, None, 3, None, '0'*64, 'data/video.mp4', kodiert=kodiert)
    e.quellinhalt_sha256 = '1'*64
    with pytest.raises(ValueError): state.save(storage, state.State(dateien=[e]))


# Medien-zweistufig (plan §4, M3, M19)

TIME = "2026-11-03T10:00:00.000000Z"


def job(**change):
    a = {
        "eingaben": ["a" * 16],
        "quellinhalt_sha256": "1" * 64,
        "quellpfad": "vimp/m106",
        "version": {"etag": None, "groesse": 3, "last_modified": "Mon, 26 Oct 2026 12:00:00 GMT"},
        "quellidentitaet": "2" * 64,
        "spuren": [],
        "audio": None,
        "dauer": 3.5,
        "kurs": 980011,
        "cmid": 106,
        "kopien": [],
        "seit": TIME,
    }
    a.update(change)
    return a


def test_youtube_source_content_allowed(environment):
    _, _, storage = environment
    e = state.FileEntry('youtube/AbCdEfGhIj0', None, 3, None, '0'*64, 'data/v.mp4', kodiert=True,
                           quellinhalt_sha256='1'*64)
    state.save(storage, state.State(dateien=[e]))
    assert state.load(storage).dateien[0] == e


def test_queue_roundtrip_and_empty_without_field(environment):
    root, _, storage = environment
    yt = job(eingaben=["b" * 16, "c" * 16], quellpfad="youtube/AbCdEfGhIj0", audio="copy", dauer=None,
                 cmid=None, spuren=[{"format_id": "137", "groesse": 3, "etag": None, "last_modified": None,
                                     "quellidentitaet": "3" * 64}],
                 kopien=[{"ziel": "data/kurs2/youtube__AbCdEfGhIj0.mp4", "kurs": 2, "cmid": 7}])
    s = state.State(kodierung={"a" * 16: job(), "b" * 16: yt},
                    kodiermeldungen={"980011": {"epoche": "e" * 32, "nr": 4}})
    state.save(storage, s)
    assert state.load(storage) == s
    state.save(storage, state.State())
    unparsed = json.loads((root / "state/state.json").read_text())
    assert "kodierung" not in unparsed and "kodiermeldungen" not in unparsed


@pytest.mark.parametrize("change", [
    {"fremd": 1},
    {"eingaben": []},
    {"eingaben": ["a" * 16, "a" * 16]},
    {"eingaben": ["a" * 16, "b" * 16, "c" * 16]},
    {"eingaben": ["b" * 16]},  # key is the first input
    {"eingaben": ["A" * 16]},
    {"quellinhalt_sha256": "x"},
    {"quellpfad": "/video.mp4?token=syntheticsecret"},
    {"quellpfad": "/video.mp4#frag"},
    {"version": {"etag": None, "groesse": 3}},
    {"version": {"etag": None, "groesse": "3", "last_modified": None}},
    {"version": {"etag": None, "groesse": 3, "last_modified": None, "url": "https://x/?t=1"}},
    {"quellidentitaet": "https://example.org/video?token=syntheticsecret"},
    {"spuren": [{"url": "https://example.org/?t=1"}]},
    {"audio": "mp3"},
    {"dauer": "3"},
    {"dauer": -1},
    {"dauer": True},
    {"kurs": 0},
    {"kurs": "980011"},
    {"cmid": True},
    {"kopien": [{"ziel": "abgaben/x.mp4", "kurs": 1, "cmid": None}]},
    {"kopien": [{"ziel": "data/../state/x.mp4", "kurs": 1, "cmid": None}]},
    {"kopien": [{"ziel": "/data/x.mp4", "kurs": 1, "cmid": None}]},
    {"kopien": [{"ziel": "data/x.mp4", "kurs": 1}]},
    {"kopien": [{"ziel": "data/x.mp4", "kurs": 1, "cmid": None, "url": "u"}]},
    {"seit": "gestern"},
    {"seit": None},
])
@pytest.mark.parametrize("channel", ["lesen", "schreiben"])
def test_job_schema_strict(environment, change, channel):
    root, _, storage = environment
    a = job(**change)
    state_path = root / "state/state.json"
    if channel == "schreiben":
        with pytest.raises(ValueError):
            state.save(storage, state.State(kodierung={"a" * 16: a}))
        assert not state_path.exists()
    else:
        state_path.write_text(json.dumps({"version": 1, "kodierung": {"a" * 16: a}}))
        before = state_path.read_bytes()
        with pytest.raises(ValueError):
            state.load(storage)
        assert state_path.read_bytes() == before


def test_missing_job_field_rejected(environment):
    _, _, storage = environment
    a = job()
    del a["kopien"]
    with pytest.raises(ValueError):
        state.save(storage, state.State(kodierung={"a" * 16: a}))


@pytest.mark.parametrize("reports", [
    {"x": {"epoche": "e" * 32, "nr": 1}},
    {"0": {"epoche": "e" * 32, "nr": 1}},
    {"1": {"epoche": "kurz", "nr": 1}},
    {"1": {"epoche": "e" * 32, "nr": -1}},
    {"1": {"epoche": "e" * 32, "nr": 1, "fremd": 1}},
    [],
])
def test_reported_marker_schema(environment, reports):
    _, _, storage = environment
    with pytest.raises(ValueError):
        state.save(storage, state.State(kodiermeldungen=reports))


def test_synthetic_secrets_in_job_never_in_state(environment):
    root, register, storage = environment
    secret = secrets.token_hex(10)
    register.remember(secret)
    a = job(kopien=[{"ziel": f"data/{secret}.mp4", "kurs": 1, "cmid": None}])
    with pytest.raises(SecretInOutput):
        state.save(storage, state.State(kodierung={"a" * 16: a}))
    assert not (root / "state/state.json").exists()


def test_reader_reads_state_of_131b068_unchanged(environment):
    """M19: format of the old writer (without kodierung, without YouTube source hash) stays byte-identical."""
    root, _, storage = environment
    old = {
        "version": 1,
        "abrufe": {"panda-monatsansicht": {"abgerufen": "2026-10-27T00:00:00+00:00"}},
        "dateien": [
            {"etag": None, "groesse": 3, "kodiert": True, "last_modified": "Mon, 26 Oct 2026 12:00:00 GMT",
             "lokaler_pfad": "data/kurs/video.mp4", "quellidentitaet": "2" * 64, "quellinhalt_sha256": "1" * 64,
             "quellpfad": "vimp/m106", "sha256": "0" * 64, "spuren": []},
            {"etag": None, "groesse": 3, "kodiert": True, "last_modified": None,
             "lokaler_pfad": "data/kurs/youtube__AbCdEfGhIj0.mp4", "quellidentitaet": None,
             "quellpfad": "youtube/AbCdEfGhIj0", "sha256": "0" * 64,
             "spuren": [{"etag": None, "format_id": "137", "groesse": 3, "last_modified": None,
                         "quellidentitaet": "3" * 64}]},
        ],
        "health": {},
        "kurse": {"980011": {"semester": "WS2026-27"}},
        "laeufe": [{"exit_code": 1, "zeit": "2026-10-30T10:00:00Z"}],
        "teile": {"a" * 16: {"etag": None, "gesamt": 3, "laenge": 3, "quellidentitaet": "2" * 64,
                             "quellpfad": "vimp/m106", "sha256": "1" * 64, "vollstaendig": True,
                             "version": {"etag": None, "groesse": 3, "last_modified": None},
                             "ziel": "data/kurs/video.mp4"}},
        "zurueckgestellt": [],
    }
    path = root / "state/state.json"
    path.write_text(json.dumps(old, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    before = path.read_bytes()
    loaded = state.load(storage)
    assert loaded.kodierung == {} and loaded.kodiermeldungen == {}
    state.save(storage, loaded)
    assert path.read_bytes() == before


# service state state/kodierdienst.json (plan §4.3)

def service_state(**change):
    d = {
        "version": 1,
        "epoche": "e" * 32,
        "naechste_nr": 3,
        "herzschlag": TIME,
        "versuch": {"auftrag": "a" * 16, "quellinhalt_sha256": "1" * 64, "beginn": TIME, "abbruch": None},
        "fehlschlaege": {"a" * 16: {"quellinhalt_sha256": "1" * 64, "seit": TIME, "anzahl": 1}},
        "verworfen": [{"nr": 1, "auftrag": "b" * 16, "kurs": 980011, "cmid": None, "fehler": "ffmpeg_error",
                       "zeit": TIME}],
        "wiederholungen": {"a" * 16: {"nr": 2, "kurs": 980011, "cmid": 106, "fehler": "encoding_crash",
                                      "anzahl": 1, "zuletzt": TIME}},
    }
    d.update(change)
    return d


def test_service_state_roundtrip_and_missing(environment):
    root, _, storage = environment
    assert state.load_service_state(storage) is None
    d = service_state()
    state.save_service_state(storage, d)
    assert state.load_service_state(storage) == d
    assert (root / "state/kodierdienst.json").is_file()
    new = state.newer_service_state()
    assert new["epoche"] != state.newer_service_state()["epoche"]
    state.save_service_state(storage, new)
    assert state.load_service_state(storage) == new


@pytest.mark.parametrize("change", [
    {"fremd": 1},
    {"version": 2},
    {"epoche": "x"},
    {"naechste_nr": 0},
    {"herzschlag": "jetzt"},
    {"versuch": {"auftrag": "a" * 16}},
    {"fehlschlaege": {"a" * 16: {"quellinhalt_sha256": "1" * 64, "seit": TIME, "anzahl": 0}}},
    {"verworfen": [{"nr": 1, "auftrag": "b" * 16, "kurs": 1, "cmid": None, "fehler": "freitext", "zeit": TIME}]},
    {"verworfen": [{"nr": 1, "auftrag": "b" * 16, "kurs": 1, "cmid": None, "fehler": "ffmpeg_error",
                    "zeit": TIME, "text": "x"}]},
    {"wiederholungen": {"zz": {}}},
])
def test_service_state_unknown_field_invalid(environment, change):
    root, _, storage = environment
    d = service_state(**change)
    with pytest.raises(ValueError):
        state.save_service_state(storage, d)
    assert not (root / "state/kodierdienst.json").exists()
    (root / "state/kodierdienst.json").write_text(json.dumps(d))
    assert state.load_service_state(storage) is None
    (root / "state/kodierdienst.json").write_text("{kaputt")
    assert state.load_service_state(storage) is None


def test_state_of_dbfee4f_stays_byte_identical_ec13(environment):
    """Plan english-contracts EC13 (D76): state.json keys do not change with the contract names."""
    root, _, storage = environment
    s = state.State(kodierung={"a" * 16: job()}, kodiermeldungen={"980011": {"epoche": "e" * 32, "nr": 4}})
    state.save(storage, s)
    path = root / "state/state.json"
    before = path.read_bytes()
    assert set(json.loads(before)) == {"version", "dateien", "teile", "kurse", "abrufe", "health",
                                       "zurueckgestellt", "laeufe", "kodierung", "kodiermeldungen"}
    state.save(storage, state.load(storage))
    assert path.read_bytes() == before
