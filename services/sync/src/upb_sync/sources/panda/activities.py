"""Read activity pages and pass proven media links to E; no downloads."""

import hashlib
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from upb_sync_core.media.file_class import AUDIO_EXTENSIONS, extension
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.secret.register import SecretTooShort
from upb_sync.media.job import Kind, MediaLink
from upb_sync_core.net.client import DestinationReadOnly
from upb_sync_core.net.context import Origin, video_id
from upb_sync_core.net.rules import p7_component_allowed
from upb_sync.sources.panda.pages import PandaError, SecretUnmemorable, date_lines, read
from upb_sync.sources.panda.skips import ELEMENT_ERRORS
from upb_sync.sources.panda.session import HTML_LIMIT, PANDA
from upb_sync_core.events.panda import Page

MY_SUBMISSION = 'my-submission'
# Plan quiz-submissions §5.1 (D144): the own submission only from the plugin fields of the status table; the
# summary and the hidden full view of the same plugin are on the page. Attachments and comments carry the same
# file class and are never part of it.
_OWN_FILES = '[class*="summary_assignsubmission_file_"], [class*="full_assignsubmission_file_"]'
_ONLINE_TEXT_FULL = '[class*="full_assignsubmission_onlinetext_"]'
_ONLINE_TEXT_SUMMARY = '[class*="summary_assignsubmission_onlinetext_"]'
_CONTROLS = '.expandsummaryicon, noscript'
_ONLINE_TEXT_FILES = '/assignsubmission_onlinetext/'
# Plan moodle-coverage §5.3 (D244): the activities whose content the run mirrors (`forum` only as news forum); every
# other one gets a note and no request. `KNOWN_MODULES` (Moodle 4.5 and seen on PANDA) name it in the log.
MIRRORED = frozenset({'resource', 'folder', 'page', 'url', 'vimp', 'assign', 'quiz', 'book', 'label', 'subsection',
                      'forum'})
# The mirrored activities that are read through a page of their own (P5, P6, book print view); `url` in `get_state`
# proves that page (review round 1, MCR-R2, D255)
OWN_PAGE = frozenset({'resource', 'folder', 'page', 'url', 'vimp', 'assign', 'book', 'forum'})
KNOWN_MODULES = frozenset({'assign', 'bigbluebuttonbn', 'book', 'chat', 'choice', 'data', 'feedback', 'folder', 'forum',
                           'glossary', 'h5pactivity', 'imscp', 'label', 'lesson', 'lti', 'page', 'quiz', 'resource',
                           'scorm', 'subsection', 'survey', 'url', 'wiki', 'workshop', 'vimp', 'zoom', 'grouptool'})


@dataclass(frozen=True)
class ActivityPage:
    html: str | None
    links: tuple[MediaLink, ...] = ()
    payload: tuple = ()
    assignment_page: bool = False
    status: dict | None = None
    online_text: str | None = None  # HTML of the own online text (plan quiz-submissions §5.1)
    unsupported: bool = False  # not mirrored: its instructions.md carries a note (plan moodle-coverage §5.3)
    submitted: bool = False  # the status cell has `submissionstatussubmitted` (plan calendar-confirmation §6.3)


def unsupported(environment, course, activity) -> ActivityPage:
    """D244: no request; an info line with the module name from the fixed list, else `other`."""
    environment.log.event(level='info', source='panda', step='activity_unsupported', ids=[course, activity.id],
                          comparison=activity.module if activity.module in KNOWN_MODULES else 'other')
    return ActivityPage(None, unsupported=True)


_NOT_LOADED = object()  # a `pluginfile` link of a component that P7 does not allow (plan moodle-coverage §6.4)
# Plan moodle-coverage §6.1 (D237): a ViMP iframe in a reply of these rules is a video; never from P12 (D156)
_VIMP_RULES = frozenset({'P4', 'P5', 'P11'})


def vimp_source(key: str) -> str:
    """Source ID of a ViMP video in a text: 64 bits of SHA-256 over a label and the key; the key is never stored."""
    return 'vimp/k' + hashlib.sha256(b'vimp-key-v1\0' + key.encode()).hexdigest()[:16]


