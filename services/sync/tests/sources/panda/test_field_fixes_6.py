"""Plan field-fixes-6 §1 (D572): PANDA sends names as HTML (Moodle `format_string()`, exactly one level), and the
sync kept them so: `Research &amp; Writing` in events, manifest, Markdown and calendar. Every PANDA name is plain
text now, decoded once where it enters the sync; folder names stay the same."""

import json
from pathlib import PurePosixPath

from helpers.panda_routes import HOST, PANDA, PandaScenario, page
from upb_sync_core.output.markdown import markdown
from upb_sync_core.run import exit_code
from upb_sync_core.storage import paths
from upb_sync_core.storage.state import load, save
from upb_sync.sources.panda import PandaSource
from upb_sync.sources.panda.announcements import read_forum
from upb_sync.sources.panda.course_list import read_courses
from upb_sync.sources.panda.structure import structure_of

from sources.panda.test_announcements import prepare
from sources.panda.test_run_panda import NOW, fresh_run

COURSE, ASSIGN = 980011, 9900023
# `core_courseformat_get_state` as PANDA sends it: cm `name` and section `title` through format_string()
STATE = {'course': {'id': str(COURSE), 'editmode': False, 'sectionlist': ['1']},
         'section': [{'id': '1', 'title': '00 Intro &amp; Intro Crypto', 'cmlist': ['9900001', '9900002', '9900003']}],
         'cm': [{'id': '9900001', 'module': 'quiz', 'name': 'Research &amp; Writing &lt;Teil 1&gt;', 'sectionid': '1'},
                {'id': '9900002', 'module': 'assign', 'name': 'Abgabe &amp; Test', 'sectionid': '1',
                 'uservisible': False},
                {'id': '9900003', 'module': 'page', 'name': 'Tags: &amp;lt;b&amp;gt;', 'sectionid': '1'}]}


class Timeline:
    """`core_course_get_enrolled_courses_by_timeline_classification`: shortname and fullname through format_string()."""

    def ajax(self, calls):
        ((_, args),) = calls
        courses = [] if args['offset'] else [{'id': COURSE, 'shortname': 'L.999.00003.WS2627 R&amp;W',
                                              'fullname': 'Research &amp; Writing', 'startdate': 0}]
        return [{'courses': courses, 'nextoffset': 50}]


def test_structure_names_are_plain_text():
    s = structure_of(json.dumps(STATE), COURSE)
    assert [t.title for t in s.topics] == ['00 Intro & Intro Crypto']
    assert [a.name for a in s.activities] == ['Research & Writing <Teil 1>', 'Tags: &lt;b&gt;']  # one level only
    assert [r.name for r in s.restricted] == ['Abgabe & Test']


def test_course_list_names_are_plain_text():
    (course,) = read_courses(Timeline()).courses
    assert (course.shortname, course.fullname) == ('L.999.00003.WS2627 R&W', 'Research & Writing')


def _ics(*events):
    """The PANDA export: format_string() names, `;` escaped per RFC 5545 (`&amp\\;`)."""
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0']
    for uid, summary, categories in events:
        lines += ['BEGIN:VEVENT', f'UID:{uid}@panda.uni-paderborn.de', f'SUMMARY:{summary}',
                  'DTSTART:20261123T110000Z', 'DTEND:20261123T110000Z', f'CATEGORIES:{categories}', 'END:VEVENT']
    return ('\r\n'.join([*lines, 'END:VCALENDAR']) + '\r\n').encode()


def scenario_with_html_names(r):
    """Course 980011 of the scenario with names as PANDA sends them, in the course list, `get_state` and the ICS."""
    scenario = PandaScenario(r, four=False)
    scenario.courses[COURSE].update(shortname='L.999.00003.WS2627 R&amp;W', fullname='Research &amp; Writing')
    state = scenario.statuses[COURSE]
    state['section'][0]['title'] = 'Abschnitt &amp; Mehr'
    for cm in state['cm']:
        cm['name'] = cm['name'].replace('Aktivität', 'Aktivität &amp;')
    r.server.route('GET', HOST, '/calendar/export_execute.php',
                   body=_ics(('9000101', r'Research &amp\; Writing beginnt', r'L.999.00003.WS2627 R&amp\;W')))
    return scenario


