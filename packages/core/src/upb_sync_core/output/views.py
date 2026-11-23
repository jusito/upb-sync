"""Readable Markdown files (plan readability §6, D86, D89): German labels, nothing that changes on every run.

Generated files have a frame (title, kind, PANDA link) and are written only with at least one content part;
the frame alone counts as empty.
"""

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

from upb_sync_core.events.model import Date, TimePoint, Unknown

MODULES = {'resource': 'Datei', 'folder': 'Ordner', 'page': 'Textseite', 'url': 'Link', 'vimp': 'Video',
           'assign': 'Aufgabe', 'quiz': 'Test', 'forum': 'Forum', 'workshop': 'Gegenseitige Beurteilung',
           # plan moodle-coverage §5.3 (D244): the other modules of Moodle 4.5 and the ones seen on PANDA
           'book': 'Buch', 'wiki': 'Wiki', 'h5pactivity': 'H5P', 'glossary': 'Glossar', 'lesson': 'Lektion',
           'lti': 'Externes Tool', 'scorm': 'SCORM-Paket', 'data': 'Datenbank', 'choice': 'Abstimmung',
           'feedback': 'Feedback', 'chat': 'Chat', 'imscp': 'IMS-Inhalt', 'bigbluebuttonbn': 'BigBlueButton',
           'survey': 'Umfrage', 'label': 'Textfeld', 'subsection': 'Unterabschnitt', 'zoom': 'Zoom',
           'grouptool': 'Gruppenverwaltung'}
EVENT_TYPES = {'submission': 'Fällig', 'opens': 'Geöffnet', 'closes': 'Schließt', 'cutoff': 'Letzte Abgabemöglichkeit',
               'start': 'Beginn', 'exam': 'Prüfung', 'course-event': 'Veranstaltung', 'registration': 'Anmeldung',
               'deregistration': 'Abmeldung', 'lecture-period': 'Vorlesungszeit', 'semester': 'Semester',
               'other': 'Termin', 'grading-opens': 'Beurteilung ab', 'grading-closes': 'Beurteilung bis',
               'lecture-free': 'Vorlesungsfrei'}
STATUS_ROWS = ('Abgabestatus', 'Bewertungsstatus', 'Submission status', 'Grading status')
OPEN = 'In PANDA öffnen'
NOT_SHOWN = 'Nicht mehr in PANDA angezeigt'
_WEEKDAYS = ('Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So')
_REFERENCE = re.compile(r'&(?=(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});)')
_BACKSLASH = re.compile(r'\\(?=[!-/:-@\[-`{-~])')
_HEADING = re.compile(r'#{1,6}(\s.*)?')
_REMOVE = ('.activity-information', '.completion-info', '.automatic-completion-conditions', '.activity-dates',
           '[data-region="activity-information"]', '[data-region="activity-dates"]',
           '.foldertree', '.navitem')  # file tree and buttons of a folder on the course page (moodle-coverage D236)


def is_empty(text: str) -> bool:
    """Empty after removing whitespace lines and ATX headings (§6.1)."""
    return all(not line.strip() or _HEADING.fullmatch(line.strip()) for line in text.splitlines())


def markdown_text(text) -> str:
    """A plain name in a heading or table cell (plan field-fixes-6 §1, D572): `<` gets a backslash, so that a
    renderer shows it instead of taking it for HTML, as it showed the `&lt;` of the HTML name before. A literal
    character reference (`&lt;`, `&#60;`) gets a backslash before `&`, so that it is not decoded a second time
    (FF6-R2); a plain `&` stays. A backslash before ASCII punctuation is doubled first, so that it does not cancel
    one of ours (FF6-R2 rest); other backslashes stay."""
    text = _BACKSLASH.sub(r'\\\\', str(text))
    return _REFERENCE.sub(r'\\&', text).replace('<', '\\<')


def clean_description(html: str, name: str) -> str:
    """Remove completion and date blocks and screen reader text of the activity header (B7) and a heading
    equal to the activity name, before the Markdown conversion."""
    soup = BeautifulSoup(html, 'html.parser')
    for node in soup.select(', '.join(_REMOVE)):
        node.decompose()
    for node in soup.select('.activity-header .sr-only'):
        node.decompose()
    for node in soup.select('h1, h2, h3, h4, h5, h6'):
        if node.get_text(' ', strip=True) == name.strip():
            node.decompose()
    return str(soup)


