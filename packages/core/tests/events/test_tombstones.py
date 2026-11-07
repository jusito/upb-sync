"""CC1, CC3 (plan calendar-confirmation §3, D326): a tombstone for every event ID removed from a store.

The predecessor is only the state copy `state/events/<key>.json` before the write. Order per write: step 1 (drop
the tombstones of re-written IDs, or all of the store without a predecessor), step 2 (state copy, then `data/`),
step 3 (new tombstones). Every step is atomic and only writes when it changes something.
"""

import io
import json

import pytest

from events.test_model import event
from upb_sync_core.events import tombstones
from upb_sync_core.events.model import EventType
from upb_sync_core.events.store import write
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage.storage import SecretInOutput, Storage

KEY = 'course-980001'
NOW = '2026-11-07T10:00:00Z'


def storage_for(tmp_path):
    register = SecretRegister()
    stderr = io.StringIO()
    log = Log.only_stderr(register, strict=True, stderr=stderr)
    return Storage(tmp_path, register, log), register, stderr


def path_of(tmp_path, key=KEY):
    return tmp_path / f'data/WS2026-27/{key}/events.json'


def e(n, **kwargs):
    return event(id=f'panda:event:{9000000 + n}', **kwargs)


def book(tmp_path):
    p = tmp_path / 'state' / tombstones.FILE
    return json.loads(p.read_text()) if p.exists() else None


def removed(tmp_path, key=KEY):
    return (book(tmp_path) or {'removed': {}})['removed'].get(key, {})


# CC1

def test_fewer_ids_leave_one_tombstone_per_missing_id_with_time_activity_and_type(tmp_path):
    storage, register, _ = storage_for(tmp_path)
    path = path_of(tmp_path)
    write(storage, register, KEY, path, [e(1), e(2, activity=77, type=EventType.SUBMISSION), e(3)], now=NOW)
    assert book(tmp_path) is None  # no predecessor, nothing to drop: no file at all
    write(storage, register, KEY, path, [e(1)], now=NOW)
    assert book(tmp_path) == {'version': 1, 'removed': {KEY: {
        'panda:event:9000002': {'at': NOW, 'activity': 77, 'type': 'submission'},
        'panda:event:9000003': {'at': NOW, 'activity': None, 'type': 'other'}}}}


def test_same_or_more_ids_no_tombstone_and_no_file_write(tmp_path, monkeypatch):
    storage, register, _ = storage_for(tmp_path)
    path = path_of(tmp_path)
    write(storage, register, KEY, path, [e(1)], now=NOW)
    calls = []
    original = storage.write_json
    monkeypatch.setattr(storage, 'write_json', lambda p, d: (calls.append(p.name), original(p, d)))
    write(storage, register, KEY, path, [e(1, title='Neu')], now=NOW)
    write(storage, register, KEY, path, [e(1, title='Neu'), e(2)], now=NOW)
    assert book(tmp_path) is None and tombstones.FILE not in calls


def test_rewritten_id_loses_its_tombstone(tmp_path):
    storage, register, _ = storage_for(tmp_path)
    path = path_of(tmp_path)
    write(storage, register, KEY, path, [e(1), e(2)], now=NOW)
    write(storage, register, KEY, path, [e(1)], now=NOW)
    assert set(removed(tmp_path)) == {'panda:event:9000002'}
    write(storage, register, KEY, path, [e(1), e(2)], now=NOW)
    assert removed(tmp_path) == {}


@pytest.mark.parametrize('loss', ['missing', 'invalid', 'only_data'])
def test_without_predecessor_all_tombstones_of_the_store_dropped_and_none_new(tmp_path, loss):
    storage, register, _ = storage_for(tmp_path)
    path, other = path_of(tmp_path), path_of(tmp_path, 'course-980002')
    write(storage, register, KEY, path, [e(1), e(2), e(3)], now=NOW)
    write(storage, register, 'course-980002', other, [e(5), e(6)], now=NOW)
    write(storage, register, KEY, path, [e(1), e(2)], now=NOW)
    write(storage, register, 'course-980002', other, [e(5)], now=NOW)
    state = tmp_path / f'state/events/{KEY}.json'
    if loss == 'invalid':
        state.write_text('{kaputt')
    else:
        state.unlink()
        if loss == 'missing':
            path.unlink()
    write(storage, register, KEY, path, [e(1)], now=NOW)  # e(2) left, but no predecessor: no tombstone
    assert removed(tmp_path) == {} and set(removed(tmp_path, 'course-980002')) == {'panda:event:9000006'}


def test_store_files_byte_equal_to_a_write_without_tombstones(tmp_path):
    storage, register, _ = storage_for(tmp_path)
    path = path_of(tmp_path)
    write(storage, register, KEY, path, [e(1), e(2)], now=NOW)
    write(storage, register, KEY, path, [e(1)], now=NOW)
    from upb_sync_core.events.model import to_json
    expected = json.dumps(to_json([e(1)]), ensure_ascii=False, indent=1, sort_keys=True).encode()
    assert path.read_bytes() == expected == (tmp_path / f'state/events/{KEY}.json').read_bytes()


# CC3

def test_older_than_90_days_pruned_and_at_most_20000(tmp_path, monkeypatch):
    storage, register, _ = storage_for(tmp_path)
    path = path_of(tmp_path)
    write(storage, register, KEY, path, [e(1), e(2), e(3)], now='2026-08-01T10:00:00Z')
    write(storage, register, KEY, path, [e(1), e(2)], now='2026-08-01T10:00:00Z')
    write(storage, register, KEY, path, [e(1)], now='2026-11-07T10:00:00Z')  # 98 days later
    assert set(removed(tmp_path)) == {'panda:event:9000002'}
    monkeypatch.setattr(tombstones, 'MAX_ENTRIES', 2)
    write(storage, register, KEY, path, [e(1), e(4), e(5), e(6)], now='2026-11-07T11:00:00Z')
    write(storage, register, KEY, path, [e(1), e(4), e(5)], now='2026-11-07T12:00:00Z')
    write(storage, register, KEY, path, [e(1)], now='2026-11-07T13:00:00Z')
    assert set(removed(tmp_path)) == {'panda:event:9000004', 'panda:event:9000005'}  # the oldest went


