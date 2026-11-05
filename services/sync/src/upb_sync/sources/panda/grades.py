"""Read P13 rows; missing grades never justify removing old exports.

Plan readability §6.5: action menus are removed before a cell is read; every named row (categories,
items with and without activity, totals) carries its item ID from the `id` of the name cell. The
user ID in that `id` is never kept.
"""

import copy
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.panda.pages import PandaError

COLUMNS = ('grade', 'range', 'percentage', 'lettergrade', 'rank', 'weight', 'contributiontocoursetotal')
_ROW_ID = re.compile(r"(row|cat)_([0-9]+)_[0-9]+")
_CATEGORY_CLASS = re.compile(r"cat_([0-9]+)")


@dataclass(frozen=True)
class Grade:
    cmid: int
    values: dict[str, str]
    feedback: str
    ungraded: bool


@dataclass(frozen=True)
class GradeRow:
    key: str  # item-<gradeitemid> or category-<categoryid>
    kind: str  # item, category
    parent: str | None
    position: int
    type: str | None
    name: str
    cmid: int | None
    values: dict[str, str]
    feedback: str
    ungraded: bool


def _text(cell) -> str:
    cell = copy.copy(cell)
    for menu in cell.select(".action-menu"):
        menu.decompose()
    return cell.get_text(" ", strip=True)


def _cmid(cell, module):
    cmids = set()
    for link in cell.select('a[href]'):
        url = urlsplit(link["href"])
        match = re.fullmatch(r"/mod/([a-z_]+)/view\.php", url.path)
        ids = parse_qs(url.query).get("id", [])
        if url.hostname == "panda.uni-paderborn.de" and match and len(ids) == 1 and ids[0].isdigit():
            cmid = int(ids[0])
            if module.get(cmid) == match[1]:
                cmids.add(cmid)
    if len(cmids) > 1:
        raise PandaError(ErrorCode.GRADE_UNKNOWN)
    return cmids.pop() if cmids else None


def read_grade_rows(soup, module):
    table = soup.select_one("table.user-grade")
    if table is None:
        raise PandaError(ErrorCode.GRADE_UNKNOWN)
    result, cmids = [], set()
    for row in table.select("tr"):
        name_cell = row.select_one('.column-itemname')
        if name_cell is None or name_cell.name == 'th' and 'header' in name_cell.get('class', []):
            continue
        match = _ROW_ID.fullmatch(name_cell.get('id', ''))
        if match is None:
            raise PandaError(ErrorCode.GRADE_UNKNOWN)
        kind = 'category' if match[1] == 'cat' else 'item'
        own = match[2] if kind == 'category' else None
        categories = [m[1] for c in row.get('class', []) if (m := _CATEGORY_CLASS.fullmatch(c)) and m[1] != own]
        title = name_cell.select_one('.rowtitle')
        label = name_cell.select_one('.text-uppercase')
        cmid = _cmid(name_cell, module)
        if cmid is not None:
            if cmid in cmids:
                raise PandaError(ErrorCode.GRADE_UNKNOWN)
            cmids.add(cmid)
        values = {name: _text(cell) for name in COLUMNS if (cell := row.select_one('.column-'+name)) is not None}
        feedback = row.select_one('.column-feedback')
        grade = row.select_one('.column-grade')
        ungraded = values.get('grade') == '-' and grade is not None and not grade.select('.dimmed_text, .hidden') and \
            not set(grade.get('class', [])) & {'dimmed_text', 'hidden', 'gradingerror'}
        result.append(GradeRow(
            f'{kind}-{match[2]}', kind, f'category-{categories[-1]}' if categories else None, len(result) + 1,
            label.get_text(' ', strip=True) if label else None, _text(title if title is not None else name_cell), cmid,
            values, feedback.decode_contents() if feedback else "", ungraded))
    return tuple(result)


def read_grades(soup, module):
    """Rows with an activity, by cmid (role proof A1 and the activity output)."""
    return {r.cmid: Grade(r.cmid, r.values, r.feedback, r.ungraded)
            for r in read_grade_rows(soup, module) if r.cmid is not None}
