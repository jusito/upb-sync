import json

import pytest

from helpers.panda_routes import PANDA, page, ajax_calls
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.panda.announcements import Forum, read_forum
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.session import Session


def prepare(panda, ux='0', mode='1'):
    u, r = panda
    r.functions['core_user_get_user_preferences'] = lambda a: {'preferences': [{'name':a['name'], 'value':ux if a['name']=='forum_useexperimentalui' else mode}], 'warnings': []}
    u.context.assign_cm(9900001, 980011, 'forum')
    u.context.set_role(980011, 'student')
    s = Session(u)
    s.login()
    return s


@pytest.mark.parametrize('ux,mode,ok', [('1','1',False),('0','4',False),('0','1',True)])
def test_preference_before_first_p6(panda, net, ux, mode, ok):
    u, r = panda
    s = prepare(panda, ux, mode)
    r.get('/mod/forum/view.php', page('forum',980011,9900001,'<div class="forum-no-discussions"></div>').replace('class="course-', 'class="forumtype-news course-'))
    if ok:
        assert read_forum(s, 980011, 9900001, u.storage.root/'data/kurs') == Forum(True, ())
    else:
        with pytest.raises(PandaError) as e:
            read_forum(s, 980011, 9900001, u.storage.root/'data/kurs')
        assert e.value.error == ErrorCode.FORUM_PREFERENCE
    assert any(a.path.startswith('/mod/forum/view.php') for a in net.server.requests) == ok


def test_news_paging_three_discussions_attachments_and_batch(panda, net):
    u, r = panda
    s = prepare(panda)
    for p, ids in [(0,[950001,950002]),(1,[950003])]:
        html = '<table class="discussion-list">'+''.join(f'<tr><td><a href="{PANDA}/mod/forum/discuss.php?d={i}">Thema</a></td></tr>' for i in ids)+'</table>'
        if p == 0:
            html += f'<nav class="pagination"><a href="{PANDA}/mod/forum/view.php?id=9900001&amp;p=1">Weiter</a></nav>'
        r.get(f'/mod/forum/view.php?id=9900001&p={p}', page('forum',980011,9900001,html).replace('class="course-', 'class="forumtype-news course-'))

    def posts(a):
        return {'courseid':980011,'forumid':940001,'warnings': [],'posts': [
            {'id':930001+a['discussionid'], 'discussionid':a['discussionid'], 'parentid':None, 'subject':'Beispielthema', 'message':'<p>Nachricht</p>',
             'timecreated':1792576800, 'author':{'fullname':'Person 01'},
             'attachments':[{'url': PANDA+'/pluginfile.php/960001/mod_forum/attachment/0/anhang.pdf', 'filename':'anhang.pdf'}]}]}

    r.functions['mod_forum_get_discussion_posts'] = posts
    forum = read_forum(s, 980011, 9900001, u.storage.root/'data/kurs')
    result = forum.announcements
    assert forum.news and len(result) == 3
    assert {b.id for b in result} == {950001,950002,950003}
    assert all(b.date == '2026-10-21' and b.title and b.links[0].dir == u.storage.root/'data/kurs' for b in result)
    assert all(u.context.origins(b.links[0].url)[0].rule == 'P11' for b in result)
    assert all('discuss.php' not in a.path and 'mode=' not in a.path for a in net.server.requests)
    requests = [a for a in net.server.requests if a.path.startswith('/lib/ajax/') and b'mod_forum_get_discussion_posts' in a.body]
    assert len(requests) == 1 and len(json.loads(requests[0].body)) == 3


def test_not_news_only_metadata_and_preference_once_per_run(panda, net):
    u, r = panda
    s = prepare(panda)
    r.get('/mod/forum/view.php', page('forum',980011,9900001,'<table class="discussion-list"></table>'))
    assert read_forum(s, 980011, 9900001, u.storage.root/'data/kurs') == Forum(False)
    assert read_forum(s, 980011, 9900001, u.storage.root/'data/kurs') == Forum(False)
    calls = ajax_calls(net.server)
    assert sum(a['methodname']=='core_user_get_user_preferences' for a in calls) == 2
    assert not any(a['methodname']=='mod_forum_get_discussion_posts' for a in calls)


def test_failed_preference_never_as_precheck_reuse(panda, net):
    u,r=panda
    s=prepare(panda)
    r.functions['core_user_get_user_preferences']={'preferences':[],'warnings':[{'warningcode':'unknown'}]}
    for _ in range(2):
        with pytest.raises(PandaError):
            read_forum(s,980011,9900001,u.storage.root/'data/kurs')
    assert not any(a.path.startswith('/mod/forum/') for a in net.server.requests)


@pytest.mark.parametrize('prefs', [[{}], ['unknown'], [{'name':'forum_useexperimentalui','value':[]}], [{'name':'forum_displaymode','value':{}}]])
def test_unknown_preference_structure_stops_before_forum(panda, net, prefs):
    u,r=panda
    s=prepare(panda)
    r.functions['core_user_get_user_preferences']={'preferences':prefs,'warnings':[]}
    if prefs and isinstance(prefs[0],dict) and 'value' in prefs[0]:
        name,value=prefs[0]['name'],prefs[0]['value']
        r.functions['core_user_get_user_preferences']=lambda a: {'preferences':[{'name':a['name'],'value':value if a['name']==name else '0'}],'warnings':[]}
    with pytest.raises(PandaError) as e:
        read_forum(s,980011,9900001,u.storage.root/'data/kurs')
    assert e.value.error==ErrorCode.FORUM_PREFERENCE
    assert not any(a.path.startswith('/mod/forum/') for a in net.server.requests)


def test_general_forum_only_page_zero_mc18(panda, net):
    """Plan moodle-coverage §5.3 (D230): the type from page 0 of P6, no further page, no P11 for its posts."""
    from helpers.panda_routes import FIXTURES
    u, r = panda
    r.functions['core_user_get_user_preferences'] = lambda a: {'preferences': [], 'warnings': []}
    u.context.assign_cm(9900409, 980013, 'forum')
    u.context.set_role(980013, 'student')
    s = Session(u)
    s.login()
    r.get('/mod/forum/view.php', (FIXTURES/'html/forum_allgemein.html').read_text())
    before = len(net.server.requests)
    assert read_forum(s, 980013, 9900409, u.storage.root/'data/kurs') == Forum(False)
    assert [q.path for q in net.server.requests[before:] if not q.path.startswith('/lib/ajax/')] == [
        '/mod/forum/view.php?id=9900409&p=0']
    assert not any(a['methodname'] == 'mod_forum_get_discussion_posts' for a in ajax_calls(net.server))


@pytest.mark.parametrize('where', ['listing', 'pagination'])
def test_unresolvable_link_in_the_listing_is_an_unknown_forum_mcr_r6(panda, net, where):
    """Review round 2 (MCR-R6 follow-up): an unresolvable URL in the forum listing makes the forum unknown
    (`announcements_unknown`), so only the announcements are skipped (D234)."""
    u, r = panda
    s = prepare(panda)
    broken = '<a href="https://[kaputt">x</a>'
    html = '<table class="discussion-list">' + (broken if where == 'listing' else '') + '</table>'
    if where == 'pagination':
        html += f'<div class="pagination">{broken}</div>'
    r.get('/mod/forum/view.php', page('forum', 980011, 9900001, html).replace('class="course-', 'class="forumtype-news course-'))
    with pytest.raises(PandaError) as e:
        read_forum(s, 980011, 9900001, u.storage.root/'data/kurs')
    assert e.value.error == ErrorCode.ANNOUNCEMENTS_UNKNOWN
