from bs4 import BeautifulSoup

from upb_sync.sources.panda.grades import read_grade_rows


def test_lines_over_cmid_also_tests_without_test_fetch():
    soup = BeautifulSoup('<table class="user-grade"><tr><th class="column-itemname" id="row_501_77"><a href="https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900010">Test</a></th><td class="column-grade">15,0</td><td class="column-range">0–20</td><td class="column-feedback"><p>Gut</p></td></tr></table>', 'html.parser')
    (b,) = read_grade_rows(soup, {9900010:'quiz'})
    assert b.values == {'grade':'15,0', 'range':'0–20'}
    assert '<p>Gut</p>' in b.feedback
    assert not b.ungraded


# Plan readability §6.5 (RD20): parser correction for the Moodle 4.5 user report

import pytest

from helpers.paths import FIXTURES

from upb_sync.sources.panda.pages import PandaError
from upb_sync_core.output.errors import ErrorCode

_REPORT = FIXTURES / "panda/html/grade_report.html"
_MODULES = {9900010: "quiz", 9900011: "quiz", 9900012: "assign"}


def _soup():
    return BeautifulSoup(_REPORT.read_text(), "html.parser")


def test_menu_text_stripped_from_grade_cells():
    grades = {r.cmid: r for r in read_grade_rows(_soup(), _MODULES) if r.cmid is not None}
    assert grades[9900010].values["grade"] == "8,50"
    assert grades[9900011].values["grade"] == "7,25"
    assert grades[9900012].values["grade"] == "-" and grades[9900012].ungraded
    assert not grades[9900010].ungraded
    for grade in grades.values():
        assert not any("Aktionen" in v or "Bewertungsanalyse" in v for v in grade.values.values())


def test_all_rows_in_table_order_with_ids_and_parents():
    rows = read_grade_rows(_soup(), _MODULES)
    assert [r.key for r in rows] == ["category-7001", "category-7002", "item-8001", "category-7003", "item-8002",
                                      "item-8003", "item-8004", "item-8005", "item-8006", "item-8007", "item-8008",
                                      "item-8009"]
    assert [r.position for r in rows] == list(range(1, 13))
    by_key = {r.key: r for r in rows}
    assert by_key["category-7001"].parent is None and by_key["category-7001"].kind == "category"
    assert by_key["category-7001"].name == "Synthetischer Kurs (in English)"
    assert by_key["category-7003"].parent == "category-7001"
    assert by_key["item-8002"].parent == "category-7003" and by_key["item-8002"].type == "Manueller Aspekt"
    assert by_key["item-8002"].name == "CSR CTF" and "Gut gelöst" in by_key["item-8002"].feedback
    assert by_key["item-8009"].parent == "category-7001" and by_key["item-8009"].type == "Gesamtergebnis"
    assert by_key["item-8006"].cmid == 9900010 and by_key["item-8002"].cmid is None
    assert by_key["item-8006"].values["contributiontocoursetotal"] == "–"
    assert all("4242" not in repr(r) for r in rows)


def test_row_without_item_id_is_unknown():
    soup = BeautifulSoup('<table class="user-grade"><tr><th class="column-itemname" id="x_1">A</th>'
                         '<td class="column-grade">1</td></tr></table>', "html.parser")
    with pytest.raises(PandaError) as exc:
        read_grade_rows(soup, {})
    assert exc.value.error == ErrorCode.GRADE_UNKNOWN
    soup = BeautifulSoup('<table class="user-grade"><tr><th class="column-itemname">A</th></tr></table>', "html.parser")
    with pytest.raises(PandaError):
        read_grade_rows(soup, {})


# Plan field-fixes-2 §3: a workshop has two grade items with the same cmid (submission and assessment); live course
# 72242 on 2026-11-08 (redacted page in .local/agents/samples/live-2026-11-08/panda/)

_WORKSHOP = ('<table class="user-grade">'
             '<tr><th class="column-itemname" id="cat_7101_77">Kurs</th></tr>'
             '<tr class="cat_7101"><th class="column-itemname" id="row_8101_77"><span class="text-uppercase">'
             'Gegenseitige Beurteilung</span><a href="https://panda.uni-paderborn.de/mod/workshop/view.php?id=9900020">'
             '<span class="rowtitle">Final Paper (Einreichung)</span></a></th><td class="column-grade">40,00</td></tr>'
             '<tr class="cat_7101"><th class="column-itemname" id="row_8102_77"><span class="text-uppercase">'
             'Gegenseitige Beurteilung</span><a href="https://panda.uni-paderborn.de/mod/workshop/view.php?id=9900020">'
             '<span class="rowtitle">Final Paper (Beurteilung)</span></a></th><td class="column-grade">-</td></tr>'
             '</table>')


def test_two_grade_items_of_one_activity_are_both_read():
    rows = read_grade_rows(BeautifulSoup(_WORKSHOP, 'html.parser'), {9900020: 'workshop'})
    assert [(r.key, r.cmid, r.name, r.values['grade'] if r.kind == 'item' else None) for r in rows] == [
        ('category-7101', None, 'Kurs', None), ('item-8101', 9900020, 'Final Paper (Einreichung)', '40,00'),
        ('item-8102', 9900020, 'Final Paper (Beurteilung)', '-')]


def test_two_activities_in_one_name_cell_stay_unknown():
    soup = BeautifulSoup('<table class="user-grade"><tr><th class="column-itemname" id="row_8101_77">'
                         '<a href="https://panda.uni-paderborn.de/mod/workshop/view.php?id=9900020">A</a>'
                         '<a href="https://panda.uni-paderborn.de/mod/assign/view.php?id=9900021">B</a></th></tr></table>',
                         'html.parser')
    with pytest.raises(PandaError) as exc:
        read_grade_rows(soup, {9900020: 'workshop', 9900021: 'assign'})
    assert exc.value.error == ErrorCode.GRADE_UNKNOWN
