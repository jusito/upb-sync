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
    assert courses[3].assignment_pages==frozenset() and not courses[3].complete


def test_unrecognized_course_page_no_html_completeness(panda, net, monkeypatch):
    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net)
    seen=[]
    from upb_sync_core.events import panda as c
    original=c.prepare_panda

    def before(u,unparsed,destinations,*,now):
        seen.extend(unparsed.courses)
        assert 980011 not in destinations.courses
        return original(u,unparsed,destinations,now=now)

    monkeypatch.setattr(c,'prepare_panda',before)
    r.get('/course/view.php',page('course',980011,content='<p>Leer</p>'))
    PandaSource(now=NOW).sync(u)
    assert not next(k for k in seen if k.course==980011).complete