def _date(d) -> str:
    return d.strftime('%d.%m.%Y')


def when(time) -> str:
    if isinstance(time, Unknown):
        return time.raw_text
    if isinstance(time, Date):
        return _date(time.start) if time.finish == time.start else f'{_date(time.start)}–{_date(time.finish)}'
    start = f'{_WEEKDAYS[time.start.weekday()]}, {_date(time.start)}, {time.start:%H:%M}'
    if time.finish is None or time.finish == time.start:
        return start
    if time.finish.date() == time.start.date():
        return f'{start}–{time.finish:%H:%M}'
    return f'{start} – {_WEEKDAYS[time.finish.weekday()]}, {_date(time.finish)}, {time.finish:%H:%M}'


def notes(event) -> str:
    found = []
    if isinstance(event.time, TimePoint) and event.time.ambiguous:
        found.append('Uhrzeit mehrdeutig')
    if 'cutoff-date-unclear' in event.caveats:
        found.append('Stichtag unklar')
    if not event.binding:
        found.append('unverbindlich')
    return f' ({", ".join(found)})' if found else ''


def _join(head: str, parts: list[str]) -> str | None:
    """Head plus content parts; None without any content part (§6.1)."""
    parts = [p.strip() for p in parts if p and not is_empty(p)]
    if not parts:
        return None
    return head.strip() + '\n\n' + '\n\n'.join(parts) + '\n'


def note(module) -> str:
    """The note of an activity that the run does not mirror (plan moodle-coverage §5.3, D244)."""
    return f'{MODULES.get(module, module)}: nicht gespiegelt (nur in PANDA).'


def _grade_text(values) -> str:
    extra = [f'Bereich {values["range"]}' if values.get('range') else '',
             values.get('percentage') if values.get('percentage') not in (None, '', '-') else '']
    extra = ', '.join(x for x in extra if x)
    return values['grade'] + (f' ({extra})' if extra else '')


def activity_instructions(name, module, url, events, grades, status, description, note=None) -> str | None:
    """`instructions.md` of an activity (§6.2); `grades` are its manifest grade items in table order (a workshop has
    two, plan field-fixes-2 §3), `description` Markdown; `note` the section „Hinweis“ before the description."""
    head = f'# {markdown_text(name)}\n\n{MODULES.get(module, module)} · [{OPEN}]({url})'
    parts = []
    if events:
        parts.append('## Fristen\n\n' + '\n'.join(
            f'- {EVENT_TYPES.get(str(e.type), "Termin")}: {when(e.time)}{notes(e)}' for e in events))
    graded = [g for g in grades if g.get('values', {}).get('grade') not in (None, '', '-')]
    if len(graded) == 1:
        parts.append('## Bewertung\n\n' + _grade_text(graded[0]['values']))
    elif graded:
        parts.append('## Bewertung\n\n' + '\n'.join(f'- {g["name"]}: {_grade_text(g["values"])}' for g in graded))
    rows = [f'- {k}: {v}' for k, v in (status or {}).items() if k in STATUS_ROWS] if module == 'assign' else []
    if rows:
        parts.append('## Abgabe\n\n' + '\n'.join(rows))
    if note:
        parts.append('## Hinweis\n\n' + note)
    if description and not is_empty(description):
        parts.append('## Beschreibung\n\n' + description.strip())
    return _join(head, parts)


def course_instructions(fullname, url, sections) -> str | None:
    """`instructions.md` of a course (§6.3); `sections`: (depth 0 or 1, title, Markdown parts) in course order."""
    parts = []
    for depth, title, texts in sections:
        texts = [t.strip() for t in texts if t and not is_empty(t)]
        if texts:
            parts.append('#' * (2 + depth) + f' {markdown_text(title)}\n\n' + '\n\n'.join(texts))
    return _join(f'# {markdown_text(fullname)}\n\n[{OPEN}]({url})', parts)


def _cell(text) -> str:
    return markdown_text(text).replace('\n', ' ').replace('|', '\\|').strip()


def events_md(fullname, events, activity_names) -> str | None:
    """`events.md` of a course (§6.4): one line per event in the order of events.json, no links."""
    if not events:
        return None
    lines = ['| Wann | Was | Art | Aktivität |', '|---|---|---|---|']
    for e in events:
        lines.append(f'| {_cell(when(e.time) + notes(e))} | {_cell(e.title)} | '
                     f'{_cell(EVENT_TYPES.get(str(e.type), "Termin"))} | {_cell(activity_names.get(e.activity, ""))} |')
    return f'# Termine – {markdown_text(fullname)}\n\n' + '\n'.join(lines) + '\n'


