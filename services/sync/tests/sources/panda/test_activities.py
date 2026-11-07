import json

import pytest

from helpers.panda_routes import FIXTURES, HOST, PANDA, page
from upb_sync.media.job import Kind
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.client import PolicyRejected
from upb_sync_core.net.context import YtDlpRejected
from upb_sync.sources.panda.activities import read_activity, media_links
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.session import Session
from upb_sync.sources.panda.structure import Activity


# moodle-coverage D241: `resource` and `url` pages are read only through their redirect (MC15)
@pytest.mark.parametrize('module_name,html,kinds', [
    ('folder', '<div class="foldertree"><a href="/pluginfile.php/960001/mod_folder/content/0/unter/datei.pdf">Datei</a></div>', [Kind.FILE]),
    ('page', '<div class="box generalbox"><p>Anleitung</p><img src="/pluginfile.php/960001/mod_page/content/0/bild.png"></div>', [Kind.FILE]),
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
    ('folder','folder',980013,9900051),('vimp','vimp',980011,9900031)])  # resource_video: MC15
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


# Plan moodle-coverage §5.1 (D241, MC15): `resource` and `url` always with redirect=1; a 200 reply is unknown.

@pytest.mark.parametrize('module_name,fixture,kinds', [
    ('resource', 'resource_redirect', [Kind.FILE]),
    ('resource', 'resource_redirect_download', [Kind.FILE]),
    ('url', 'url_redirect', []),
])
def test_file_and_link_always_with_redirect_mc15(panda, net, module_name, fixture, kinds):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900001, 980011, module_name)
    u.context.set_role(980011, 'student')
    redirect = json.loads((FIXTURES/'http'/(fixture+'.json')).read_text())
    net.server.route('GET', HOST, f'/mod/{module_name}/view.php', status=redirect['status'],
                     header={'Location': redirect['location']})
    before = len(net.server.requests)
    result = read_activity(s, Activity(9900001, 'Aktivität', module_name, 970001, 1), 980011,
                           u.storage.root/'data/aktivitaet')
    assert [q.path for q in net.server.requests[before:]] == [f'/mod/{module_name}/view.php?id=9900001&redirect=1']
    assert [l.kind for l in result.links] == kinds
    if module_name == 'resource':
        assert result.links[0].url == PANDA + redirect['location']
        with u.client.send('GET', result.links[0].url, course=980011):
            pass
    else:
        assert redirect['location'] in result.html


@pytest.mark.parametrize('module_name,html', [
    ('resource', (FIXTURES/'html/resource_video.html').read_text()),
    ('url', page('url', 980011, 9900001, '<div class="urlworkaround"><a href="https://example.org/ziel">Ziel</a></div>')),
    ('resource', '<html><frameset><frame src="https://panda.uni-paderborn.de/pluginfile.php/1/mod_resource/content/0/a.pdf"></frameset></html>'),
], ids=['embedded', 'workaround', 'frame'])
def test_reply_200_is_unknown_mc15(panda, net, module_name, html):
    """Embedded, in a frame or `resource_print_filenotfound`: with redirect=1 a page means an unknown form."""
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900001, 980011, module_name)
    u.context.assign_cm(9900045, 980013, module_name)
    u.context.set_role(980011, 'student')
    u.context.set_role(980013, 'student')
    r.get(f'/mod/{module_name}/view.php', html)
    cmid, course = (9900045, 980013) if 'cmid-9900045' in html else (9900001, 980011)
    with pytest.raises(PandaError) as e:
        read_activity(s, Activity(cmid, 'Aktivität', module_name, 970001, 1), course, u.storage.root/'data/x')
    assert e.value.error == ErrorCode.PAGE_UNRECOGNIZED
    assert not any(q.path.startswith('/pluginfile.php/') for q in net.server.requests)


# Plan moodle-coverage §5.4 (D243, MC16): a book through its print view, only the chapters.

