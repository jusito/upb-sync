from dataclasses import replace
from datetime import date

import pytest

from upb_sync_core.events.coverage import WHOLE, month_intervals
from upb_sync_core.events.model import Date, Source, Subsource
from upb_sync_core.events.merge import merge
from events.test_model import event


def test_all_origin_parts_must_cover():
    t = event(subsources=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}))
    assert merge([t],[],{Subsource.PANDA_ICS:WHOLE}).events == (t,)
    assert not merge([t],[],{h:WHOLE for h in t.subsources}).events
    assert merge([t],[],{h:month_intervals([(2026,10)]) for h in t.subsources}).events == (t,)
    assert not merge([t],[],{},frozenset({t.id})).events


def test_sources_status_update_duplicates():
    t = event()
    p = event(id='paul:session:42',source=Source.PAUL,subsources=frozenset({Subsource.PAUL_ICS}))
    a = event(id='panda:event:9000002',time=Date(date(2026,1,1),date(2026,1,1)))
    new = replace(t,title='neu')
    r = merge([t,p,a],[new],{Subsource.PANDA_ICS:month_intervals([(2026,11)])})
    assert set(r.events) == {new,p,a}
    assert r.changed_ids == frozenset({t.id})
    assert r.kept_ids == frozenset({p.id,a.id})
    assert not r.deleted_ids
    with pytest.raises(ValueError):
        merge([], [t,t],{})


# Plan deletion §3.5 (DS-R6, DEL10): `executable` releases single IDs on top of coverage and subsource

def test_executable_none_is_todays_behavior_and_releases_only_listed_covered_ids_del10():
    t = event()
    u = event(id='panda:event:9000002')
    whole = {Subsource.PANDA_ICS: WHOLE}
    assert merge([t, u], [], whole, executable=None).deleted_ids == {t.id, u.id}
    r = merge([t, u], [], whole, executable=frozenset({t.id}))
    assert r.deleted_ids == {t.id} and r.kept_ids == {u.id}  # covered, but not executable: stays
    r = merge([t], [], {}, executable=frozenset({t.id}))
    assert r.events == (t,)  # executable, but not covered: stays


def test_supersession_is_not_checked_against_executable_del10():
    t = event()
    assert merge([t], [], {}, frozenset({t.id}), executable=frozenset()).deleted_ids == {t.id}
