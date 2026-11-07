import pytest
from bs4 import BeautifulSoup

from helpers.panda_routes import page
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.panda.activities import read_activity
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.session import Session
from upb_sync.sources.panda.structure import Activity


@pytest.mark.parametrize('group', [False, True])
def test_assign_own_files_and_payload(panda, net, group):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900001, 980011, 'assign')
    u.context.set_role(980011, 'student')
    u.context.set_a1(9900001)
    html = '<div class="intro"><p>Aufgabentext</p></div><div class="submissionstatustable"><table><tr><th>Abgabestatus</th><td>Abgegeben</td></tr></table><div class="plugincontentsummary summary_assignsubmission_file_5"><div class="fileuploadsubmission"><a href="/pluginfile.php/960001/assignsubmission_file/submission_files/0/loesung.pdf">Eigene Datei</a></div></div></div><div class="activity-dates"><div><strong>Öffnet:</strong> Montag, 19. Oktober 2026, 11:00</div><div><strong>Letzte Abgabemöglichkeit:</strong> Montag, 26. Oktober 2026, 11:00</div></div>'
    if group:
        html = html.replace('Abgegeben', 'Gruppenabgabe')
    r.get('/mod/assign/view.php', page('assign', 980011, 9900001, html))
    result = read_activity(s, Activity(9900001, 'Aufgabe', 'assign', 970001, 1), 980011, u.storage.root/'data/aufgabe')
    assert len(result.links) == 1
    assert result.links[0].dir.name == 'my-submission'
    assert {d.label for d in result.payload} == {'Öffnet:', 'Letzte Abgabemöglichkeit:'}
    assert all(d.page == 'assignment' and d.cmid == 9900001 for d in result.payload)
    assert result.assignment_page
    assert all('action=' not in a.path and 'comment_ajax' not in a.path for a in net.server.requests)


def test_unknown_submission_structure_no_partial_release(panda):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(9900001, 980011, 'assign')
    u.context.set_role(980011, 'student')
    u.context.set_a1(9900001)
    r.get('/mod/assign/view.php', page('assign', 980011, 9900001, '<div class="intro">Aufgabe</div>'))
    with pytest.raises(PandaError) as e:
        read_activity(s, Activity(9900001, 'Aufgabe', 'assign', 970001, 1), 980011, u.storage.root/'data/aufgabe')
    assert e.value.error == ErrorCode.SUBMISSION_UNKNOWN


# Plan quiz-submissions §5.1 (D144, QS10): the own submission only from the plugin fields of the status table

from helpers.panda_routes import FIXTURES

SUBMITTED = (FIXTURES / 'html/assign_submitted.html').read_text(encoding='utf-8')
SHEET = (FIXTURES / 'html/assign.html').read_text(encoding='utf-8')
OWN = 'my-submission'


def _read(panda, html, cmid=9900023):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(cmid, 980011, 'assign')
    u.context.set_role(980011, 'student')
    u.context.set_a1(cmid)
    r.get('/mod/assign/view.php', html)
    return read_activity(s, Activity(cmid, 'Aufgabe', 'assign', 970001, 1), 980011, u.storage.root/'data/aufgabe')


def test_assignment_attachment_is_never_own_submission(panda):
    """Regression B6: in the structure of „Sheet 1“ the only .fileuploadsubmission is the attachment in the intro."""
    result = _read(panda, SHEET)
    assert [l.url.split('/')[-1] for l in result.links] == ['ExerciseSheet_01.docx?forcedownload=1']
    assert all(l.dir.name != OWN for l in result.links)
    assert result.online_text is None


