from dataclasses import replace
from datetime import date

import pytest

from upb_sync_core.events.coverage import WHOLE, month_intervals
from upb_sync_core.events.model import Date, Source, Subsource
from upb_sync_core.events.merge import merge
from events.test_model import cal_event


def test_all_origin_parts_must_cover():
    t = cal_event(subsources=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}))
    assert merge([t],[],{Subsource.PANDA_ICS:WHOLE}).cal_events == (t,)
    assert not merge([t],[],{h:WHOLE for h in t.subsources}).cal_events
    assert merge([t],[],{h:month_intervals([(2026,10)]) for h in t.subsources}).cal_events == (t,)
    assert not merge([t],[],{},frozenset({t.id})).cal_events


def test_sources_status_update_duplicates():
    t = cal_event()
    p = cal_event(id='paul:session:42',source=Source.PAUL,subsources=frozenset({Subsource.PAUL_ICS}))
    a = cal_event(id='panda:event:9000002',time=Date(date(2026,1,1),date(2026,1,1)))
    new = replace(t,title='neu')
    r = merge([t,p,a],[new],{Subsource.PANDA_ICS:month_intervals([(2026,11)])})
    assert set(r.cal_events) == {new,p,a}
    assert r.changed_ids == frozenset({t.id})
    assert r.kept_ids == frozenset({p.id,a.id})
    assert not r.deleted_ids
    with pytest.raises(ValueError):
        merge([], [t,t],{})