def test_run_writes_plain_names_and_keeps_folders(panda, net):
    """The highest level without network: events, manifest, events.md and instructions.md hold `&`, never `&amp;`;
    the folders are the ones the HTML names gave before (`safe_name` decodes itself)."""
    u, r = panda
    scenario_with_html_names(r)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    manifest = load(u.storage).manifest
    entry = manifest['courses'][str(COURSE)]
    assert (entry['shortname'], entry['fullname']) == ('L.999.00003.WS2627 R&W', 'Research & Writing')
    assert [s['title'] for s in manifest['sections'].values() if s['course'] == COURSE] == ['Abschnitt & Mehr']
    assert manifest['activities'][str(ASSIGN)]['name'] == 'Aktivität & 2'
    course = u.storage.root / entry['path']
    assert PurePosixPath(entry['path']).name == paths.course_name('Research &amp; Writing', 'x')
    section = next(s for s in manifest['sections'].values() if s['course'] == COURSE)
    assert PurePosixPath(section['path']).name.endswith(paths.safe_name('Abschnitt &amp; Mehr'))
    events = json.loads((course / 'events.json').read_text(encoding='utf-8'))['events']
    titles = {e['id']: e['title'] for e in events}
    assert titles['panda:event:9000101'] == 'Research & Writing beginnt'  # the ICS category found the course
    assert titles[f'panda:cm:{ASSIGN}:submission'] == 'Aktivität & 2'
    texts = {name: (course / name).read_text(encoding='utf-8') for name in ('events.md', 'instructions.md')}
    texts['activity'] = (u.storage.root / manifest['activities'][str(ASSIGN)]['path'] / 'instructions.md').read_text(
        encoding='utf-8')
    assert not any('&amp;' in text for text in texts.values())
    assert texts['events.md'].startswith('# Termine – Research & Writing\n')
    assert '| Research & Writing beginnt |' in texts['events.md'] and '| Aktivität & 2 |' in texts['events.md']
    assert texts['instructions.md'].startswith('# Research & Writing\n') and '\n## Abschnitt & Mehr\n' in texts[
        'instructions.md']
    assert texts['activity'].startswith('# Aktivität & 2\n')


def _html(text):
    """A name as PANDA sends it and as the code before D572 stored it."""
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def test_next_run_decodes_a_store_of_version_2_field_fixes_6(panda, net):
    """Plan field-fixes-6 §2 (D573) at the highest level: store and manifest as the code before the fix left them
    (version 2, HTML names, a kept event outside the ICS window). The next run writes the plain titles under the same
    IDs, without tombstones, and the plain manifest names; the run after it changes no byte."""
    u, r = panda
    scenario_with_html_names(r)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    root, state = u.storage.root, load(u.storage)
    course = root / state.manifest['courses'][str(COURSE)]['path']
    store = root / 'state' / 'events' / f'course-{COURSE}.json'
    events = json.loads(store.read_text(encoding='utf-8'))['events']
    kept = {'id': 'panda:event:9000150', 'source': 'panda', 'subsources': ['panda-ics'], 'type': 'other',
            'title': 'Alt & vergangen', 'time': {'kind': 'date', 'start': '2026-09-01', 'end': '2026-09-01'},
            'binding': True, 'attribution': 'open', 'fetched': '2026-09-01T10:00:00Z', 'course': COURSE}
    plain = {e['id']: e['title'] for e in (*events, kept)}
    payload = json.dumps({'version': 2, 'events': [{**e, 'title': _html(e['title'])} for e in (*events, kept)]},
                         ensure_ascii=False, indent=1, sort_keys=True).encode('utf-8')
    for path in (store, course / 'events.json'):
        path.write_bytes(payload)
    for kind, field in (('courses', 'fullname'), ('courses', 'shortname'), ('sections', 'title'),
                        ('activities', 'name')):
        for entry in state.manifest[kind].values():
            entry[field] = _html(entry[field])
    state.courses[str(COURSE)]['shortname'] = _html(state.courses[str(COURSE)]['shortname'])
    save(u.storage, state)
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0
    stored = json.loads(store.read_bytes())
    assert {e['id']: e['title'] for e in stored['events']} == plain and stored['version'] == 3
    assert store.read_bytes() == (course / 'events.json').read_bytes()
    assert not (root / 'state' / 'event-tombstones.json').exists()
    manifest = load(u.storage).manifest
    assert manifest['courses'][str(COURSE)]['fullname'] == 'Research & Writing'
    assert not any('&amp;' in json.dumps(manifest[kind], ensure_ascii=False)
                   for kind in ('courses', 'sections', 'activities'))

    def files():
        return {p: p.read_bytes() for base in ('data', 'state/events') for p in (root / base).rglob('*') if p.is_file()}
    before = files()
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0
    assert files() == before


