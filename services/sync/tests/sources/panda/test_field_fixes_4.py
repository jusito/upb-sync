"""Field run 2026-11-09T02:00Z (plan field-fixes-4): after the own submission of „Sheet 1“ the PDF feedback plugin
created a placeholder `assign_grades` row (`get_user_grade(…, true)` in its conversion task), P11 reported `grades`,
A1 failed and the assignment page was skipped without any log line. Every skipped assignment page now leaves an
`info` line with the failed part of A1 (D460); A1 no longer asks P11 for `grades`, the P13 row decides (D461, D39)."""

import pytest

from helpers.panda_routes import PandaScenario
from upb_sync_core.net.context import Role
from upb_sync_core.run import exit_code
from upb_sync.sources.panda import PandaSource
from upb_sync.sources.panda.role import check_role
from upb_sync.sources.panda.session import Session
from upb_sync.sources.panda.structure import structure_of

from sources.panda.test_role import grade, unparsed
from sources.panda.test_run_panda import NOW, folder

ASSIGN, COURSE = 9900023, 980011


@pytest.mark.parametrize('case,reason', [
    ('ungraded', None), ('graded', 'graded'), ('grades', None), ('warning', 'updates_unknown'),
    ('missing_instance', 'updates_unknown'), ('no_grade_row', 'grade_row_missing'),
])
def test_a1_names_the_failed_part(panda, net, case, reason):
    u, r = panda
    r.functions['core_course_check_updates'] = {
        'instances': [] if case == 'missing_instance' else [
            {'id': 9900001, 'updates': [{'name': 'grades', 'itemids': [920001]}] if case == 'grades' else []}],
        'warnings': [{'item': 'module', 'itemid': 9900001, 'warningcode': 'nonuservisible'}] if case == 'warning' else []}
    html = grade('10' if case == 'graded' else '-')
    if case == 'no_grade_row':
        html = html.replace('mod/assign/view.php?id=9900001', 'mod/assign/view.php?id=9900099')
    r.get('/grade/report/user/index.php', html)
    s = Session(u)
    s.login()
    result = check_role(s, structure_of(unparsed(), COURSE))
    assert result.role == Role.STUDENT
    assert (9900001 in result.a1) == (reason is None)
    assert result.a1_skipped == ({} if reason is None else {9900001: reason})


def test_skipped_assignment_page_is_logged(panda, net):
    """A graded assignment: no P5, one `info` line with the reason, no error; the course stays complete."""
    u, r = panda
    PandaScenario(r, four=False).graded.add(ASSIGN)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    assert not any(q.path.startswith('/mod/assign/') for q in net.server.requests)
    lines = [z for z in net.log_lines() if z.get('step') == 'assignment_skipped']
    assert [(z['level'], z['comparison'], z['ids'], 'error' in z) for z in lines] == [
        ('info', 'graded', [COURSE, ASSIGN], False)]


def test_placeholder_grade_record_reads_own_submission(panda, net):
    """D461: „Sheet 1“ after the own submission (P11 `grades` from the placeholder, P13 „–“): the run reads the
    assignment page and mirrors the own submission; no `assignment_skipped` line."""
    from helpers.panda_routes import FIXTURES
    u, r = panda
    scenario = PandaScenario(r, four=False)
    scenario.updates[ASSIGN] = [{'name': 'grades', 'itemids': [920001]}]
    r.get('/mod/assign/view.php', (FIXTURES/'html/assign_submitted.html').read_text(encoding='utf-8'))
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    assert any(q.path.startswith('/mod/assign/view.php') for q in net.server.requests)
    assert not [z for z in net.log_lines() if z.get('step') == 'assignment_skipped']
    own = folder(u, 'activities', ASSIGN)/'my-submission'
    assert (own/'online-text.md').is_file()
    assert (own/'Loesung Teil 1.pdf').is_file()
