"""Readable files (plan readability §6; RD16, RD17, RD18, RD19, RD21)."""

from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from upb_sync_core.events.model import (Attribution, Caveat, Date, Event, EventType, Source, Subsource,
                                        TimePoint, Unknown)
from upb_sync_core.events.times import BERLIN
from upb_sync_core.output import views
from upb_sync_core.output.markdown import markdown
from upb_sync_core.secret.register import SecretRegister

URL = 'https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001'


def event(type=EventType.SUBMISSION, time=None, **kw):
    time = time or TimePoint(datetime(2026, 11, 10, 23, 59, tzinfo=BERLIN))
    return Event(f'panda:cm:9900001:{type}', Source.PANDA, frozenset({Subsource.PANDA_HTML}), type, 'Exercise 01 ist fällig',
                 time, True, Attribution.SAFE, datetime(2026, 10, 27, tzinfo=UTC), course=980011, activity=9900001, **kw)


@pytest.mark.parametrize('text, empty', [
    ('', True), ('  \n\n', True), ('# Titel\n', True), ('# A\n\n## B\n### C\n', True), ('# A\n\nText\n', False),
    ('#hashtag\n', False)])
def test_empty_rule(text, empty):
    assert views.is_empty(text) == empty


def test_activity_instructions_parts_and_frame():
    text = views.activity_instructions(
        'Exercise 01', 'assign', URL,
        [event(EventType.OPENS, TimePoint(datetime(2026, 11, 3, 10, 0, tzinfo=BERLIN))), event()],
        [{'values': {'grade': '8,50', 'range': '0–10', 'percentage': '85,00 %'}}],
        {'Abgabestatus': 'Keine Abgabe', 'Verbleibende Zeit': '3 Tage', 'Grading status': 'Nicht bewertet'},
        'Aufgabentext')
    assert text == ('# Exercise 01\n\nAufgabe · [In PANDA öffnen](' + URL + ')\n\n'
                    '## Fristen\n\n- Geöffnet: Di, 03.11.2026, 10:00\n- Fällig: Di, 10.11.2026, 23:59\n\n'
                    '## Bewertung\n\n8,50 (Bereich 0–10, 85,00 %)\n\n'
                    '## Abgabe\n\n- Abgabestatus: Keine Abgabe\n- Grading status: Nicht bewertet\n\n'
                    '## Beschreibung\n\nAufgabentext\n')
    assert views.activity_instructions('Datei', 'resource', URL, [], [], None, '') is None
    assert views.activity_instructions('Q', 'quiz', URL, [], [{'values': {'grade': '-'}}], None, '\n') is None


def test_time_forms_and_notes():
    assert views.when(Date(date(2026, 11, 10), date(2026, 11, 10))) == '10.11.2026'
    assert views.when(Date(date(2026, 11, 10), date(2026, 11, 14))) == '10.11.2026–14.11.2026'
    assert views.when(Unknown('Mitte November')) == 'Mitte November'
    t = event(EventType.CUTOFF, TimePoint(datetime(2026, 10, 25, 2, 30, tzinfo=BERLIN), ambiguous=True),
              caveats=frozenset({Caveat.CUTOFF_DATE_UNCLEAR}))
    assert views.notes(t) == ' (Uhrzeit mehrdeutig, Stichtag unklar)'
    rule = replace(event(), id='rules:WS2026-27:x', source=Source.RULES, subsources=frozenset({Subsource.RULES}),
                   binding=False, course=None, activity=None)
    assert views.notes(rule) == ' (unverbindlich)'


def test_vimp_description_without_completion_and_dates():
    """RD17: the ViMP page keeps its description, no completion conditions or header dates."""
    html = ('<div class="activity-header"><span class="sr-only">Abschlussbedingungen</span>'
            '<div data-region="activity-information" class="activity-information"><div class="completion-info">'
            'Abschlussbedingungen: Ansehen</div></div><div class="activity-dates"><div><strong>Geöffnet:</strong>'
            ' Montag</div></div><div class="activity-description" id="intro"><h2>Video 1</h2><p>Die Aufzeichnung.</p>'
            '</div></div><iframe src="https://videos.uni-paderborn.de/media/embed?key=k"></iframe>')
    text = markdown(views.clean_description(html, 'Video 1'), SecretRegister())
    assert text.strip() == 'Die Aufzeichnung.'