def _book(panda, html=None):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900406, 980013, 'book')
    u.context.set_role(980013, 'student')
    r.get('/mod/book/tool/print/index.php', html if html is not None else (FIXTURES/'html/book_print.html').read_text())
    return u, s


def test_book_chapters_from_the_print_view_mc16(panda, net):
    u, s = _book(panda)
    before = len(net.server.requests)
    result = read_activity(s, Activity(9900406, 'Skript', 'book', 9700402, 5), 980013, u.storage.root/'data/skript')
    assert [q.path for q in net.server.requests[before:]] == ['/mod/book/tool/print/index.php?id=9900406']
    assert 'Das Skript beginnt hier.' in result.html and 'Ein Begriff' in result.html and 'Ein Beispiel' in result.html
    assert 'Erika Druckerin' not in result.html and '2026' not in result.html and 'Buch drucken' not in result.html
    assert 'Begleitendes Skript' not in result.html and 'book_toc' not in result.html
    assert sorted(l.url.rsplit('/', 1)[1] for l in result.links) == ['daten.csv', 'schema.png']
    assert all(l.kind == Kind.FILE and '/mod_book/chapter/' in l.url and l.cmid == 9900406 for l in result.links)
    for link in result.links:
        assert u.context.origins(link.url)[0].rule == 'P5'


@pytest.mark.parametrize('html', [
    page('book', 980013, 9900406, '<div class="book_content">Kapitel</div>'),
    (FIXTURES/'html/book_print.html').read_text().replace('cmid-9900406', 'cmid-9900407'),
    (FIXTURES/'html/book_print.html').read_text().replace('class="book p-4"', 'class="buch"'),
], ids=['view_page', 'foreign_cm', 'unknown_form'])
def test_unknown_print_view_mc16(panda, net, html):
    u, s = _book(panda, html)
    with pytest.raises(PandaError) as e:
        read_activity(s, Activity(9900406, 'Skript', 'book', 9700402, 5), 980013, u.storage.root/'data/skript')
    assert e.value.error == ErrorCode.PAGE_UNRECOGNIZED


def test_empty_book_mc16(panda, net):
    html = (FIXTURES/'html/book_print.html').read_text()
    html = html[:html.index('<div class="book_chapter')] + '</div>\n</section></div>\n</body></html>\n'
    u, s = _book(panda, html)
    result = read_activity(s, Activity(9900406, 'Skript', 'book', 9700402, 5), 980013, u.storage.root/'data/skript')
    assert result.html == '' and result.links == ()


# Plan moodle-coverage §6.2, §6.3 (D231, D239; MC24, MC25)

AUDIO = 'https://panda.uni-paderborn.de/pluginfile.php/960001/mod_page/content/0/'


@pytest.mark.parametrize('html,kind', [
    (f'<audio controls><source src="{AUDIO}vortrag.mp3" type="audio/mpeg"></audio>', Kind.FILE),
    (f'<audio src="{AUDIO}vortrag.ogg"></audio>', Kind.FILE),
    (f'<a class="mediafallbacklink" href="{AUDIO}vortrag.m4a">Vortrag</a>', Kind.FILE),
    (f'<audio><a class="mediafallbacklink" href="{AUDIO}vortrag.mp4">Vortrag</a></audio>', Kind.FILE),
    (f'<a href="{AUDIO}lied.WAV">Lied</a>', Kind.FILE),
    (f'<video><source src="{AUDIO}film.mp4"></video>', Kind.VIDEO),
    (f'<video><source src="{AUDIO}nur-ton.mp3"></video>', Kind.VIDEO),  # known limit: a sound track in <video>
    (f'<video><a class="mediafallbacklink" href="{AUDIO}film.mp4">Film</a></video>', Kind.VIDEO),
], ids=['audio_source', 'audio_src', 'fallback_m4a', 'fallback_in_audio', 'link_wav', 'video', 'video_mp3',
        'video_fallback'])
def test_audio_is_a_file_mc25(panda, html, kind):
    u, r = panda
    (link,) = media_links(html, u, rule='P5', course=980011, dir=u.storage.root/'data/x', cmid=9900001)
    assert link.kind == kind