def general_events_md(semester, events) -> str | None:
    """`events.md` of `general/` (D91): like §6.4, without the activity column (no activity there)."""
    if not events:
        return None
    lines = ['| Wann | Was | Art |', '|---|---|---|']
    for e in events:
        lines.append(f'| {_cell(when(e.time) + notes(e))} | {_cell(e.title)} | '
                     f'{_cell(EVENT_TYPES.get(str(e.type), "Termin"))} |')
    return f'# Termine – Allgemein {semester}\n\n' + '\n'.join(lines) + '\n'


def _grade_row(item, url) -> str:
    values = item.get('values', {})
    show = lambda v: '–' if v == '-' else _cell(v or '')
    if item['kind'] == 'category':
        return f'| **{_cell(item["name"])}** | Kategorie | | | |'
    name = f'[{_cell(item["name"])}]({url})' if url else _cell(item['name'])
    return (f'| {name} | {_cell(item.get("type", ""))} | {show(values.get("grade"))} | {show(values.get("range"))} | '
            f'{show(values.get("percentage"))} |')


def _grade_table(rows, links) -> str:
    return '\n'.join(['| Bewertungsaspekt | Art | Bewertung | Bereich | Prozentsatz |', '|---|---|---|---|---|',
                      *(_grade_row(item, links.get(item.get('cmid'))) for _, item in rows)])


def _feedback(rows) -> list[str]:
    return [f'### {item["name"]}\n\n{item["feedback"].strip()}' for _, item in rows if item.get('feedback')]


def grades_md(fullname, shown, hidden, links) -> str | None:
    """`grades.md` of a course (§6.5) from the manifest: rows shown by P13 in table order, then the stored rows
    P13 no longer shows. `links`: cmid → canonical activity URL. Content part is every item row."""
    if not any(item['kind'] == 'item' for _, item in [*shown, *hidden]):
        return None
    parts = [f'# Bewertungen – {markdown_text(fullname)}']
    if shown:
        parts.append(_grade_table(shown, links))
        feedback = _feedback(shown)
        if feedback:
            parts.append('## Feedback\n\n' + '\n\n'.join(feedback))
    if hidden:
        parts.append(f'## {NOT_SHOWN}\n\n' + _grade_table(hidden, links))
        parts.extend(_feedback(hidden))
    return '\n\n'.join(parts) + '\n'


def sort_hidden(items) -> list:
    return sorted(items, key=lambda e: (e[1].get('position', 0), e[0]))



@dataclass(frozen=True)
class ReviewQuestion:
    """One question of a quiz review, every part already Markdown (§4.2 plan quiz-submissions)."""
    number: str  # empty: a text without a number (`description`), shown as „Information“
    state: str
    grade: str
    text: str
    answer: str
    feedback: str
    right_answer: str
    comment: str = ''  # manual comment of the teacher (code review round 1, F1)


def review_md(name, url, number, summary, questions) -> str:
    """`review-<k>.md` of a quiz attempt (D143): summary rows, then per question text, answer, feedback, the
    right answer and the teacher's comment, as far as the review page shows them."""
    parts = [f'# {markdown_text(name)} – Versuch {number}', f'{MODULES["quiz"]} · [{OPEN}]({url})']
    if summary:
        parts.append('## Zusammenfassung\n\n' + '\n'.join(f'- {label}: {value}' for label, value in summary))
    for q in questions:
        head = ' · '.join(x for x in (f'Frage {q.number}', q.state, q.grade) if x) if q.number else 'Information'
        body = [f'## {head}']
        if q.text:
            body.append(q.text)
        for label, value in (('Antwort', q.answer), ('Feedback', q.feedback), ('Richtige Antwort', q.right_answer),
                             ('Kommentar', q.comment)):
            if value and not is_empty(value):
                body.append(f'**{label}:**\n\n{value}')
        parts.append('\n\n'.join(body))
    return '\n\n'.join(parts) + '\n'


def online_text_md(name, text) -> str | None:
    """`my-submission/online-text.md` (plan quiz-submissions §5.1): the own online text, `text` Markdown."""
    return _join(f'# Online-Text – {markdown_text(name)}', [text])