def test_course_instructions_sections_and_labels():
    """RD18: course name, link, section texts and labels in order; subsections ###; empty sections left out."""
    text = views.course_instructions('Kurs', 'https://panda.uni-paderborn.de/course/view.php?id=980011', [
        (0, 'Allgemeines', ['Willkommen', 'Labeltext']), (0, 'Leer', ['', '\n']), (1, 'Teil A', ['Unterabschnitt'])])
    assert text == ('# Kurs\n\n[In PANDA öffnen](https://panda.uni-paderborn.de/course/view.php?id=980011)\n\n'
                    '## Allgemeines\n\nWillkommen\n\nLabeltext\n\n### Teil A\n\nUnterabschnitt\n')
    assert views.course_instructions('Kurs', 'u', [(0, 'Leer', [])]) is None


def test_events_md_rows_and_escape():
    """RD21: one row per event in order; time forms; `|` masked; no events → no file."""
    rows = [event(), replace(event(EventType.OTHER, Unknown('später')), id='panda:event:1', title='A | B',
                             activity=None),
            replace(event(EventType.LECTURE_PERIOD, Date(date(2026, 10, 12), date(2027, 2, 5))), id='panda:event:2',
                    activity=None)]
    text = views.events_md('Kurs', rows, {9900001: 'Exercise 01'})
    assert text.splitlines() == [
        '# Termine – Kurs', '', '| Wann | Was | Art | Aktivität |', '|---|---|---|---|',
        '| Di, 10.11.2026, 23:59 | Exercise 01 ist fällig | Fällig | Exercise 01 |',
        '| später | A \\| B | Termin |  |', '| 12.10.2026–05.02.2027 | Exercise 01 ist fällig | Vorlesungszeit |  |']
    assert views.events_md('Kurs', [], {}) is None
    assert 'http' not in text


def test_grades_md_tables_feedback_and_not_shown():
    """RD19: table order with kind; categories bold; feedback section; rows P13 no longer shows."""
    shown = [('category-1', {'kind': 'category', 'name': 'Exercises', 'position': 1, 'values': {}}),
             ('item-2', {'kind': 'item', 'name': 'Exercise 01', 'type': 'Test', 'cmid': 9900010, 'position': 2,
                         'values': {'grade': '8,50', 'range': '0–10', 'percentage': '85,00 %'}, 'feedback': 'Gut'}),
             ('item-3', {'kind': 'item', 'name': 'Exercises gesamt', 'type': 'Gesamtergebnis', 'position': 3,
                         'values': {'grade': '-', 'range': '0–100', 'percentage': '-'}})]
    hidden = [('item-9', {'kind': 'item', 'name': 'CTF', 'type': 'Manueller Aspekt', 'position': 5,
                          'values': {'grade': '4,00'}, 'feedback': 'Alt'})]
    text = views.grades_md('Kurs', shown, hidden, {9900010: 'https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900010'})
    assert text == (
        '# Bewertungen – Kurs\n\n'
        '| Bewertungsaspekt | Art | Bewertung | Bereich | Prozentsatz |\n|---|---|---|---|---|\n'
        '| **Exercises** | Kategorie | | | |\n'
        '| [Exercise 01](https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900010) | Test | 8,50 | 0–10 | 85,00 % |\n'
        '| Exercises gesamt | Gesamtergebnis | – | 0–100 | – |\n\n'
        '## Feedback\n\n### Exercise 01\n\nGut\n\n'
        '## Nicht mehr in PANDA angezeigt\n\n'
        '| Bewertungsaspekt | Art | Bewertung | Bereich | Prozentsatz |\n|---|---|---|---|---|\n'
        '| CTF | Manueller Aspekt | 4,00 |  |  |\n\n### CTF\n\nAlt\n')
    assert views.grades_md('Kurs', shown[:1], [], {}) is None
    assert views.grades_md('Kurs', [], [], {}) is None
    assert 'Aktionen' not in text and 'Bewertungsanalyse' not in text


