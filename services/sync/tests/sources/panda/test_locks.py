from upb_sync_core.storage.state import load
from helpers.panda_routes import HOST, PandaScenario
from upb_sync_core.run import exit_code
from upb_sync.sources.panda import PandaSource
from sources.panda.test_run_panda import NOW, fake_media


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
    assert any(i.get('cmid')==9900003 and i['values'].get('grade')=='10'
               for i in load(u.storage).manifest['grade_items']['980011'].values())
    # Plan ops-diagnostics OD16: an intentional skip is info with its reason in comparison, never an error code.
    skipped = [z for z in net.log_lines() if z.get('step')=='activity_skipped']
    assert {(z['comparison'], tuple(z['ids'])) for z in skipped}=={('blocked_d42',(9900003,)),('blocked_n27',(9900004,))}
    assert all(z['level']=='info' and z['source']=='panda' and 'error' not in z for z in skipped)
    assert not any(z.get('error','').startswith('blocked_') for z in net.log_lines())
    assert 'error=blocked_' not in net.log._stderr.getvalue()
    assert '[upb-sync][INFO] source=panda step=activity_skipped ids=[9900003] comparison=blocked_d42' in \
        net.log._stderr.getvalue().splitlines()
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
    r.functions['core_course_get_enrolled_courses_by_timeline_classification']=lambda a: original(a) if not a['offset'] else {'error':True,'exception':{'errorcode':'unknown'}}
    fake_media(monkeypatch,net)
    result=PandaSource(now=NOW).sync(u)
    assert next(b for b in result if b.name=='panda:course-list').error.value=='course_list_incomplete'
    assert exit_code(result)==1
    assert len(load(u.storage).manifest['courses'])==2