def test_youtube_variants_in_texts_mc24(panda):
    u, r = panda
    html = ('<iframe src="https://www.youtube-nocookie.com/embed/abcdefghijk"></iframe>'
            '<a href="https://youtube.com/shorts/lmnopqrstuv">Kurz</a>'
            '<a href="https://www.youtube.com/live/zyxwvutsrqp">Live</a><iframe src="https://player.vimeo.com/video/1234"></iframe>')
    links = media_links(html, u, rule='P4', course=980011, dir=u.storage.root/'data/x')
    assert [(l.kind, l.url) for l in links] == [
        (Kind.YOUTUBE, 'https://www.youtube-nocookie.com/embed/abcdefghijk'),
        (Kind.YOUTUBE, 'https://youtube.com/shorts/lmnopqrstuv')]


def test_only_files_of_allowed_components_mc26(panda):
    """Plan moodle-coverage §6.4 (D238): the same components as P7; any other file link is counted, not loaded."""
    from upb_sync.sources.panda.skips import Skips
    u, r = panda
    base = 'https://panda.uni-paderborn.de/pluginfile.php/960001/'
    allowed = ['mod_url/intro/a.png', 'mod_vimp/intro/b.png', 'mod_book/chapter/3/c.png', 'mod_book/intro/d.png',
               'mod_label/intro/e.png']
    other = ['user/icon/boost/f1', 'contentbank/public/1/g.h5p', 'block_html/content/h.png', 'mod_book/content/i.png',
             'mod_glossary/entry/5/j.png']
    html = ''.join(f'<img src="{base}{p}">' for p in allowed + other)
    skips = Skips(u, 980011)
    links = media_links(html, u, rule='P4', course=980011, dir=u.storage.root/'data/x', skips=skips)
    assert [l.url.removeprefix(base) for l in links] == allowed
    assert skips.not_loaded == len(other) and skips.first is None
    assert all(not u.context.origins(base + p) for p in other)


@pytest.mark.parametrize('broken', ['https://[kaputt', 'http://[::1', '//[x/y'])
def test_invalid_url_skips_only_its_node_mcr_r6(panda, net, broken):
    """Review round 2, MCR-R6 (D234): a URL that cannot be resolved is an unknown media node; the medium beside it is
    still loaded."""
    from upb_sync.sources.panda.skips import Skips
    u, r = panda
    image = 'https://panda.uni-paderborn.de/pluginfile.php/960001/mod_label/intro/bild.png'
    html = f'<a href="{broken}">Kaputt</a><img src="{image}" alt="Bild">'
    skips = Skips(u, 980011)
    links = media_links(html, u, rule='P4', course=980011, dir=u.storage.root/'data/x', cmid=9900061, skips=skips)
    assert [l.url for l in links] == [image]
    assert u.context.origins(image)
    assert skips.first == ErrorCode.PAGE_UNRECOGNIZED
    (z,) = [z for z in net.log_lines() if z.get('step') == 'element_skipped']
    assert (z['comparison'], z['error'], z['ids']) == ('embedded_media', 'page_unrecognized', [980011, 9900061])


@pytest.mark.parametrize('module_name', ['resource', 'url'])
def test_unresolvable_redirect_target_is_an_unknown_page_mcr_r6(panda, net, module_name):
    """Review round 2 (MCR-R6 follow-up): an unresolvable `Location` of P5 is an unknown page; no further request."""
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900001, 980011, module_name)
    u.context.set_role(980011, 'student')
    net.server.route('GET', HOST, f'/mod/{module_name}/view.php', status=303, header={'Location': 'https://[kaputt/x'})
    before = len(net.server.requests)
    with pytest.raises(PandaError) as e:
        read_activity(s, Activity(9900001, 'Aktivität', module_name, 970001, 1), 980011, u.storage.root/'data/x')
    assert e.value.error == ErrorCode.PAGE_UNRECOGNIZED and len(net.server.requests) == before + 1
    assert u.context.aborted is None
