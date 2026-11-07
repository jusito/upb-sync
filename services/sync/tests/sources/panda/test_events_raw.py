from helpers.panda_routes import PandaScenario, page
from upb_sync.sources.panda import PandaSource
from sources.panda.test_run_panda import NOW, fake_media, fresh_run


def test_four_assignment_states_and_two_stage_c_gate(panda, net, monkeypatch):
    from upb_sync_core.events import panda as c
    u,r = panda
    scenario = PandaScenario(r,four=False)
    fake_media(monkeypatch,net)
    original_before, original_write = c.prepare_panda, c.write_panda
    raw_data, steps = [], []

    def prepare(environment, unparsed, destinations, *, now):
        raw_data.append(unparsed)
        steps.append('vorbereiten')
        return original_before(environment,unparsed,destinations,now=now)

    def write(environment, plan, state, *, complete, delete):
        assert steps[-1]=='vorbereiten'
        assert delete==frozenset() and complete==plan.complete
        steps.append('schreiben')
        return original_write(environment,plan,state,complete=complete,delete=delete)

    monkeypatch.setattr(c,'prepare_panda',prepare)
    monkeypatch.setattr(c,'write_panda',write)
    for phase in range(4):
        if phase==1:
            scenario.graded.add(9900023)
        elif phase==2:
            scenario.graded.clear()
            scenario.assign_payload=False
        elif phase==3:
            r.get('/mod/assign/view.php',page('assign',980011,9900023,'<div>Unbekannt</div>'))
        PandaSource(now=NOW).sync(u if phase==0 else fresh_run(u,net))
    assert steps == ['vorbereiten','schreiben']*4
    courses = [next(k for k in unparsed.courses if k.course==980011) for unparsed in raw_data]
    assert all(unparsed.ics.startswith(b'BEGIN:VCALENDAR') and unparsed.months for unparsed in raw_data)
    assert all(k.cmids==frozenset({9900001,9900023,9900003,9900004,9900061}) for k in courses)
    assert courses[0].assignment_pages==frozenset({9900023})
    assert {d.label for d in courses[0].payload if d.page=='assignment'}=={'Öffnet:','Letzte Abgabemöglichkeit:'}
    assert courses[1].assignment_pages==frozenset() and not any(d.page=='assignment' for d in courses[1].payload)
    assert courses[2].assignment_pages==frozenset({9900023}) and not any(d.page=='assignment' for d in courses[2].payload)
    # moodle-coverage D234: the unknown assignment page skips only itself; the course page is complete, and without
    # the page in `assignment_pages` its assignment events are kept
    assert courses[3].assignment_pages==frozenset() and courses[3].complete


def test_unrecognized_course_page_no_html_completeness(panda, net, monkeypatch):
    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net)
    seen=[]
    from upb_sync_core.events import panda as c
    original=c.prepare_panda

    def before(u,unparsed,destinations,*,now):
        seen.extend(unparsed.courses)
        # moodle-coverage D240: cms missing on the course page lead to section pages; skipped, they leave the course
        # written but its date lines incomplete
        assert 980011 in destinations.courses
        return original(u,unparsed,destinations,now=now)

    monkeypatch.setattr(c,'prepare_panda',before)
    r.get('/course/view.php',page('course',980011,content='<p>Leer</p>'))
    PandaSource(now=NOW).sync(u)
    assert not next(k for k in seen if k.course==980011).complete


def test_unreadable_dates_skip_only_their_lines_mc5(panda, net, monkeypatch):
    """Plan moodle-coverage §3.1 (D234): `.activity-dates` of one activity without a label → only its date lines are
    missing; the course events are incomplete, so no course event is deleted; the rest is written."""
    import json
    from upb_sync_core.events import panda as c
    from upb_sync_core.output.errors import ErrorCode
    from upb_sync_core.run import AreaStatus, exit_code
    from upb_sync_core.storage.state import load
    u, r = panda
    scenario = PandaScenario(r, four=False)
    fake_media(monkeypatch, net)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    events = u.storage.root / load(u.storage).manifest['courses']['980011']['path'] / 'events.json'
    old = {e['id'] for e in json.loads(events.read_text())['events'] if e.get('activity') == 9900004}
    assert old
    seen = []
    original = c.prepare_panda

    def prepare(environment, unparsed, destinations, *, now):
        seen.extend(unparsed.courses)
        return original(environment, unparsed, destinations, now=now)
    monkeypatch.setattr(c, 'prepare_panda', prepare)
    scenario.activity_dates[9900004] = '<div>ohne Beschriftung</div>'
    scenario.statuses[980011]['cm'][0]['name'] = 'Umbenannt'
    result = PandaSource(now=NOW).sync(fresh_run(u, net))
    assert exit_code(result) == 1
    area = next(b for b in result if b.name == 'panda:course:980011')
    assert (area.status, area.error) == (AreaStatus.INCOMPLETE, ErrorCode.PAGE_UNRECOGNIZED)
    (z,) = [z for z in net.log_lines() if z.get('step') == 'element_skipped']
    assert (z['comparison'], z['ids']) == ('activity_dates', [980011, 9900004])
    raw = next(k for k in seen if k.course == 980011)
    assert not raw.complete and not any(d.cmid == 9900004 for d in raw.payload)
    assert any(d.cmid == 9900003 for d in raw.payload)  # the other date lines stay
    assert old <= {e['id'] for e in json.loads(events.read_text())['events']}
    assert load(u.storage).manifest['activities']['9900001']['name'] == 'Umbenannt'
