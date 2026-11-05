import json

import pytest

from helpers.panda_routes import FIXTURES, HOST, PANDA, page
from upb_sync.media.job import Kind
from upb_sync_core.net.client import PolicyRejected
from upb_sync_core.net.context import YtDlpRejected
from upb_sync.sources.panda.activities import read_activity, media_links
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.session import Session
from upb_sync.sources.panda.structure import Activity


@pytest.mark.parametrize('module_name,html,kinds', [
    ('resource', '<video><source src="/pluginfile.php/960001/mod_resource/content/0/video.mp4"></video><a class="mediafallbacklink" href="/pluginfile.php/960001/mod_resource/content/0/video.mp4">Video</a>', [Kind.VIDEO]),
    ('folder', '<div class="foldertree"><a href="/pluginfile.php/960001/mod_folder/content/0/unter/datei.pdf">Datei</a></div>', [Kind.FILE]),
    ('page', '<div class="box generalbox"><p>Anleitung</p><img src="/pluginfile.php/960001/mod_page/content/0/bild.png"></div>', [Kind.FILE]),
    ('url', '<div class="urlworkaround"><a href="https://example.org/ziel">Ziel</a></div>', []),
    ('vimp', '<iframe src="https://videos.uni-paderborn.de/media/embed?key=<VIMP_KEY>&amp;token=<VIMP_TOKEN>"></iframe>', [Kind.VIMP]),
])
def test_pages_and_media_origin(panda, net, module_name, html, kinds):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900001, 980011, module_name)
    u.context.set_role(980011, 'student')
    r.get(f'/mod/{module_name}/view.php', page(module_name, 980011, 9900001, html))
    result = read_activity(s, Activity(9900001, 'Aktivität', module_name, 970001, 1), 980011, u.storage.root/'data/aktivitaet')
    assert [l.kind for l in result.links] == kinds
    assert all(l.course == 980011 and l.cmid == 9900001 for l in result.links)
    for link in result.links:
        assert u.context.origins(link.url)
        if link.kind == Kind.VIMP:
            assert u.register.contains(r.secrets['VIMP_KEY'])
            assert u.register.contains(r.secrets['VIMP_TOKEN'])
            net.server.route('GET', 'videos.uni-paderborn.de', '/media/embed')
        with u.client.send('GET', link.url, course=980011):
            pass
    before = net.state_now()
    with pytest.raises(PolicyRejected) as e:
        u.client.send('GET', PANDA+'/pluginfile.php/960001/mod_resource/content/0/fremd.pdf', course=980011)
    assert e.value.error.value == 'origin_missing'
    assert net.state_now() == before
    if module_name=='vimp':
        with pytest.raises(PolicyRejected) as e:
            u.client.send('GET','https://videos.uni-paderborn.de/media/embed?key=fremde_herkunft',course=980011)
        assert e.value.error.value=='origin_missing'
        assert net.state_now()==before


@pytest.mark.parametrize('module_name,destination,kinds', [('resource', '/pluginfile.php/960001/mod_resource/content/0/datei.pdf', [Kind.FILE]),
                                          ('url', 'https://example.org/ausserhalb', [])])
def test_redirects_no_destination_fetches(panda, net, module_name, destination, kinds):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900001, 980011, module_name)
    u.context.set_role(980011, 'student')
    redirect = json.loads((FIXTURES/'http/resource_redirect.json').read_text()) if module_name=='resource' else {'status':303,'location':destination}
    assert redirect['location']==destination
    net.server.route('GET', HOST, f'/mod/{module_name}/view.php', status=redirect['status'], header={'Location':redirect['location']})
    before = len(net.server.requests)
    result = read_activity(s, Activity(9900001, 'Aktivität', module_name, 970001, 1), 980011, u.storage.root/'data/aktivitaet')
    assert [l.kind for l in result.links] == kinds
    assert len(net.server.requests) == before+1


def test_youtube_in_label_and_no_lang_links(panda, net):
    u, r = panda
    u.context.set_role(980011, 'student')
    html = '<iframe src="https://www.youtube.com/embed/abcdefghijk"></iframe><a href="https://panda.uni-paderborn.de/pluginfile.php/960001/mod_label/content/0/datei.pdf?lang=en">Ignorieren</a>'
    links = media_links(html, u, rule='P4', course=980011, dir=u.storage.root/'data/abschnitt')
    assert len(links) == 1 and links[0].kind == Kind.YOUTUBE
    call = u.context.start_ytdlp(links[0].url, 980011)
    assert call.start_url == 'https://www.youtube.com/watch?v=abcdefghijk'
    u.context.stop_ytdlp(call)
    before = net.state_now()
    with pytest.raises(YtDlpRejected):
        u.context.start_ytdlp('https://www.youtube.com/watch?v=lmnopqrstuv', 980011)
    assert net.state_now() == before


@pytest.mark.parametrize('file,type,course,cmid', [('assign','assign',980011,9900023),
    ('folder','folder',980013,9900051),('vimp','vimp',980011,9900031),('resource_video','resource',980013,9900045)])
def test_redacted_activity_fixtures_productive_parse(panda, net, file, type, course, cmid):
    u,r=panda
    s=Session(u)
    s.login()
    u.context.assign_cm(cmid,course,type)
    u.context.set_role(course,'student')
    if type=='assign':
        u.context.set_a1(cmid)
    r.get(f'/mod/{type}/view.php',(FIXTURES/'html'/(file+'.html')).read_text())
    result=read_activity(s,Activity(cmid,'Aktivität',type,970001,1),course,u.storage.root/'data/aktivitaet')
    assert result.html is not None
    assert result.assignment_page == (type=='assign')
    assert result.links or type=='assign'
    for link in result.links:
        assert u.context.origins(link.url)


def test_unregistrable_vimp_token_is_page_error(panda):
    u,_=panda
    with pytest.raises(PandaError):
        media_links('<iframe src="https://videos.uni-paderborn.de/media/embed?key=x"></iframe>',u,
                    rule='P5',course=980011,dir=u.storage.root/'data/aktivitaet')


@pytest.mark.parametrize('module_name,reason', [('quiz', 'blocked_d42'), ('workshop', 'blocked_n27')])
def test_quiz_and_workshop_skipped_without_error_code_od16(panda, net, module_name, reason):
    """Plan ops-diagnostics OD16 (D42, D44): no request, an info line with the reason in comparison."""
    u, r = panda
    s = Session(u)
    before = len(net.server.requests)
    result = read_activity(s, Activity(9900003, 'Test', module_name, 970001, 1), 980011, u.storage.root/'data/x')
    assert result.links == () and len(net.server.requests) == before
    (z,) = [z for z in net.log_lines() if z.get('step') == 'activity_skipped']
    assert (z['level'], z['source'], z['ids'], z['comparison']) == ('info', 'panda', [9900003], reason)
    assert 'error' not in z