def test_removed_links_lines_and_labels():
    """RD16: a line of only "[Link entfernt]" (also as list item) disappears; a removed link keeps its label."""
    html = ('<p><a href="https://paul.uni-paderborn.de/x">PAUL-Anmeldung</a> öffnen</p><p>https://paul.uni-paderborn.de/y</p>'
            '<ul><li><a href="https://videos.uni-paderborn.de/v"></a></li><li>bleibt</li></ul>'
            '<iframe src="https://videos.uni-paderborn.de/media/embed?key=k"></iframe>')
    text = markdown(html, SecretRegister())
    assert 'PAUL-Anmeldung öffnen' in text and '[Link entfernt]' not in text
    assert '- bleibt' in text and '- \n' not in text and text.count('\n- ') <= 1


def test_general_events_md_like_course_without_activity():
    """D91: events.md of general/ like §6.4, title with the semester, no activity column; no events → no file."""
    fetched = datetime(2026, 10, 27, tzinfo=UTC)
    rows = [Event('uni-web:WS2026-27:lecture-period', Source.UNI_WEB, frozenset({Subsource.UNI_WEB}),
                  EventType.LECTURE_PERIOD, 'Vorlesungszeit | WS', Date(date(2026, 10, 12), date(2027, 2, 5)), True,
                  Attribution.OPEN, fetched),
            Event('rules:WS2026-27:lv-phase-1', Source.RULES, frozenset({Subsource.RULES}), EventType.REGISTRATION,
                  'Anmeldung', TimePoint(datetime(2026, 11, 10, 23, 59, tzinfo=BERLIN)), False, Attribution.OPEN,
                  fetched, scope='general')]
    text = views.general_events_md('WS2026-27', rows)
    assert text.splitlines() == [
        '# Termine – Allgemein WS2026-27', '', '| Wann | Was | Art |', '|---|---|---|',
        '| 12.10.2026–05.02.2027 | Vorlesungszeit \\| WS | Vorlesungszeit |',
        '| Di, 10.11.2026, 23:59 (unverbindlich) | Anmeldung | Anmeldung |']
    assert views.general_events_md('WS2026-27', []) is None


def test_folder_on_the_course_page_without_tree_and_buttons_mc8():
    """Plan moodle-coverage §5.2 (D236): the description of a folder shown on the course page has neither the file
    tree nor the download button."""
    html = ('<div class="activity-altcontent"><p>Unterlagen zur Woche.</p><div class="singlebutton navitem">'
            '<form action="https://panda.uni-paderborn.de/mod/folder/download_folder.php"><button>Herunterladen</button>'
            '</form></div><div class="box generalbox foldertree"><ul><li><a href="https://panda.uni-paderborn.de/'
            'pluginfile.php/9600404/mod_folder/content/0/blatt1.pdf">blatt1.pdf</a></li></ul></div></div>')
    text = markdown(views.clean_description(html, 'Material'), SecretRegister())
    assert text == 'Unterlagen zur Woche.\n'


def test_note_of_an_activity_that_is_not_mirrored_mc17():
    """Plan moodle-coverage §5.3 (D244): section „Hinweis“ before the description; German module names."""
    text = views.activity_instructions('Begriffe', 'wiki', URL.replace('assign', 'wiki'), [], [], None,
                                       'Ein Wiki für alle.', note=views.note('wiki'))
    assert text == ('# Begriffe\n\nWiki · [In PANDA öffnen](https://panda.uni-paderborn.de/mod/wiki/view.php?id=9900001)'
                    '\n\n## Hinweis\n\nWiki: nicht gespiegelt (nur in PANDA).\n\n## Beschreibung\n\nEin Wiki für alle.\n')
    assert views.note('forum') == 'Forum: nicht gespiegelt (nur in PANDA).'
    assert views.note('h5pactivity') == 'H5P: nicht gespiegelt (nur in PANDA).'
    assert views.note('foo_bar') == 'foo_bar: nicht gespiegelt (nur in PANDA).'
    assert views.activity_instructions('Ohne', 'lti', URL, [], [], None, '', note=views.note('lti')).endswith(
        '## Hinweis\n\nExternes Tool: nicht gespiegelt (nur in PANDA).\n')


