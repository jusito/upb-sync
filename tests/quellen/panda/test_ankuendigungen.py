import json

import pytest

from hilfen.panda_routen import PANDA, seite, ajax_aufrufe
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.quellen.panda.ankuendigungen import lese_forum
from panda_sync.quellen.panda.seiten import PandaFehler
from panda_sync.quellen.panda.sitzung import Sitzung


def vorbereiten(panda, ux='0', mode='1'):
    u, r = panda
    r.funktionen['core_user_get_user_preferences'] = lambda a: {'preferences': [{'name':a['name'], 'value':ux if a['name']=='forum_useexperimentalui' else mode}], 'warnings': []}
    u.kontext.ordne_cm_zu(9900001, 980011, 'forum')
    u.kontext.setze_rolle(980011, 'studierend')
    s = Sitzung(u)
    s.login()
    return s


@pytest.mark.parametrize('ux,mode,ok', [('1','1',False),('0','4',False),('0','1',True)])
def test_praeferenz_vor_erstem_p6(panda, netz, ux, mode, ok):
    u, r = panda
    s = vorbereiten(panda, ux, mode)
    r.get('/mod/forum/view.php', seite('forum',980011,9900001,'<div class="forum-no-discussions"></div>').replace('class="course-', 'class="forumtype-news course-'))
    if ok:
        assert lese_forum(s, 980011, 9900001, u.ablage.wurzel/'data/kurs') == ()
    else:
        with pytest.raises(PandaFehler) as e:
            lese_forum(s, 980011, 9900001, u.ablage.wurzel/'data/kurs')
        assert e.value.fehler == Fehler.FORUM_PRAEFERENZ
    assert any(a.pfad.startswith('/mod/forum/view.php') for a in netz.server.anfragen) == ok


def test_news_paging_drei_diskussionen_anhaenge_und_batch(panda, netz):
    u, r = panda
    s = vorbereiten(panda)
    for p, ids in [(0,[950001,950002]),(1,[950003])]:
        html = '<table class="discussion-list">'+''.join(f'<tr><td><a href="{PANDA}/mod/forum/discuss.php?d={i}">Thema</a></td></tr>' for i in ids)+'</table>'
        if p == 0:
            html += f'<nav class="pagination"><a href="{PANDA}/mod/forum/view.php?id=9900001&amp;p=1">Weiter</a></nav>'
        r.get(f'/mod/forum/view.php?id=9900001&p={p}', seite('forum',980011,9900001,html).replace('class="course-', 'class="forumtype-news course-'))

    def posts(a):
        return {'courseid':980011,'forumid':940001,'warnings': [],'posts': [
            {'id':930001+a['discussionid'], 'discussionid':a['discussionid'], 'parentid':None, 'subject':'Beispielthema', 'message':'<p>Nachricht</p>',
             'timecreated':1792576800, 'author':{'fullname':'Person 01'},
             'attachments':[{'url': PANDA+'/pluginfile.php/960001/mod_forum/attachment/0/anhang.pdf', 'filename':'anhang.pdf'}]}]}

    r.funktionen['mod_forum_get_discussion_posts'] = posts
    result = lese_forum(s, 980011, 9900001, u.ablage.wurzel/'data/kurs')
    assert len(result) == 3
    assert {b.id for b in result} == {950001,950002,950003}
    assert all(b.stamm.endswith('__d'+str(b.id)) and b.links[0].ordner.name == b.stamm for b in result)
    assert all(u.kontext.herkuenfte(b.links[0].url)[0].regel == 'P11' for b in result)
    assert all('discuss.php' not in a.pfad and 'mode=' not in a.pfad for a in netz.server.anfragen)
    requests = [a for a in netz.server.anfragen if a.pfad.startswith('/lib/ajax/') and b'mod_forum_get_discussion_posts' in a.body]
    assert len(requests) == 1 and len(json.loads(requests[0].body)) == 3


def test_nicht_news_nur_metadaten_und_praeferenz_einmal_pro_lauf(panda, netz):
    u, r = panda
    s = vorbereiten(panda)
    r.get('/mod/forum/view.php', seite('forum',980011,9900001,'<table class="discussion-list"></table>'))
    assert lese_forum(s, 980011, 9900001, u.ablage.wurzel/'data/kurs') == ()
    assert lese_forum(s, 980011, 9900001, u.ablage.wurzel/'data/kurs') == ()
    calls = ajax_aufrufe(netz.server)
    assert sum(a['methodname']=='core_user_get_user_preferences' for a in calls) == 2
    assert not any(a['methodname']=='mod_forum_get_discussion_posts' for a in calls)


def test_fehlgeschlagene_praeferenz_niemals_als_vorpruefung_wiederverwenden(panda, netz):
    u,r=panda
    s=vorbereiten(panda)
    r.funktionen['core_user_get_user_preferences']={'preferences':[],'warnings':[{'warningcode':'unbekannt'}]}
    for _ in range(2):
        with pytest.raises(PandaFehler):
            lese_forum(s,980011,9900001,u.ablage.wurzel/'data/kurs')
    assert not any(a.pfad.startswith('/mod/forum/') for a in netz.server.anfragen)


@pytest.mark.parametrize('prefs', [[{}], ['unbekannt'], [{'name':'forum_useexperimentalui','value':[]}], [{'name':'forum_displaymode','value':{}}]])
def test_unbekannte_praeferenzstruktur_stoppt_vor_forum(panda, netz, prefs):
    u,r=panda
    s=vorbereiten(panda)
    r.funktionen['core_user_get_user_preferences']={'preferences':prefs,'warnings':[]}
    if prefs and isinstance(prefs[0],dict) and 'value' in prefs[0]:
        name,value=prefs[0]['name'],prefs[0]['value']
        r.funktionen['core_user_get_user_preferences']=lambda a: {'preferences':[{'name':a['name'],'value':value if a['name']==name else '0'}],'warnings':[]}
    with pytest.raises(PandaFehler) as e:
        lese_forum(s,980011,9900001,u.ablage.wurzel/'data/kurs')
    assert e.value.fehler==Fehler.FORUM_PRAEFERENZ
    assert not any(a.pfad.startswith('/mod/forum/') for a in netz.server.anfragen)