def media_links(html, environment, *, rule, course, dir, cmid=None, owner=None, skips=None, vimp_activity=False):
    """Proven media links of a text. With `skips` (plan moodle-coverage §3.1), a node that the run does not recognize
    gives no link and is recorded as `embedded_media`; every other node and the text stay. `vimp_activity`: the page
    of a ViMP activity, whose video keeps the source ID `vimp/m<cmid>`."""
    soup = BeautifulSoup(html, 'html.parser')
    result = {}
    for node in soup.select('a[href], img[src], source[src], video[src], audio[src], iframe[src]'):
        try:
            found = _media_node(node, environment, rule, cmid if vimp_activity else None)
        except ELEMENT_ERRORS as exc:
            if skips is None:
                raise
            skips.skip('embedded_media', exc, cmid)
            continue
        if found is _NOT_LOADED:
            if skips is not None:
                skips.not_loaded += 1
            continue
        if found is None:
            continue
        url, kind, source = found
        environment.context.remember_link(url, Origin(rule=rule, course=course))
        before = result.get(url)
        if before is None or kind == Kind.VIDEO:
            result[url] = MediaLink(kind, url, course, Path(dir), cmid, owner, source=source)
    return tuple(result.values())


def _audio(node, path) -> bool:
    """Plan moodle-coverage §6.3 (D239): in <audio>, or not in <video> with an audio extension."""
    if node.name == 'audio' or node.find_parent('audio') is not None:
        return True
    return node.find_parent('video') is None and extension(path) in AUDIO_EXTENSIONS


def _media_node(node, environment, rule, activity=None):
    """(URL, kind, source ID) of one media node, or None; `activity`: the cmid of a ViMP activity page."""
    try:
        url = urljoin(PANDA, node.get('href') or node.get('src'))
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True)
    except ValueError:
        # review round 2, MCR-R6 (D234): an unresolvable URL is an unknown node, skipped at the node boundary
        raise PandaError(ErrorCode.PAGE_UNRECOGNIZED) from None
    if 'lang' in query:
        return None
    if parts.scheme != 'https' or parts.username or parts.password:
        return None
    kind = None
    if parts.hostname == 'panda.uni-paderborn.de' and parts.path.startswith('/pluginfile.php/'):
        if '/assignfeedback_' in parts.path:
            return None
        if not p7_component_allowed(parts.path):  # D238: stays a link, counted per course
            return _NOT_LOADED
        kind = Kind.VIDEO if node.name in ('video', 'source') or 'mediafallbacklink' in node.get('class', []) else Kind.FILE
        if kind == Kind.VIDEO and _audio(node, parts.path):
            kind = Kind.FILE
    elif parts.hostname == 'videos.uni-paderborn.de' and parts.path == '/media/embed':
        for key in ('key', 'token'):
            for secret in query.get(key, []):
                try:
                    environment.register.remember(secret)
                except SecretTooShort:
                    raise SecretUnmemorable(ErrorCode.PAGE_UNRECOGNIZED) from None
        if node.name != 'iframe' or rule not in _VIMP_RULES:
            return None
        if activity is not None:
            return url, Kind.VIMP, f'vimp/m{activity}'
        if len(query.get('key', [])) != 1:
            raise PandaError(ErrorCode.VIMP_STRUCTURE)
        return url, Kind.VIMP, vimp_source(query['key'][0])
    elif video_id(url) is not None:
        kind = Kind.YOUTUBE
    return None if kind is None else (url, kind, None)


def _without_controls(node) -> str:
    """Inner HTML of a plugin field without its expand and no-script controls."""
    copy = BeautifulSoup(str(node), 'html.parser')
    for control in copy.select(_CONTROLS):
        control.decompose()
    return copy.find().decode_contents()


def _book(session, activity, course, dir, skips):
    """Plan moodle-coverage §5.4 (D243): the print view of the whole book, only its chapters in order; never the head
    with the name of the person printing and the date, the table of contents or the description."""
    soup = session.page(f'/mod/book/tool/print/index.php?id={activity.id}', 'book_print', course=course,
                        cmid=activity.id)
    html = ''.join(str(chapter) for chapter in soup.select('div.book_chapter'))
    links = media_links(html, session.u, rule='P5', course=course, dir=dir, cmid=activity.id, owner=activity.name,
                        skips=skips)
    return ActivityPage(html, links)


