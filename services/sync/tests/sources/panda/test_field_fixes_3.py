"""Field run 2026-11-08 on 0fe65a2 (plan field-fixes-3 §3): the assignment „Camera-Ready Paper“ (course 72242) is not
open yet; Moodle hides its description until then (`assign::show_intro`, alwaysshowdescription off), so the page has
no `.activity-description`. The run skipped it with `submission_unknown`."""

import pytest

from helpers.panda_routes import FIXTURES, page
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.panda.activities import read_activity
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.session import Session
from upb_sync.sources.panda.structure import Activity

HIDDEN_DESCRIPTION = (FIXTURES / 'html/assign_before_opening.html').read_text(encoding='utf-8')
CMID, COURSE = 9900070, 980012


def _read(panda, html):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.assign_cm(CMID, COURSE, 'assign')
    u.context.set_role(COURSE, 'student')
    u.context.set_a1(CMID)
    r.get('/mod/assign/view.php', html)
    return read_activity(s, Activity(CMID, 'Paper', 'assign', 970001, 1), COURSE, u.storage.root/'data/paper')


def test_assignment_with_hidden_description_is_read(panda, net):
    result = _read(panda, HIDDEN_DESCRIPTION)
    assert result.assignment_page and result.html == '' and result.links == ()
    assert [(d.label, d.page, d.cmid) for d in result.payload] == [('Öffnet:', 'assignment', CMID),
                                                                   ('Fällig:', 'assignment', CMID)]
    assert result.status['Abgabestatus'] == 'Bisher wurden keine Aufgaben abgegeben'
    assert result.online_text is None and not result.submitted
    assert all('action=' not in a.path and 'comment' not in a.path for a in net.server.requests)


@pytest.mark.parametrize('change', ['no dates', 'no header'])
def test_missing_description_without_activity_dates_stays_unknown(panda, change):
    """Only the documented case: a hidden description needs an opening date in the activity header."""
    if change == 'no dates':
        html = HIDDEN_DESCRIPTION.replace('class="activity-dates"', 'class="other"')
    else:
        html = HIDDEN_DESCRIPTION.replace('class="activity-header"', 'class="other"')
    with pytest.raises(PandaError) as e:
        _read(panda, html)
    assert e.value.error == ErrorCode.SUBMISSION_UNKNOWN


def test_status_table_without_description_and_header_is_unknown(panda):
    html = page('assign', COURSE, CMID, '<div class="submissionstatustable"><table><tr><th>Abgabestatus</th>'
                                       '<td>Bisher wurden keine Aufgaben abgegeben</td></tr></table></div>')
    with pytest.raises(PandaError) as e:
        _read(panda, html)
    assert e.value.error == ErrorCode.SUBMISSION_UNKNOWN
