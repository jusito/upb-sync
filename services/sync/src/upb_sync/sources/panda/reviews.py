"""Quiz reviews P12 (plan quiz-submissions §4, D141–D143, plan user-decisions §4, D155): one GET per attempt only
when the review may have changed, a redirect is the result.

The review page is read only after positive proof (body, course, cmid, summary table, questions). A 3xx reply ends
the fetch: the target is classified by its path and never requested. PANDA files of the review (`question` files of
its usage and shown slots, `mod_quiz/feedback`) are loaded into `review-<k>/` (D156, P7 with origin P12); every
other link stays a link (no general P7, ViMP or yt-dlp origin, D143); `markdown()` drops forms and inputs, so
answers become text before that.
"""

import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from upb_sync_core.media.download import sha256 as file_sha256
from upb_sync_core.net.rules import REVIEW_FILE_PATH
from upb_sync_core.output import views
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.links import replace_links
from upb_sync_core.output.markdown import markdown
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.review_phase import close_time, current_phase, finished_time, stamp, stored_phase
from upb_sync.sources.panda.session import HTML_LIMIT, PANDA

STEP = 'quiz_review'
_REDIRECT = (301, 302, 303, 307, 308)
_TARGETS = {'/mod/quiz/attempt.php': 'attempt_open', '/mod/quiz/view.php': 'review_not_allowed'}
_POPUP_CLOSE = 'M.mod_quiz.secure_window.close'
_DROP = 'input[type=hidden], .questionflag, script, style, .accesshide, .sr-only'
_CHOICES = ('checkbox', 'radio')
_TEXT_INPUTS = ('text', 'number', 'email', 'url', 'search', 'tel')
_MEDIA_PLAYER = re.compile(r'video-js|vjs-.*|mediaplugin.*')
_COMMENT_PREFIX = re.compile(r'^\s*(Kommentar|Comment)\s*:\s*')
_QUESTION_ID = re.compile(r'question-([0-9]{1,18})-([0-9]{1,9})')
_FILE_NODES = 'img[src], a[href], source[src], video[src]'


@dataclass(frozen=True)
class Question:
    number: str  # empty for questions without a number (`description`)
    state: str
    grade: str
    text: str  # HTML of `.qtext`
    answer: tuple[str, ...]  # one Markdown line per option, field or list
    fallback: str  # HTML of `.formulation` without `.qtext`, for answer forms without fields (V2)
    feedback: str  # HTML of `.outcome .feedback` without the right answer
    right_answer: str  # HTML of `.rightanswer`
    comment: str = ''  # HTML of the manual comment `div.comment` without the link for teachers


@dataclass(frozen=True)
class Review:
    summary: tuple[tuple[str, str], ...]  # rows of `table.quizreviewsummary`: (label, HTML of the value)
    questions: tuple[Question, ...]
    files: tuple[str, ...] = ()  # PANDA files of this review that P7 may load with origin P12 (D156)


@dataclass(frozen=True)
class QuizReviews:
    """The attempt IDs of a quiz from P11 in this run (ascending), the reviews read for them and, per read review,
    the manifest fields of D155 (`phase`, `finished`, `close`, `grade`); `unchanged`: attempts without a P12."""
    ids: tuple[int, ...]
    reviews: dict[int, Review]
    loaded: dict[int, dict] = field(default_factory=dict)
    unchanged: frozenset[int] = frozenset()


