from helpers.panda_routes import PandaScenario, page
from panda_sync.sources.panda import PandaSource
from tests.sources.panda.test_run_panda import NOW, fake_media, fresh_run


def test_four_assignment_states_and_two_stage_c_gate(panda, net, monkeypatch):
    from panda_sync.events import panda as c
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
    kurse = [next(k for k in unparsed.kurse if k.kurs==980011) for unparsed in raw_data]
    assert all(unparsed.ics.startswith(b'BEGIN:VCALENDAR') and unparsed.months for unparsed in raw_data)
    assert all(k.cmids==frozenset({9900001,9900023,9900003,9900004,9900061}) for k in kurse)
    assert kurse[0].assignment_pages==frozenset({9900023})
    assert {d.label for d in kurse[0].payload if d.page=='aufgabe'}=={'Öffnet:','Letzte Abgabemöglichkeit:'}
    assert kurse[1].assignment_pages==frozenset() and not any(d.page=='aufgabe' for d in kurse[1].payload)
    assert kurse[2].assignment_pages==frozenset({9900023}) and not any(d.page=='aufgabe' for d in kurse[2].payload)
    assert kurse[3].assignment_pages==frozenset() and not kurse[3].complete


def test_unrecognized_course_page_no_html_completeness(panda, net, monkeypatch):
    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net)
    seen=[]
    from panda_sync.events import panda as c
    original=c.prepare_panda

    def before(u,unparsed,destinations,*,now):
        seen.extend(unparsed.kurse)
        assert 980011 not in destinations.kurse
        return original(u,unparsed,destinations,now=now)

    monkeypatch.setattr(c,'prepare_panda',before)
    r.get('/course/view.php',page('kurs',980011,content='<p>Leer</p>'))
    PandaSource(now=NOW).sync(u)
    assert not next(k for k in seen if k.kurs==980011).complete