def test_dropping_a_store_forgets_its_tombstones(tmp_path):
    storage, register, _ = storage_for(tmp_path)
    for key in (KEY, 'course-980002'):
        write(storage, register, key, path_of(tmp_path, key), [e(1), e(2)], now=NOW)
        write(storage, register, key, path_of(tmp_path, key), [e(1)], now=NOW)
    tombstones.forget(storage, KEY)
    assert removed(tmp_path) == {} and set(removed(tmp_path, 'course-980002')) == {'panda:event:9000002'}


@pytest.mark.parametrize('content', ['{kaputt', '[]', '{"version": 2, "removed": {}}',
                                     '{"version": 1, "removed": {"kurs-1": {}}}',
                                     '{"version": 1, "removed": {"course-1": {"x:1": {"at": "2026-11-07T10:00:00Z",'
                                     ' "activity": null, "type": "other"}}}}',
                                     '{"version": 1, "removed": {"course-1": {"panda:event:1": {"at": "gestern",'
                                     ' "activity": null, "type": "other"}}}}',
                                     '{"version": 1, "removed": {"course-1": {"panda:event:1": {"at": '
                                     '"2026-11-07T10:00:00Z", "activity": 0, "type": "other"}}}}',
                                     '{"version": 1, "removed": {"course-1": {"panda:event:1": {"at": '
                                     '"2026-11-07T10:00:00Z", "activity": null, "type": "lecture"}}}}',
                                     '{"version": 1, "removed": {"course-1": {"panda:event:1": {"at": '
                                     '"2026-11-07T10:00:00Z", "activity": null, "type": "other", "x": 1}}}}'])
def test_invalid_file_read_as_empty_reported_and_rewritten_at_the_next_step(tmp_path, content):
    storage, register, stderr = storage_for(tmp_path)
    path = path_of(tmp_path)
    write(storage, register, KEY, path, [e(1), e(2)], now=NOW)
    (tmp_path / 'state' / tombstones.FILE).write_text(content)
    assert tombstones.load(storage).removed == {}
    assert 'error=events_inventory_invalid' in stderr.getvalue() and 'comparison=tombstones' in stderr.getvalue()
    write(storage, register, KEY, path, [e(1)], now=NOW)
    assert set(removed(tmp_path)) == {'panda:event:9000002'}


def test_invalid_file_rewritten_by_step_1_even_without_a_removal(tmp_path):
    storage, register, _ = storage_for(tmp_path)
    path = path_of(tmp_path)
    write(storage, register, KEY, path, [e(1)], now=NOW)
    (tmp_path / 'state' / tombstones.FILE).write_text('{kaputt')
    write(storage, register, KEY, path, [e(1), e(2)], now=NOW)
    assert book(tmp_path) == {'version': 1, 'removed': {}}


def test_secret_in_an_id_writes_no_tombstone_file(tmp_path):
    storage, register, _ = storage_for(tmp_path)
    path = path_of(tmp_path)
    secret_id = 'paul:exam:L.999.00001:Geheimklausur-synthetisch'
    from upb_sync_core.events.model import Source, Subsource
    exam = event(id=secret_id, source=Source.PAUL, subsources=frozenset({Subsource.PAUL_EXAMS}))
    write(storage, register, KEY, path, [e(1), exam], now=NOW)
    register.remember('Geheimklausur-synthetisch')
    with pytest.raises(SecretInOutput):
        tombstones.after_write(storage, KEY, [exam], NOW)
    assert book(tmp_path) is None


def test_step_1_before_the_store_files_step_3_after(tmp_path, monkeypatch):
    storage, register, _ = storage_for(tmp_path)
    path = path_of(tmp_path)
    write(storage, register, KEY, path, [e(1), e(2), e(3)], now=NOW)
    write(storage, register, KEY, path, [e(1), e(3)], now=NOW)  # tombstone for 2
    calls = []
    original = storage.write_json
    monkeypatch.setattr(storage, 'write_json', lambda p, d: (calls.append(p.name), original(p, d)))
    write(storage, register, KEY, path, [e(1), e(2)], now=NOW)  # 2 comes back, 3 goes
    assert calls == [tombstones.FILE, f'{KEY}.json', 'events.json', tombstones.FILE]
    calls.clear()
    (tmp_path / f'state/events/{KEY}.json').unlink()
    write(storage, register, KEY, path, [e(1)], now=NOW)  # without predecessor: step 1 only
    assert calls == [tombstones.FILE, f'{KEY}.json', 'events.json'] and removed(tmp_path) == {}


def test_parse_is_the_strict_reader_for_the_calendar(tmp_path):
    payload = {'version': 1, 'removed': {KEY: {'panda:cm:77:submission': {'at': NOW, 'activity': 77,
                                                                          'type': 'submission'}}}}
    assert tombstones.parse(payload) == payload['removed']
    with pytest.raises(ValueError):
        tombstones.parse({**payload, 'extra': 1})
    with pytest.raises(ValueError):
        tombstones.parse(replace_key(payload, 'general-2026'))


def replace_key(payload, key):
    return {'version': 1, 'removed': {key: next(iter(payload['removed'].values()))}}
