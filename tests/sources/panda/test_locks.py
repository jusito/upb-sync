from helpers.panda_routes import HOST, PandaScenario
from panda_sync.run import exit_code
from panda_sync.sources.panda import PandaSource
from tests.sources.panda.test_run_panda import NOW, fake_media


def test_quiz_workshop_only_metadata_and_no_lang_requests(panda, net, monkeypatch):
    u,r = panda
    scenario=PandaScenario(r,four=False)
    scenario.graded.add(9900003)
    original=scenario.course

    def html(request):
        route=original(request)
        route.body=route.body.replace(b'Abschnittstext',b'<a href="https://panda.uni-paderborn.de/mod/page/view.php?id=9900001&amp;lang=en">Sprache</a>')
        return route

    r.server.routes[('GET',HOST,'/course/view.php')]=html
    original_assign=r.server.routes[('GET',HOST,'/mod/assign/view.php')]

    def assign_html(request):
        route=original_assign(request)
        route.body=route.body.replace(b'Aufgabentext',b'Aufgabentext <a href="https://panda.uni-paderborn.de/pluginfile.php/960001/mod_assign/intro/0/datei.pdf?lang=en">Sprache</a>')
        return route

    r.server.routes[('GET',HOST,'/mod/assign/view.php')]=assign_html
    calls=fake_media(monkeypatch,net)
    assert exit_code(PandaSource(now=NOW).sync(u))==0
    forbidden=('/mod/quiz/','/mod/workshop/','/comment/')
    assert not any(a.path.startswith(forbidden) or any(x in a.path for x in ('lang=','action=','userview','assignfeedback_')) for a in net.server.requests)
    assert any(p.name=='bewertung.json' for p in (u.storage.root/'data').rglob('*__m9900003/*'))
    assert {z['fehler'] for z in net.log_lines() if z.get('fehler','').startswith('gesperrt_')}=={'gesperrt_d42','gesperrt_n27'}
    assert all('lang=' not in link.url for _,_,links in calls for link in links)


def test_no_assign_on_contradiction_of_two_a1_sources(panda, net, monkeypatch):
    u,r=panda
    scenario=PandaScenario(r,four=False)
    scenario.graded.add(9900023)
    scenario.updates[9900023]=[]
    fake_media(monkeypatch,net)
    assert exit_code(PandaSource(now=NOW).sync(u))==0
    assert not any(a.path.startswith('/mod/assign/') for a in net.server.requests)


def test_course_list_abort_no_silent_completeness(panda, net, monkeypatch):
    u,r=panda
    scenario=PandaScenario(r,four=False)
    original=r.functions['core_course_get_enrolled_courses_by_timeline_classification']
    r.functions['core_course_get_enrolled_courses_by_timeline_classification']=lambda a: original(a) if not a['offset'] else {'error':True,'exception':{'errorcode':'unbekannt'}}
    fake_media(monkeypatch,net)
    result=PandaSource(now=NOW).sync(u)
    assert next(b for b in result if b.name=='panda:kursliste').error.value=='kursliste_unvollstaendig'
    assert exit_code(result)==1
    assert len(list((u.storage.root/'data').rglob('kurs.json')))==2