def test_forum_subject_is_plain_text_field_fixes_6(panda, net):
    """Plan field-fixes-6 §3 (D574): the subject of a post comes through format_string() as well, and the sync escaped
    it once more (`&amp;amp;` in the HTML, `&amp;` in the Markdown). Title and heading hold the plain text now, `<` with
    a backslash in the heading (D572); the file name stays."""
    u, r = panda
    s = prepare(panda)
    link = f'<a href="{PANDA}/mod/forum/discuss.php?d=950001">T</a>'
    listing = page('forum', COURSE, 9900001, f'<table class="discussion-list"><tr><td>{link}</td></tr></table>')
    r.get('/mod/forum/view.php', listing.replace('class="course-', 'class="forumtype-news course-'))
    subject = 'Q&amp;A: Termine &amp; Fristen &lt;Pflicht&gt;'
    r.functions['mod_forum_get_discussion_posts'] = lambda a: {'courseid': COURSE, 'forumid': 940001, 'warnings': [],
        'posts': [{'id': 930001, 'discussionid': 950001, 'parentid': None, 'subject': subject,
                   'message': '<p>Nachricht</p>', 'timecreated': 1792576800, 'author': {'fullname': 'Person 01'}}]}
    (announcement,) = read_forum(s, COURSE, 9900001, u.storage.root / 'data/kurs').announcements
    assert announcement.title == 'Q&A: Termine & Fristen <Pflicht>'
    assert markdown(announcement.html, u.register).startswith('## Q&A: Termine & Fristen \\<Pflicht>\n')
    assert paths.safe_name(announcement.title) == paths.safe_name(subject)


def test_link_text_and_description_heading_follow_the_plain_name_field_fixes_6(panda, net):
    """Plan field-fixes-6 §1 (D572), consequences without own code: the link of a URL activity names it in plain text
    (before `[Slides &amp; Code]`), and a description heading equal to the name goes (B7), which the HTML name never
    matched."""
    u, r = panda
    scenario = scenario_with_html_names(r)
    state = scenario.statuses[COURSE]
    state['cm'].append({'id': '9900007', 'name': 'Slides &amp; Code &lt;neu&gt;', 'module': 'url',
                        'sectionid': state['section'][0]['id'], 'uservisible': True})
    state['section'][0]['cmlist'].append('9900007')
    box = '<div class="box generalbox"><h2>Aktivität &amp; 1</h2><p>Seitentext</p></div>'
    r.server.routes[('GET', HOST, '/mod/page/view.php')] = lambda request: r.html(page('page', COURSE, 9900001, box)) \
        if 'id=9900001' in request.path else scenario.activity(request)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    activities = load(u.storage).manifest['activities']
    text = {cmid: (u.storage.root / activities[str(cmid)]['path'] / 'instructions.md').read_text(encoding='utf-8')
            for cmid in (9900001, 9900007)}
    assert '[Slides & Code \\<neu>](https://example.org/ziel)' in text[9900007]
    assert text[9900001].startswith('# Aktivität & 1\n') and text[9900001].count('Aktivität & 1') == 1
    assert 'Seitentext' in text[9900001]


def test_restricted_name_is_masked_like_other_names_field_fixes_6_r1():
    """Review round 1 (FF6-R1): a restricted activity name goes through `markdown_text`, so that `<Pflicht>` and a
    literal `&lt;` stay visible in a renderer."""
    from upb_sync.sources.panda.writing import _restricted_line
    from bs4 import BeautifulSoup
    from upb_sync_core.secret.register import SecretRegister
    from types import SimpleNamespace
    u = SimpleNamespace(register=SecretRegister())
    line = _restricted_line(u, BeautifulSoup('', 'html.parser'), SimpleNamespace(id=1, name='<Pflicht> & &lt;b&gt;'))
    assert line == '- \\<Pflicht> & \\&lt;b\\&gt; (gesperrt)'

