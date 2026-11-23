"""Plan field-fixes-6 §1 (D572): PANDA sends names as HTML (Moodle `format_string()`, exactly one level of `&amp;`,
`&lt;`, `&gt;`); `plain_text` is the text the browser shows."""

import pytest

from upb_sync_core.moodle_text import plain_text
from upb_sync_core.storage import paths


@pytest.mark.parametrize('html, text', [
    ('Research &amp; Writing Skills beginnt', 'Research & Writing Skills beginnt'),
    ('Q&amp;A Forum &lt;Pflicht&gt;', 'Q&A Forum <Pflicht>'),
    ('Tags: &amp;lt;b&amp;gt;', 'Tags: &lt;b&gt;'),  # one level only: a written `&lt;` stays as the browser shows it
    ('AT&amp;amp;T', 'AT&amp;T'),
    ('A&nbsp;B', 'A\xa0B'),
    ('Ohne Zeichen', 'Ohne Zeichen'),
])
def test_one_level_field_fixes_6(html, text):
    assert plain_text(html) == text


@pytest.mark.parametrize('html', ['&nbsp;', ' &#32; ', '&#9;'])
def test_name_of_whitespace_only_stays_field_fixes_6(html):
    """The event model needs a visible text: a name that would decode to whitespace only keeps its text."""
    assert plain_text(html) == html


@pytest.mark.parametrize('name', ['Research &amp; Writing', '00 Intro &amp; Intro Crypto', 'Q&amp;A &lt;X&gt;: Teil 1',
                                  'Tags: &amp;lt;b&amp;gt;', 'A&nbsp;B', 'L.999.00001.WS2627 R&amp;W', '&nbsp;'])
def test_folder_names_stay_the_same_field_fixes_6(name):
    """Folder names come from `safe_name` and `course_name`, which decode references themselves: no folder moves."""
    assert paths.safe_name(plain_text(name)) == paths.safe_name(name)
    assert paths.course_name(plain_text(name), 'K') == paths.course_name(name, 'K')
