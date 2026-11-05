from bs4 import BeautifulSoup

from upb_sync.sources.panda.grades import read_grades


def test_lines_over_cmid_also_tests_without_test_fetch():
    soup = BeautifulSoup('<table class="user-grade"><tr><th class="column-itemname" id="row_501_77"><a href="https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900010">Test</a></th><td class="column-grade">15,0</td><td class="column-range">0–20</td><td class="column-feedback"><p>Gut</p></td></tr></table>', 'html.parser')
    b = read_grades(soup, {9900010:'quiz'})[9900010]
    assert b.values == {'grade':'15,0', 'range':'0–20'}
    assert '<p>Gut</p>' in b.feedback
    assert not b.ungraded


# Plan readability §6.5 (RD20): parser correction for the Moodle 4.5 user report

import pytest

from helpers.paths import FIXTURES

from upb_sync.sources.panda.grades import read_grade_rows
from upb_sync.sources.panda.pages import PandaError
from upb_sync_core.output.errors import ErrorCode

_REPORT = FIXTURES / "panda/html/grade_report.html"
_MODULES = {9900010: "quiz", 9900011: "quiz", 9900012: "assign"}


def _soup():
    return BeautifulSoup(_REPORT.read_text(), "html.parser")


def test_menu_text_stripped_from_grade_cells():
    grades = read_grades(_soup(), _MODULES)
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
