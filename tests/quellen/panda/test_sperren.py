from hilfen.panda_routen import HOST, PandaSzenario
from panda_sync.lauf import exit_code
from panda_sync.quellen.panda import PandaQuelle
from tests.quellen.panda.test_lauf_panda import JETZT, fake_medien


def test_quiz_workshop_nur_metadaten_und_keine_lang_requests(panda, netz, monkeypatch):
    u,r = panda
    scenario=PandaSzenario(r,vier=False)
    scenario.bewertet.add(9900003)
    original=scenario.course

    def html(request):
        route=original(request)
        route.body=route.body.replace(b'Abschnittstext',b'<a href="https://panda.uni-paderborn.de/mod/page/view.php?id=9900001&amp;lang=en">Sprache</a>')
        return route

    r.server.routen[('GET',HOST,'/course/view.php')]=html
    original_assign=r.server.routen[('GET',HOST,'/mod/assign/view.php')]

    def assign_html(request):
        route=original_assign(request)
        route.body=route.body.replace(b'Aufgabentext',b'Aufgabentext <a href="https://panda.uni-paderborn.de/pluginfile.php/960001/mod_assign/intro/0/datei.pdf?lang=en">Sprache</a>')
        return route

    r.server.routen[('GET',HOST,'/mod/assign/view.php')]=assign_html
    calls=fake_medien(monkeypatch,netz)
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(u))==0
    verboten=('/mod/quiz/','/mod/workshop/','/comment/')
    assert not any(a.pfad.startswith(verboten) or any(x in a.pfad for x in ('lang=','action=','userview','assignfeedback_')) for a in netz.server.anfragen)
    assert any(p.name=='bewertung.json' for p in (u.ablage.wurzel/'data').rglob('*__m9900003/*'))
    assert {z['fehler'] for z in netz.logzeilen() if z.get('fehler','').startswith('gesperrt_')}=={'gesperrt_d42','gesperrt_n27'}
    assert all('lang=' not in link.url for _,_,links in calls for link in links)


def test_kein_assign_bei_widerspruch_der_zwei_a1_quellen(panda, netz, monkeypatch):
    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    scenario.bewertet.add(9900023)
    scenario.updates[9900023]=[]
    fake_medien(monkeypatch,netz)
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(u))==0
    assert not any(a.pfad.startswith('/mod/assign/') for a in netz.server.anfragen)


def test_kursliste_abbruch_keine_stille_vollstaendigkeit(panda, netz, monkeypatch):
    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    original=r.funktionen['core_course_get_enrolled_courses_by_timeline_classification']
    r.funktionen['core_course_get_enrolled_courses_by_timeline_classification']=lambda a: original(a) if not a['offset'] else {'error':True,'exception':{'errorcode':'unbekannt'}}
    fake_medien(monkeypatch,netz)
    result=PandaQuelle(jetzt=JETZT).synchronisiere(u)
    assert next(b for b in result if b.name=='panda:kursliste').fehler.value=='kursliste_unvollstaendig'
    assert exit_code(result)==1
    assert len(list((u.ablage.wurzel/'data').rglob('kurs.json')))==2
