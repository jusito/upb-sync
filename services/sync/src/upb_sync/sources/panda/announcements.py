"""News forums after a one-time preference check; posts only via P11."""

from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from urllib.parse import parse_qs, urljoin, urlsplit
from zoneinfo import ZoneInfo

from upb_sync_core.moodle_text import plain_text
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.views import markdown_text
from upb_sync.sources.panda.activities import media_links
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.session import PANDA


@dataclass(frozen=True)
class Announcement:
    """`date` of the first post (Europe/Berlin), `title` its subject; links carry the folder only after
    writing has fixed the stem (plan readability §5.2)."""
    id: int
    date: str
    title: str
    html: str
    links: tuple


@dataclass(frozen=True)
class Forum:
    """A forum read through P6: only a news forum has announcements (D230)."""
    news: bool
    announcements: tuple = ()


def _preferences(session):
    if not hasattr(session, '_forum_preferences_ok'):
        session._forum_preferences_ok = False
        names = ('forum_useexperimentalui', 'forum_displaymode')
        payload = session.ajax([('core_user_get_user_preferences', {'name': n}) for n in names])
        values = {}
        for name, item in zip(names, payload):
            if not isinstance(item, dict) or item.get('warnings') or not isinstance(item.get('preferences'), list):
                raise PandaError(ErrorCode.FORUM_PREFERENCE)
            prefs = item['preferences']
            if len(prefs) > 1 or any(not isinstance(p,dict) or p.get('name') != name or
                                     'value' not in p or type(p['value']) not in (str,int,bool,type(None)) for p in prefs):
                raise PandaError(ErrorCode.FORUM_PREFERENCE)
            values[name] = prefs[0]['value'] if prefs else None
        # None stays missing: experimental UI off, display mode per site default (policy §3.2).
        session.u.context.set_preferences(values[names[0]], values[names[1]])
        session._forum_preferences_ok = session.u.context.preference_ok
    if not session._forum_preferences_ok:
        raise PandaError(ErrorCode.FORUM_PREFERENCE)


def _link(href):
    """A link of the listing; an unresolvable URL makes the forum unknown (review round 2, MCR-R6 follow-up)."""
    try:
        return urlsplit(urljoin(PANDA, href))
    except ValueError:
        raise PandaError(ErrorCode.ANNOUNCEMENTS_UNKNOWN) from None


def read_forum(session, course, cmid, dir, skips=None):
    _preferences(session)
    discussions = set()
    p = 0
    while True:
        soup = session.page(f'/mod/forum/view.php?id={cmid}&p={p}', 'forum', course=course, cmid=cmid)
        if 'forumtype-news' not in soup.body.get('class', []):
            return Forum(False)
        listing = soup.select_one('.discussion-list, .forum-no-discussions')
        if listing is None:
            raise PandaError(ErrorCode.ANNOUNCEMENTS_UNKNOWN)
        for link in listing.select('a[href]'):
            url = _link(link['href'])
            d = parse_qs(url.query).get('d', [])
            if url.hostname == 'panda.uni-paderborn.de' and url.path == '/mod/forum/discuss.php' and len(d) == 1 and d[0].isdigit():
                discussions.add(int(d[0]))
        pages = set()
        for link in soup.select('.pagination a[href]'):
            url = _link(link['href'])
            args = parse_qs(url.query)
            if url.hostname == 'panda.uni-paderborn.de' and url.path == '/mod/forum/view.php' and args.get('id') == [str(cmid)]:
                number = args.get('p', ['0'])
                if len(number) != 1 or not number[0].isdigit():
                    raise PandaError(ErrorCode.ANNOUNCEMENTS_UNKNOWN)
                pages.add(int(number[0]))
        if not any(n > p for n in pages):
            break
        if p+1 not in pages:
            raise PandaError(ErrorCode.ANNOUNCEMENTS_UNKNOWN)
        p += 1
    result = []
    try:
        ids = sorted(discussions)
        for start in range(0, len(ids), 50):
            batch = ids[start:start+50]
            payload = session.ajax([('mod_forum_get_discussion_posts', {
                'discussionid': d, 'sortby': 'created', 'sortdirection': 'ASC', 'includeinlineattachments': True})
                for d in batch], course=course)
            for did, data in zip(batch, payload):
                if data['courseid'] != course or data.get('warnings') or not isinstance(data['posts'], list) or not data['posts']:
                    raise ValueError
                roots = [post for post in data['posts'] if post['parentid'] is None]
                if len(roots) != 1 or type(roots[0]['timecreated']) is not int or not isinstance(roots[0]['subject'], str):
                    raise ValueError
                date_value = datetime.fromtimestamp(roots[0]['timecreated'], UTC).astimezone(ZoneInfo('Europe/Berlin')).date()
                html = []
                seen = set()
                for post in data['posts']:
                    if post['discussionid'] != did or post['id'] in seen or not isinstance(post['message'], str):
                        raise ValueError
                    seen.add(post['id'])
                    # D574: the subject is format_string() HTML; plain once, then escaped for this HTML (`<` for Markdown)
                    subject = escape(markdown_text(plain_text(post['subject'])))
                    html.append('<h2>'+subject+'</h2><p>'+escape(post['author']['fullname'])+'</p>'+post['message'])
                    for attachment in post.get('attachments', []):
                        html.append('<p><a href="'+escape(attachment['url'], quote=True)+'">'+escape(attachment['filename'])+'</a></p>')
                text = '\n'.join(html)
                links = media_links(text, session.u, rule='P11', course=course,
                                   dir=dir, cmid=cmid, skips=skips)
                result.append(Announcement(did, date_value.isoformat(), plain_text(roots[0]['subject']), text, links))
        return Forum(True, tuple(result))
    except (ValueError, KeyError, TypeError, OverflowError, OSError):
        raise PandaError(ErrorCode.ANNOUNCEMENTS_UNKNOWN) from None
