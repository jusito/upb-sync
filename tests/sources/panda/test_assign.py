import pytest

from helpers.panda_routes import page
from panda_sync.output.errors import ErrorCode
from panda_sync.sources.panda.activities import read_activity
from panda_sync.sources.panda.pages import PandaError
from panda_sync.sources.panda.session import Session
from panda_sync.sources.panda.structure import Activity


@pytest.mark.parametrize('group', [False, True])
def test_assign_own_files_and_payload(panda, net, group):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900001, 980011, 'assign')
    u.context.set_role(980011, 'studierend')
    u.context.set_a1(9900001)
    html = '<div class="intro"><p>Aufgabentext</p></div><div class="submissionstatustable"><table><tr><th>Abgabestatus</th><td>Abgegeben</td></tr></table><div class="fileuploadsubmission"><a href="/pluginfile.php/960001/assignsubmission_file/submission_files/0/loesung.pdf">Eigene Datei</a></div></div><div class="activity-dates"><div><strong>Öffnet:</strong> Montag, 19. Oktober 2026, 11:00</div><div><strong>Letzte Abgabemöglichkeit:</strong> Montag, 26. Oktober 2026, 11:00</div></div>'
    if group:
        html = html.replace('Abgegeben', 'Gruppenabgabe')
    r.get('/mod/assign/view.php', page('assign', 980011, 9900001, html))
    result = read_activity(s, Activity(9900001, 'Aufgabe', 'assign', 970001, 1), 980011, u.storage.root/'data/aufgabe')
    assert len(result.links) == 1
    assert result.links[0].dir.name == 'eigene_abgabe'
    assert {d.label for d in result.payload} == {'Öffnet:', 'Letzte Abgabemöglichkeit:'}
    assert all(d.page == 'aufgabe' and d.cmid == 9900001 for d in result.payload)
    assert result.assignment_page
    assert all('action=' not in a.path and 'comment_ajax' not in a.path for a in net.server.requests)


def test_unknown_submission_structure_no_partial_release(panda):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900001, 980011, 'assign')
    u.context.set_role(980011, 'studierend')
    u.context.set_a1(9900001)
    r.get('/mod/assign/view.php', page('assign', 980011, 9900001, '<div class="intro">Aufgabe</div>'))
    with pytest.raises(PandaError) as e:
        read_activity(s, Activity(9900001, 'Aufgabe', 'assign', 970001, 1), 980011, u.storage.root/'data/aufgabe')
    assert e.value.error == ErrorCode.SUBMISSION_UNKNOWN