def test_names_in_cells_and_headings_stay_visible_field_fixes_6():
    """Plan field-fixes-6 §1 (D572): names are plain text now; `<` in a cell or a heading gets a backslash, so that a
    Markdown renderer shows it as before (then `&lt;`) instead of taking it for HTML. `&` stays as it is."""
    row = replace(event(), title='Q&A <Pflicht> | Teil 1')
    text = views.events_md('Kurs <K> & Co', [row], {9900001: 'Übung <1> & 2'})
    assert text.splitlines()[0] == '# Termine – Kurs \\<K> & Co'
    assert text.splitlines()[-1] == '| Di, 10.11.2026, 23:59 | Q&A \\<Pflicht> \\| Teil 1 | Fällig | Übung \\<1> & 2 |'
    assert views.general_events_md('WS2026-27', [row]).splitlines()[-1] == \
        '| Di, 10.11.2026, 23:59 | Q&A \\<Pflicht> \\| Teil 1 | Fällig |'
    course = views.course_instructions('Kurs <K>', 'u', [(0, 'Teil <A>', ['Text']), (1, 'Teil <B>', ['Text'])])
    assert course.splitlines()[0] == '# Kurs \\<K>' and '\n## Teil \\<A>\n' in course and '\n### Teil \\<B>\n' in course
    assert views.activity_instructions('Übung <1> & 2', 'assign', URL, [event()], [], None, '').startswith(
        '# Übung \\<1> & 2\n')
    item = ('item-2', {'kind': 'item', 'name': 'Exercise 01', 'type': 'Test', 'position': 2, 'values': {'grade': '1'}})
    assert views.grades_md('Kurs <K>', [item], [], {}).startswith('# Bewertungen – Kurs \\<K>\n')
    assert views.online_text_md('Übung <1>', 'Text').startswith('# Online-Text – Übung \\<1>\n')
    assert views.review_md('Test <1>', URL, 1, [], []).startswith('# Test \\<1> – Versuch 1\n')


def test_heading_equal_to_the_name_is_removed_field_fixes_6():
    """Plan field-fixes-6 §1: with the plain name the heading of the description equal to it goes (B7), also with `&`;
    before the fix the HTML name (`Q&amp;A`) never matched the heading text."""
    html = '<div class="activity-description"><h2>Q&amp;A Forum</h2><p>Fragen hier.</p></div>'
    assert markdown(views.clean_description(html, 'Q&A Forum'), SecretRegister()) == 'Fragen hier.\n'


def test_markdown_text_keeps_literal_character_references_field_fixes_6():
    """Plan field-fixes-6 review round 1 (FF6-R2): a plain name `Tags: &lt;b&gt;` (PANDA sent `&amp;lt;b&amp;gt;`) would
    be decoded a second time by a renderer; `\\&` keeps the text literal (CommonMark). Plain `&` stays readable."""
    assert views.markdown_text('Tags: &lt;b&gt; &#60; &#x3C; &copy;') == 'Tags: \\&lt;b\\&gt; \\&#60; \\&#x3C; \\&copy;'
    assert views.markdown_text('A & B &amp C & D;') == 'A & B &amp C & D;'
    assert views.course_instructions('Tags: &lt;b&gt;', 'u', [(0, 'T', ['Text'])]).splitlines()[0] == '# Tags: \\&lt;b\\&gt;'


def test_markdown_text_escapes_backslash_before_punctuation_field_fixes_6():
    """Plan field-fixes-6 review round 2 (FF6-R2 rest): `\\&lt;b&gt;` must not turn into `\\\\&lt;b\\&gt;`, where two
    backslashes cancel each other and the reference is decoded again (CommonMark). A backslash before ASCII
    punctuation is doubled; other backslashes and plain text stay."""
    assert views.markdown_text('\\&lt;b&gt;') == '\\\\\\&lt;b\\&gt;'
    assert views.markdown_text('\\<b>') == '\\\\\\<b>'
    assert views.markdown_text('C:\\Users\\neu Q\\*') == 'C:\\Users\\neu Q\\\\*'
    assert views.markdown_text('Pfad \\x') == 'Pfad \\x'