def read_activity(session, activity, course, dir, skips=None):
    u = session.u
    cmid, type = activity.id, activity.module
    if type in ('quiz', 'workshop'):
        # Intentional skip (D42, D44): info with the reason in `comparison`, no error code (plan ops-diagnostics §4.5).
        u.log.event(level='info', source='panda', step='activity_skipped', ids=[cmid],
                      comparison=ErrorCode.BLOCKED_D42.value if type == 'quiz' else ErrorCode.BLOCKED_N27.value)
        return ActivityPage(None, unsupported=type == 'workshop')  # D244: the workshop gets the note, too
    if type not in MIRRORED:
        return unsupported(u, course, activity)
    if type == 'book':
        return _book(session, activity, course, dir, skips)
    url = PANDA+f'/mod/{type}/view.php?id={cmid}'
    if type in ('resource', 'url'):  # D241: Moodle then redirects to the file or target for every display
        url += '&redirect=1'
    with u.client.send('GET', url, course=course) as reply:
        session.check_redirect(reply)
        if reply.status in (301, 302, 303, 307, 308):
            if type == 'url':
                try:
                    destination = u.client.redirect(reply, course=course)
                except ValueError:  # an unresolvable target: an unknown page (review round 2, MCR-R6 follow-up)
                    raise PandaError(ErrorCode.PAGE_UNRECOGNIZED) from None
                if not isinstance(destination, DestinationReadOnly):
                    raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
                html = '<a href="'+escape(destination.url, quote=True)+'">'+escape(activity.name)+'</a>'
                links = media_links(html, u, rule='P5', course=course, dir=dir, cmid=cmid, owner=activity.name,
                                    skips=skips) if video_id(destination.url) else ()
                return ActivityPage(html, links)
            try:
                destination = urljoin(url, reply.head.get('location', ''))
                parts = urlsplit(destination)
            except ValueError:  # an unresolvable target: an unknown page (review round 2, MCR-R6 follow-up)
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED) from None
            if type != 'resource' or parts.hostname != 'panda.uni-paderborn.de' or not parts.path.startswith('/pluginfile.php/') or 'lang' in parse_qs(parts.query):
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
            u.context.remember_link(destination, Origin(rule='P5', course=course))
            return ActivityPage('', (MediaLink(Kind.FILE, destination, course, Path(dir), cmid),))
        if reply.status != 200 or type in ('resource', 'url'):  # embedded, frame or file missing: unknown
            raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
        try:
            soup = read(reply.content(HTML_LIMIT), type, course=course, cmid=cmid)
        except PandaError as exc:
            if exc.error == ErrorCode.SESSION_LOST:
                session.abort(exc.error)
            raise
    main = soup.select_one('#region-main')
    if type == 'assign':
        intro = main.select_one('#intro, .intro, .activity-description')
        status = main.select_one('.submissionstatustable')
        # D450: before the opening date Moodle hides the description (`assign::show_intro`); the activity
        # header then shows the dates only. Without dates a missing description stays unknown.
        if intro is None and main.select_one('.activity-header .activity-dates > div') is not None:
            intro = ''
        if intro is None or status is None:
            raise PandaError(ErrorCode.SUBMISSION_UNKNOWN)
        own = ''.join(_without_controls(node) for node in status.select(_OWN_FILES))
        own_links = media_links(own, u, rule='P5', course=course, dir=Path(dir)/MY_SUBMISSION, cmid=cmid,
                                owner=activity.name, skips=skips)
        if BeautifulSoup(own, 'html.parser').select('a[href]') and not own_links:
            raise PandaError(ErrorCode.SUBMISSION_UNKNOWN)
        text = status.select_one(_ONLINE_TEXT_FULL) or status.select_one(_ONLINE_TEXT_SUMMARY)
        online_text = _without_controls(text) if text is not None else None
        if online_text is not None and not BeautifulSoup(online_text, 'html.parser').get_text(strip=True) \
                and not BeautifulSoup(online_text, 'html.parser').select('img, a[href], video, audio'):
            online_text = None
        if online_text is not None:  # embedded files of the online text only; other links stay links
            own_links += tuple(l for l in media_links(online_text, u, rule='P5', course=course,
                                                      dir=Path(dir)/MY_SUBMISSION, cmid=cmid, owner=activity.name, skips=skips)
                               if l.kind in (Kind.FILE, Kind.VIDEO) and _ONLINE_TEXT_FILES in urlsplit(l.url).path)
        links = media_links(str(intro), u, rule='P5', course=course, dir=dir, cmid=cmid, owner=activity.name,
                            skips=skips) + own_links
        payload = date_lines(main, cmid, type, activity.name, Page.ASSIGNMENT)
        status_values = {}
        for row in status.select('tr'):
            cells = row.find_all(['th', 'td'], recursive=False)
            if len(cells) == 2:
                status_values[cells[0].get_text(' ', strip=True)] = cells[1].get_text(' ', strip=True)
        # Moodle 4.5 marks the status cell with `submissionstatus<status>`, also for a group (D323): no language
        submitted = status.select_one('.submissionstatussubmitted') is not None
        return ActivityPage(str(intro), links, payload, True, status_values, online_text, submitted=submitted)
    if type == 'folder':
        content = main.select_one('.foldertree')
    elif type == 'page':
        content = main.select_one('.box.generalbox, .mod_pagecontent')
    else:
        content = main
    if content is None:
        raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
    links = media_links(str(content), u, rule='P5', course=course, dir=dir, cmid=cmid, owner=activity.name,
                        skips=skips, vimp_activity=type == 'vimp')
    if type == 'vimp' and not links:
        raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
    return ActivityPage(str(content), links)