def grade_digest(rows, cmid) -> str | None:
    """SHA-256 over grade, range and feedback of the P13 row of the quiz (plan user-decisions §4.2, F3); None
    without a row. Rank, weight, contribution, percentage and letter change with other people, not with the review."""
    row = next((r for r in rows if r.cmid == cmid), None)
    if row is None:
        return None
    payload = {'grade': row.values.get('grade'), 'range': row.values.get('range'), 'feedback': row.feedback or None}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _sha256(path: Path) -> str | None:
    """SHA-256 of a regular file (a symlink or folder is no file), else None."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return None
        return file_sha256(path)
    except OSError:
        return None


def review_files(state, entry) -> list:
    """File entries below `review-<k>/` beside the review of a manifest entry (plan user-decisions §5.2)."""
    folder = entry['path'].removesuffix('.md')
    return [f for f in state.files if f.local_path.rpartition('/')[0] == folder]


def _changed(session, state, entry, close, grade) -> bool:
    """§4.3 step 2: phase now, grade digest, the local review file and its files under `review-<k>/`."""
    if not {'phase', 'grade', 'sha256'} <= set(entry):
        return True
    if current_phase(entry, close, *session.server_now()) != entry['phase'] or grade != entry['grade']:
        return True
    root = session.u.storage.root
    if _sha256(root / entry['path']) != entry['sha256']:
        return True
    return any(_sha256(root / f.local_path) != f.sha256 for f in review_files(state, entry))


def quiz_reviews(session, course, cmid, role, state, payload=(), events=()) -> QuizReviews | None:
    """§4.1: P12 for every attempt ID of this quiz from the P11 reply, in ascending order, but only when the review
    may have changed (D155): a new attempt, another phase, another grade, a missing or changed local file."""
    u = session.u
    if cmid in role.attempts_skipped or cmid not in role.attempts:
        u.log.event(level='info', source='panda', step=STEP, ids=[cmid],
                    comparison='attempts_skipped' if cmid in role.attempts_skipped else 'attempts_none')
        return None
    ids = role.attempts[cmid]
    close = close_time(cmid, payload, events, session.profile_timezone)
    grade = grade_digest(role.rows, cmid)
    entries = state.manifest['reviews']
    found, loaded, unchanged = {}, {}, set()
    for attempt in ids:
        entry = entries.get(str(attempt))
        if entry is not None and entry['cmid'] == cmid and not _changed(session, state, entry, close, grade):
            u.log.event(level='info', source='panda', step=STEP, ids=[cmid, attempt], comparison='review_unchanged')
            unchanged.add(attempt)
            continue
        try:
            review, time, has_date = _fetch(session, course, cmid, attempt)
        except PandaError as exc:
            if exc.error == ErrorCode.REVIEW_UNKNOWN:  # the caller skips this quiz (review round 1, F3)
                u.log.event(level='error', source='panda', step=STEP, error=exc.error, ids=[cmid, attempt])
            raise
        if review is not None:
            found[attempt] = review
            finished = finished_time(review, session.profile_timezone)
            phase, known_close = stored_phase(entry if entry is not None and entry['cmid'] == cmid else None, close,
                                              time, has_date, finished)
            fields = {'phase': phase, 'grade': grade}
            if finished is not None:
                fields['finished'] = stamp(finished)
            if known_close is not None:
                fields['close'] = stamp(known_close)
            loaded[attempt] = fields
    return QuizReviews(ids, found, loaded, frozenset(unchanged))


def fetch_review(session, course, cmid, attempt) -> Review | None:
    """One GET P12. None: no review (redirect or popup close page, logged as `info`); PandaError otherwise."""
    return _fetch(session, course, cmid, attempt)[0]


def _fetch(session, course, cmid, attempt):
    """`fetch_review` with the time of the reply: (review or None, time, whether the reply had a readable Date)."""
    u = session.u
    url = f'{PANDA}/mod/quiz/review.php?attempt={attempt}&cmid={cmid}&showall=1'
    with u.client.send('GET', url, course=course) as reply:
        time, has_date = session.note_reply(reply)
        session.check_redirect(reply)
        if reply.status in _REDIRECT:
            _no_review(u, cmid, attempt, _target_class(reply))
            return None, time, has_date
        if reply.status != 200:
            raise PandaError(ErrorCode.REVIEW_UNKNOWN)
        unparsed = reply.content(HTML_LIMIT)
    soup = BeautifulSoup(unparsed, 'html.parser')
    body = soup.body
    if body is not None and body.get('id') == 'page-login-index':
        session.abort(ErrorCode.SESSION_LOST)
    classes = body.get('class', []) if body is not None else []
    if body is None or body.get('id') != 'page-mod-quiz-review' or f'course-{course}' not in classes \
            or f'cmid-{cmid}' not in classes:
        raise PandaError(ErrorCode.REVIEW_UNKNOWN)
    if soup.select_one('table.quizreviewsummary') is None:
        if any(_POPUP_CLOSE in script.get_text() for script in soup.select('script')):
            _no_review(u, cmid, attempt, 'review_not_allowed')
            return None, time, has_date
        raise PandaError(ErrorCode.REVIEW_UNKNOWN)
    if not soup.select('div.que'):
        raise PandaError(ErrorCode.REVIEW_UNKNOWN)
    usage, slots, files = page_files(soup, url)
    u.context.remember_review(course, cmid, attempt, usage, slots)
    for file in files:
        u.context.remember_review_link(file, course, cmid, attempt)
    return replace(read_review(soup), files=files), time, has_date


def page_files(soup, base) -> tuple[int | None, frozenset[int], tuple[str, ...]]:
    """The usage ID (None: none or several), the shown slots and the files of a review page (plan user-decisions
    §5.1, §5.2, F1): links in the questions and the summary to `pluginfile.php` after the P7 line with origin P12,
    `question` files only of that usage and a shown slot, the query empty or `forcedownload=1`."""
    found = {(int(m[1]), int(m[2])) for node in soup.select('div.que')
             if (m := _QUESTION_ID.fullmatch(node.get('id') or ''))}
    usages = {usage for usage, _ in found}
    usage = usages.pop() if len(usages) == 1 else None
    slots = frozenset(slot for _, slot in found) if usage is not None else frozenset()
    files = []
    for area in soup.select('div.que, table.quizreviewsummary'):
        for node in area.select(_FILE_NODES):
            try:
                url = urljoin(base, node.get('href') or node.get('src'))
                parts = urlsplit(url)
            except ValueError:  # no file; `markdown()` renders it as a removed link (MCR-R6 follow-up)
                continue
            match = REVIEW_FILE_PATH.fullmatch(parts.path)
            if parts.scheme != 'https' or parts.netloc != 'panda.uni-paderborn.de' or match is None \
                    or parts.query not in ('', 'forcedownload=1') or parts.fragment:
                continue
            if match['qubaid'] is not None and (usage is None or int(match['qubaid']) != usage
                                                or int(match['slot']) not in slots):
                continue
            if url not in files:
                files.append(url)
    return usage, slots, tuple(files)


def _target_class(reply) -> str:
    location = reply.head.get('location')
    if not location:
        return 'redirect'
    try:
        parts = urlsplit(urljoin(reply.url, location))
    except ValueError:
        return 'redirect'
    if parts.hostname != 'panda.uni-paderborn.de':
        return 'redirect'
    return _TARGETS.get(parts.path, 'redirect')


def _no_review(u, cmid, attempt, comparison) -> None:
    u.log.event(level='info', source='panda', step=STEP, ids=[cmid, attempt], comparison=comparison)


def read_review(soup) -> Review:
    for node in soup.select(_DROP):
        node.decompose()
    summary = []
    table = soup.select_one('table.quizreviewsummary')
    for row in table.select('tr') if table is not None else ():
        label, value = row.find('th'), row.find('td')
        if label is not None and value is not None:
            summary.append((_text(label), value.decode_contents()))
    return Review(tuple(summary), tuple(_question(q) for q in soup.select('div.que')))


def _text(node) -> str:
    return ' '.join(node.get_text(' ', strip=True).split()) if node is not None else ''


def _inner(node) -> str:
    return node.decode_contents() if node is not None else ''


def _question(node) -> Question:
    info = node.select_one('.info')
    field = (lambda selector: _text(info.select_one(selector))) if info is not None else (lambda selector: '')
    formulation = node.select_one('.formulation')
    qtext = (formulation or node).select_one('.qtext')
    feedback = node.select_one('.outcome .feedback')
    if feedback is not None:
        feedback = BeautifulSoup(str(feedback), 'html.parser')
        for right in feedback.select('.rightanswer'):
            right.decompose()
        feedback = feedback.find()
    fallback = ''
    if formulation is not None:
        rest = BeautifulSoup(str(formulation), 'html.parser')
        for text in rest.select('.qtext'):
            text.decompose()
        fallback = _inner(rest.find())
    if 'description' in node.get('class', []):  # an information text has no answer
        formulation, fallback = None, ''
    return Question(field('.qno'), field('.state'), field('.grade'), _inner(qtext), _answer(formulation),
                    fallback, _inner(feedback), _inner(node.select_one('.outcome .rightanswer')),
                    _comment(node.select_one('.content > .comment')))


def _comment(node) -> str:
    """The manual comment (question/engine/renderer.php, `commentx` „Kommentar: …“) without its own prefix and
    without the comment link that only teachers see (code review round 1, F1)."""
    if node is None:
        return ''
    copy = BeautifulSoup(str(node), 'html.parser').find()
    for link in copy.select('.commentlink'):
        link.decompose()
    first = next((c for c in copy.children if not (isinstance(c, str) and not c.strip())), None)
    if isinstance(first, str):
        first.replace_with(_COMMENT_PREFIX.sub('', first, count=1))
    return copy.decode_contents()


def _answer(formulation) -> tuple[str, ...]:
    """Answer fields as text (§4.2): ☑/☐ per option, text fields as code spans, a text area as a code block,
    a list as its chosen option."""
    if formulation is None:
        return ()
    lines = []
    for node in formulation.select('input, textarea, select'):
        if node.find_parent(class_=_MEDIA_PLAYER):  # settings of an embedded player, no answer
            continue
        kind = (node.get('type') or 'text').lower() if node.name == 'input' else node.name
        if kind in _CHOICES:
            lines.append(('☑ ' if node.has_attr('checked') else '☐ ') + _label(formulation, node))
        elif kind in _TEXT_INPUTS:
            lines.append(_code_span(node.get('value', '')))
        elif kind == 'textarea':
            lines.append(_code_block(node.get_text()))
        elif kind == 'select':
            chosen = node.select_one('option[selected]')
            label = _text(node.find_parent('tr').select_one('td.text')) if node.find_parent('tr') else ''
            value = _text(chosen) if chosen is not None else ''
            lines.append(f'{label}: {value}' if label else value)
    return tuple(lines)


def _label(root, node) -> str:
    target = root.find(id=node['aria-labelledby']) if node.get('aria-labelledby') else None
    if target is None and node.get('id'):
        target = root.find('label', attrs={'for': node['id']})
    return _text(target if target is not None else node.parent)


def _fence(text: str, mark: str = '`') -> int:
    longest, run = 0, 0
    for char in text:
        run = run + 1 if char == mark else 0
        longest = max(longest, run)
    return longest


def _code_span(value: str) -> str:
    if not value:
        return '(leer)'
    fence = '`' * (_fence(value) + 1)
    return f'{fence} {value} {fence}' if len(fence) > 1 else f'`{value}`'


def _code_block(value: str) -> str:
    fence = '`' * max(3, _fence(value) + 1)
    return f'{fence}\n{value.strip(chr(10))}\n{fence}'


def _answer_md(lines: list[str]) -> str:
    """One line stays as it is; several are list items, so that every option stays on its own line in Markdown
    (code review round 1, F7); a code block stands alone between them."""
    if len(lines) == 1:
        return lines[0]
    blocks = []
    for line in lines:
        if line.startswith('```'):
            blocks.append(line)
        elif blocks and not blocks[-1].startswith('```'):
            blocks[-1] += '\n- ' + line
        else:
            blocks.append('- ' + line)
    return '\n\n'.join(blocks)


def render_review(review: Review, name: str, cmid: int, number: int, register, local=None) -> str:
    """`review-<k>.md` (§4.2, D143): labels and layout from `views.review_md`, every link after spec §7.1; `local`:
    canonical URL of a file → relative link into `review-<k>/` (D156)."""
    def md(html):
        return markdown(html, register, local).strip()

    summary = [(replace_links(label, register), ' '.join(md(value).split())) for label, value in review.summary]
    questions = []
    for q in review.questions:
        answer = _answer_md([replace_links(line, register) for line in q.answer]) if q.answer else md(q.fallback)
        questions.append(views.ReviewQuestion(q.number, replace_links(q.state, register),
                                              replace_links(q.grade, register), md(q.text), answer,
                                              md(q.feedback), md(q.right_answer), md(q.comment)))
    return views.review_md(replace_links(name, register), f'{PANDA}/mod/quiz/view.php?id={cmid}', number,
                           summary, questions)