def test_submitted_assignment_files_online_text_and_no_comments(panda, net):
    """QS10: 6 own files (summary shows only the count), the full online text above 140 characters with its
    embedded image, never a comment or its attachment, the assignment attachment beside it."""
    result = _read(panda, SUBMITTED)
    own = sorted(l.url.rsplit('/', 1)[1] for l in result.links if l.dir.name == OWN)
    assert own == [f'Loesung%20Teil%20{i}.pdf?forcedownload=1' for i in range(1, 7)] + ['Skizze.png']
    assert [l.url.rsplit('/', 1)[1] for l in result.links if l.dir.name != OWN] == [
        'Aufgabenblatt%2001.pdf?forcedownload=1']
    assert not any('assignsubmission_comments' in l.url for l in result.links)
    assert 'nur die verborgene Vollfassung den ganzen Text enthält.' in result.online_text
    assert len(BeautifulSoup(result.online_text, 'html.parser').get_text()) > 140
    assert 'Kommentar' not in result.online_text and 'expandsummaryicon' not in result.online_text
    assert 'viewpluginassignsubmission' not in result.online_text
    assert all('action=' not in q.path for q in net.server.requests)


def test_online_text_with_external_links_only_is_no_unknown_submission(panda):
    """QS10: external links in the online text stay links; nothing is loaded, no submission_unknown."""
    html = SUBMITTED.replace(
        BeautifulSoup(SUBMITTED, 'html.parser').select_one('[class*="full_assignsubmission_onlinetext_"] img').decode(),
        '<a href="https://example.org/zweite">Zweite Quelle</a>')
    soup = BeautifulSoup(html, 'html.parser')
    for node in soup.select('[class*="assignsubmission_file_"]'):
        node.decompose()
    result = _read(panda, str(soup))
    assert not [l for l in result.links if l.dir.name == OWN]
    assert 'https://example.org/zweite' in result.online_text and 'https://example.org/quelle' in result.online_text


def test_file_field_without_allowed_pluginfile_link_is_unknown(panda):
    """QS10: a file field with a link that does not become an allowed pluginfile link → submission_unknown."""
    soup = BeautifulSoup(SUBMITTED, 'html.parser')
    for link in soup.select('[class*="full_assignsubmission_file_"] .fileuploadsubmission a'):
        link['href'] = 'https://panda.uni-paderborn.de/mod/assign/view.php?id=9900023&action=downloadall'
    with pytest.raises(PandaError) as error:
        _read(panda, str(soup))
    assert error.value.error == ErrorCode.SUBMISSION_UNKNOWN


def test_without_submission_no_own_links_and_no_online_text(panda):
    soup = BeautifulSoup(SUBMITTED, 'html.parser')
    for node in soup.select('[class*="assignsubmission_file_"], [class*="assignsubmission_onlinetext_"]'):
        node.decompose()
    result = _read(panda, str(soup))
    assert not [l for l in result.links if l.dir.name == OWN] and result.online_text is None


# CC19 (plan calendar-confirmation §6.3, D323): the own submission from the class of the status cell, independent of
# the language of the profile

@pytest.mark.parametrize('cell, submitted', [
    ('<td class="submissionstatussubmitted cell c1 lastcol">Zur Bewertung abgegeben</td>', True),
    ('<td class="submissionstatussubmitted cell c1 lastcol">Submitted for grading</td>', True),
    ('<td class="submissionstatusnew cell c1 lastcol">Keine Abgabe</td>', False),
    ('<td class="submissionstatusdraft cell c1 lastcol">Entwurf</td>', False),
    ('<td class="submissionstatusreopened cell c1 lastcol">Wieder geöffnet</td>', False),
    ('<td class="cell c1 lastcol">Zur Bewertung abgegeben</td>', False),
], ids=['submitted', 'english', 'new', 'draft', 'reopened', 'without_class'])
def test_own_submission_from_the_class_of_the_status_cell_cc19(panda, cell, submitted):
    html = SUBMITTED.replace('<td class="submissionstatussubmitted cell c1 lastcol">Zur Bewertung abgegeben</td>', cell)
    assert _read(panda, html).submitted is submitted


def test_group_submission_counts_cc19(panda):
    """Moodle 4.5 renders the group status with the same class (`renderer.php` line 748)."""
    html = SUBMITTED.replace(
        '<td class="submissionstatussubmitted cell c1 lastcol">Zur Bewertung abgegeben</td>',
        '<td class="cell c1 lastcol">Gruppe A</td></tr><tr><th class="cell c0">Status der Gruppenabgabe</th>'
        '<td class="submissionstatussubmitted cell c1 lastcol">Abgegeben</td>')
    assert _read(panda, html).submitted is True
