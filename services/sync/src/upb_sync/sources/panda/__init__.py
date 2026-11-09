"""Read PANDA, write complete courses and serve the merged C/E contracts."""

import re
from dataclasses import replace
from datetime import UTC, date, datetime
from collections import Counter

from bs4 import BeautifulSoup

from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput
from upb_sync_core.output.errors import ErrorCode, location_of
from upb_sync_core.run import Area, AreaStatus
from upb_sync_core.media import encoding
from upb_sync.media import sync as media
from upb_sync_core.net.response import ResponseTooLarge, NetError
from upb_sync_core.net.context import Role
from upb_sync.sources.panda.activities import OWN_PAGE, ActivityPage, read_activity, unsupported
from upb_sync.sources.panda.announcements import read_forum
from upb_sync.sources.panda.course_list import read_courses
from upb_sync.sources.panda.reviews import STEP as REVIEW_STEP, quiz_reviews
from upb_sync.sources.panda.role import check_role
from upb_sync.sources.panda.writing import (course_dirs, drop_not_own_files, flatten, paths_for,
                                            review_drafts, write_activity_texts, write_course, write_reviews)
from upb_sync.sources.panda.pages import PandaError, course_format, date_lines
from upb_sync.sources.panda.semester import attribution, berlin_date, in_scope, oldest_in_window
from upb_sync.sources.panda.session import NET_ERROR, Moved, Session
from upb_sync.sources.panda.skips import ELEMENT_ERRORS, Skips
from upb_sync.sources.panda.structure import check_course_page, structure_of
from upb_sync_core.events import months_to_read
from upb_sync_core.events import panda as events
from upb_sync_core.events.panda import CourseEventsRaw, PandaEventsRaw, PandaDestinations, Page
from upb_sync_core.events.semester import semester_of
from upb_sync_core.events.store import read as read_inventory
from upb_sync.deletion import CourseListing, CourseReading

# ValueError: a state or manifest check of one course (review N5) makes only that course incomplete.
_EXPECTED = (PandaError, *NET_ERROR, OSError, SecretInOutput, PathInvalid, ValueError)
# Plan moodle-coverage §4.4 (D240): the course page of the format „single activity“ redirects to exactly this
_SINGLE_ACTIVITY = re.compile(r"https://panda\.uni-paderborn\.de/mod/([a-z][a-z0-9_]*)/view\.php\?id=([1-9][0-9]{0,17})")


def _error(exc):
    if hasattr(exc, 'error'):
        return exc.error
    if isinstance(exc, NetError):
        return ErrorCode.NET_TIMEOUT if exc.kind == 'timeout' else ErrorCode.NET_ERROR
    if isinstance(exc, ResponseTooLarge):
        return ErrorCode.RESPONSE_TOO_LARGE
    if isinstance(exc, SecretInOutput):
        return ErrorCode.SECRET_IN_OUTPUT
    if isinstance(exc, PathInvalid):
        return ErrorCode.PATH_INVALID
    return ErrorCode.INTERNAL_ERROR


def _log_error(u, exc, code, **fields):
    """An internal error names its code location (D176, plan field-fixes); every other cause is its code."""
    u.log.event(level='error', source='panda', error=code,
                location=location_of(exc) if code == ErrorCode.INTERNAL_ERROR else None, **fields)


def _area(name, error=None):
    return Area(name, AreaStatus.INCOMPLETE if error else AreaStatus.COMPLETE, error)


def _single_activity(url, structure) -> bool:
    match = _SINGLE_ACTIVITY.fullmatch(url)
    return match is not None and int(match[2]) in structure.cmids and structure.module.get(int(match[2])) == match[1]


def _section_pages(s, course, structure, page, skips):
    """Plan moodle-coverage §4.3 (D240): one section page per section whose visible cms the course page lacks, in
    course order; their sections replace those of the course page, so that texts, labels and date lines of these cms
    come from there. A foreign `#module-<id>` fails the course; a skipped page or a cm still missing loses only the
    course page parts."""
    missing = check_course_page(structure, page)
    if not missing:
        return page
    sections = {a.topic for a in structure.activities if a.id in missing}
    format = course_format(page)
    found = {}
    for topic in structure.topics:
        if topic.id in sections:
            try:
                found[topic.id] = s.page(f'/course/section.php?id={topic.id}', 'section', course=course,
                                         format=format)
            except ELEMENT_ERRORS as exc:
                skips.skip('section_page', exc)
    check_course_page(structure, page, *found.values())
    merged = BeautifulSoup(str(page), 'html.parser')
    main = merged.select_one('#region-main')
    for topic, soup in found.items():
        for node in merged.select(f'li.section[data-id="{topic}"]'):
            node.decompose()
        for node in list(soup.select_one('#region-main').children):
            main.append(node.extract())
    for a in structure.activities:
        if a.id in missing and a.topic in found and merged.select_one(f'#module-{a.id}') is None:
            skips.skip('course_page_text', PandaError(ErrorCode.PAGE_UNRECOGNIZED), a.id)
    return merged


class PandaSource:
    name = "panda"
    needs_credentials = True

    def __init__(self, *, boundaries=(), now=None, course=None, clock=None, semesters=1, extra=frozenset()):
        self.course = course
        self.semesters = semesters  # semester window and extra courses without a course (plan operator-config §3.2)
        self.extra = frozenset(extra)
        self.clock = clock  # local clock of the review phase (D155); None: the system clock
        self.boundaries = tuple(boundaries)
        self.now = now
        self.confirmed_files = {}
        self.pending_files = {}
        self.readings = {}  # course ID → CourseReading (plan deletion §3.3)
        self.events_plan = None  # the events plan of this run, for the deletion phase (plan deletion §3.5)
        self.listing = None  # the complete course list of a run without course selection (plan deletion §5.1)
        self._course_dirs = {}
        self._texts = {}

    def sync(self, environment):
        u = environment
        now = self.now or datetime.now(UTC)
        s = Session(u, self.clock)
        self.confirmed_files = {}
        self.pending_files = {}
        self.readings = {}
        self.events_plan = None
        self.listing = None
        self._texts = {}
        self._unparsed = {}
        try:
            s.login()
        except _EXPECTED as exc:
            code = _error(exc)
            u.context.abort(code)
            _log_error(u, exc, code)
            return [_area('panda:course-list', code)]
        state = status.load(u.storage)
        try:
            course_list = read_courses(s)
        except _EXPECTED as exc:
            code = _error(exc)
            _log_error(u, exc, code)
            return [_area('panda:course-list', code)]
        areas = [_area('panda:course-list', None if course_list.complete else ErrorCode.COURSE_LIST_INCOMPLETE)]
        if course_list.complete and not course_list.courses and 'panda:course-list:courses' not in state.health:
            # D286 (2): without a baseline an empty course list is no legitimate empty inventory
            u.log.event(level='error', source='panda', error=ErrorCode.COURSE_LIST_INCOMPLETE, comparison='minimum')
            areas = [_area('panda:course-list', ErrorCode.COURSE_LIST_INCOMPLETE)]
        destinations = {}
        frequency = Counter(k.shortname for k in course_list.courses)
        # C must also recognize excluded courses to discard their ICS events.
        short_names = {k.shortname:k.id for k in course_list.courses if frequency[k.shortname] == 1}
        courses = course_list.courses
        if self.course is not None:
            if not course_list.complete:
                return areas
            courses = tuple(k for k in courses if k.id == self.course)
            if not courses:
                return [*areas, _area('panda:course-selection', ErrorCode.COURSE_UNKNOWN)]
        semesters = {k.id: attribution(k, boundaries=self.boundaries) for k in course_list.courses}
        if course_list.complete:  # DS-R4: in progress and semester of a listed course only from this list
            for k in course_list.courses:
                if str(k.id) in state.courses:
                    state.courses[str(k.id)].update(inprogress=k.inprogress, semester=semesters[k.id],
                                                    shortname=k.shortname)
        if self.course is None:
            courses = self._window(u, course_list, semesters, now)
            if areas[0].status is AreaStatus.COMPLETE:
                today = berlin_date(now)
                self.listing = CourseListing(
                    frozenset(k.id for k in course_list.courses), frozenset(k.id for k in courses),
                    oldest_in_window(today, semesters=self.semesters, boundaries=self.boundaries))
        # Course folders of the whole course list: equal names get a counter by course ID (plan readability §5.3).
        try:
            self._course_dirs = course_dirs(u.storage, state.manifest, [
                (k, semesters[k.id]) for k in course_list.courses])
        except PathInvalid:
            self._course_dirs = {}  # each course then names itself and fails alone
        for course in courses:
            if u.context.aborted is not None:
                areas.append(_area(f'panda:course:{course.id}', u.context.aborted))
                continue
            try:
                path, new_items = self._course(s, course, state, now)
                areas.extend(new_items)
                if path is not None:
                    destinations[course.id] = path
            except _EXPECTED as exc:
                code = _error(exc)
                if course.id in self._unparsed:
                    self._unparsed[course.id] = replace(self._unparsed[course.id], complete=False)
                _log_error(u, exc, code, ids=[course.id])
                areas.extend(_area(f'panda:{part}:{course.id}', code) for part in ('course', 'grades', 'announcements'))
            # E persists its own file state; do not overwrite its changes.
            current = status.load(u.storage)
            current.courses.update(state.courses)
            state = current
        ics, months = self._calendar(s, state, now)
        # Encoding happens in the encoding service; here only queue, service and reports of the evaluated courses.
        areas.append(encoding.encoding_state(u, set(self.confirmed_files), pilot=self.course is not None))
        unparsed = PandaEventsRaw(ics, now, months, now, tuple(self._unparsed.values()))
        plan = events.prepare_panda(u, unparsed, PandaDestinations(destinations, short_names, self.boundaries), now=now)
        if self.course is not None:
            # Discarded foreign course events are still unread in the later full run.
            plan = replace(plan, fetches={k:v for k,v in plan.fetches.items() if k != 'panda-month-view'})
        current = status.load(u.storage)
        current.courses.update(state.courses)
        self.events_plan = plan
        areas.extend(events.write_panda(u, plan, current, complete=plan.complete, delete=frozenset()))
        self._activity_texts(u, current, destinations)
        status.save(u.storage, current)
        return areas

    def _window(self, u, course_list, semesters, now):
        """Plan operator-config §3.2 (D170, D171, D214): only courses in the window; nothing else changes."""
        today = berlin_date(now)
        selected = []
        for course in course_list.courses:
            if in_scope(course, semesters[course.id], today=today, semesters=self.semesters, extra=self.extra,
                        boundaries=self.boundaries):
                selected.append(course)
            else:
                u.log.event(level='info', source='panda', step='course_skipped', comparison='outside_window',
                            ids=[course.id])
        if course_list.complete:
            listed = {k.id for k in course_list.courses}
            for course_id in sorted(self.extra - listed):
                u.log.event(level='warning', source='panda', step='extra_course', error=ErrorCode.COURSE_UNKNOWN,
                            ids=[course_id])
        return tuple(selected)

    def _activity_texts(self, u, state, destinations):
        """After the events step: activity instructions with the deadlines of the valid inventory (§6.6).

        A blocked inventory keeps the last written files until the next complete run.
        """
        for course_id, texts in self._texts.items():
            if course_id not in destinations:
                continue
            inventory = read_inventory(u.storage, f'course-{course_id}', destinations[course_id]/events.EVENTS)
            if inventory.status == 'locked':
                continue
            try:
                write_activity_texts(u, state, texts, inventory.events)
            except _EXPECTED as exc:
                _log_error(u, exc, _error(exc), ids=[course_id])

    def _course(self, s, course, state, now):
        u = s.u
        semester = attribution(course, boundaries=self.boundaries)
        entry = {**state.courses.get(str(course.id), {}), 'semester':semester, 'shortname':course.shortname,
                   'inprogress':course.inprogress, 'role':Role.UNCLEAR.value}
        state.courses[str(course.id)] = entry
        (raw,) = s.ajax([('core_courseformat_get_state', {'courseid':course.id})])
        structure = structure_of(raw, course.id)
        role = check_role(s, structure)
        entry['role'] = role.role.value
        if role.role == Role.TEACHING:  # intentional skip (D54): no error code (plan ops-diagnostics §4.5)
            u.log.event(level='info', source='panda', step='course_skipped',
                          comparison=ErrorCode.ROLE_TEACHING.value, ids=[course.id])
            return None, []
        if role.role != Role.STUDENT:
            u.log.event(level='warning', source='panda', step='course_skipped', error=ErrorCode.ROLE_UNCLEAR,
                          ids=[course.id])
            return None, [_area(f'panda:course:{course.id}', ErrorCode.ROLE_UNCLEAR)]
        self._unparsed[course.id] = CourseEventsRaw(course.id, False, frozenset(), frozenset(), s.profile_timezone, (), now)
        page = s.page(f'/course/view.php?id={course.id}', 'course', course=course.id, moved=True)
        if isinstance(page, Moved):
            if not _single_activity(page.url, structure):
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
            page = None  # §4.4: no course page texts; the role proof was P13
        if page is not None and page.select_one('form.editmode-switch-form'):
            u.context.set_role(course.id, Role.TEACHING)
            entry['role'] = Role.TEACHING.value
            self._unparsed.pop(course.id)
            u.log.event(level='info', source='panda', step='course_skipped', comparison=ErrorCode.ROLE_TEACHING.value,
                          ids=[course.id])
            return None, []
        skips = Skips(u, course.id)  # plan moodle-coverage §3 (D234): an unknown element skips only itself
        page = BeautifulSoup('', 'html.parser') if page is None else _section_pages(s, course.id, structure, page, skips)
        payload = []
        for a in structure.activities:
            try:
                payload.extend(date_lines(page.select_one(f'#module-{a.id}'), a.id, a.module, a.name, Page.COURSE))
            except ELEMENT_ERRORS as exc:
                skips.skip('activity_dates', exc, a.id)
        payload = tuple(payload)
        self._unparsed[course.id] = replace(self._unparsed[course.id], cmids=structure.cmids, payload=payload)
        destinations = paths_for(u.storage, course, semester, structure, state.manifest,
                                 self._course_dirs.get(course.id))
        pages, announcements, reviews = {}, [], {}
        review_error = None
        attempts_valid = role.attempts_valid or not any(a.module == 'quiz' for a in structure.activities)
        if not attempts_valid:
            # §3.4 Q: an invalid P11 reply gives no P12 in this course; existing reviews stay (D40)
            review_error = ErrorCode.REVIEW_UNKNOWN
            u.log.event(level='error', source='panda', step=REVIEW_STEP, error=review_error,
                        comparison='attempts_unknown', ids=[course.id])
        inventory = read_inventory(u.storage, f'course-{course.id}', destinations.course/events.EVENTS)
        known_events = inventory.events if inventory.status == 'valid' else ()
        for a in structure.activities:
            if a.module == 'label':
                continue
            if not a.has_url and a.module in OWN_PAGE:
                if a.module == 'folder' and page.select_one(f'#module-{a.id} .activity-altcontent .foldertree'):
                    pages[a.id] = ActivityPage(None)  # D236: read from the course page (not kept in the deletion)
                    continue
                # D255: without `url` the page is not proven absent; skipped like an unknown page
                missing = PandaError(ErrorCode.STRUCTURE_DEVIATION)
                if a.module == 'forum':
                    skips.skip('announcements', missing, a.id)
                    skips.activities.add(a.id)
                    announcements = None
                else:
                    skips.skip('activity_page', missing, a.id)
                continue
            if a.module == 'forum':
                try:
                    found = read_forum(s, course.id, a.id, destinations.course, skips)
                except ELEMENT_ERRORS as exc:
                    skips.skip('announcements', exc, a.id)
                    skips.activities.add(a.id)  # MCR-R4: its instructions.md (a note of a general forum) stays
                    announcements = None  # unknown in this run: nothing of the announcements changes (§3.3)
                    continue
                if not found.news:  # D230: another kind of forum is not mirrored
                    pages[a.id] = unsupported(u, course.id, a)
                elif announcements is not None:
                    announcements.extend(found.announcements)
                continue
            if a.module == 'assign':
                if a.id not in role.a1:  # D460: an intentional skip, the reason in `comparison`
                    u.log.event(level='info', source='panda', step='assignment_skipped',
                                comparison=role.a1_skipped[a.id], ids=[course.id, a.id])
                    continue
                u.context.set_a1(a.id)
            try:
                result = read_activity(s, a, course.id, destinations.activities[a.id], skips)
            except ELEMENT_ERRORS as exc:
                skips.skip('book' if a.module == 'book' else 'activity_page', exc, a.id)
                continue
            pages[a.id] = result
            if a.module == 'quiz' and attempts_valid:
                try:
                    reviews[a.id] = quiz_reviews(s, course.id, a.id, role, state, payload, known_events)
                except PandaError as exc:
                    # an unknown review page skips this quiz only; the course is written but incomplete (F3)
                    if exc.error != ErrorCode.REVIEW_UNKNOWN:
                        raise
                    reviews[a.id], review_error = None, ErrorCode.REVIEW_UNKNOWN
            if result.assignment_page:
                old = self._unparsed[course.id]
                self._unparsed[course.id] = replace(old, assignment_pages=old.assignment_pages|{a.id}, payload=old.payload+result.payload)
        self._unparsed[course.id] = replace(self._unparsed[course.id], complete=not skips.dates)
        # Plan operator-config §5a (D217): single-file activities and the final paths, before any output.
        destinations, pages = flatten(u, state, course, semester, structure, destinations, page, pages, known_events,
                                      role.rows, self._course_dirs.get(course.id), frozenset(skips.activities))
        drafts, review_links = review_drafts(u, state, course, structure, destinations, reviews)
        links, self._texts[course.id] = write_course(
            u, course, semester, structure, destinations, page, pages, role.rows,
            None if announcements is None else tuple(announcements), state, skips, now=now)
        if reviews:
            u.log.event(level='info', source='panda', metric='reviews_written',
                        value=sum(len(q.reviews) for q in reviews.values() if q is not None), ids=[course.id])
            u.log.event(level='info', source='panda', metric='reviews_unchanged',
                        value=sum(len(q.unchanged) for q in reviews.values() if q is not None), ids=[course.id])
        status.save(u.storage, state)
        # D151: before the downloads, so that an own file of the same name gets its clean name (review round 2, F10)
        drop_not_own_files(u, state, course.id, frozenset(i for i, page in pages.items() if page.assignment_page))
        result = media.process((*links, *review_links), u)
        write_reviews(u, drafts, result.files)  # after the downloads: links to the files of this run (D156)
        self.confirmed_files[course.id] = set(result.files)
        self.pending_files[course.id] = set(result.pending)
        u.log.event(level='info', source='panda', metric='activities', value=len(structure.activities), ids=[course.id])
        if skips.not_loaded:  # plan moodle-coverage §6.4 (D238): file links of components that P7 does not allow
            u.log.event(level='info', source='panda', metric='file_links_not_loaded', value=skips.not_loaded,
                        ids=[course.id])
        code = None if result.complete else next(iter(result.error), ErrorCode.DOWNLOAD_INCOMPLETE)
        code = skips.first or code or review_error  # §3.5: the first cause of a skipped element first
        # plan deletion §3.3 with D234: a skipped element keeps its area incomplete, which then deletes nothing
        self.readings[course.id] = self._reading(u, state, course, structure, destinations, pages, drafts,
                                                 announcements, result, complete=code is None)
        return destinations.course, [_area(f'panda:course:{course.id}', code), _area(f'panda:grades:{course.id}'),
                            _area(f'panda:announcements:{course.id}', skips.announcements)]

    def _reading(self, u, state, course, structure, destinations, pages, drafts, announcements, result, *, complete):
        """Plan deletion §3.3. `kept`: the folder of every activity whose page this run did not read on purpose
        (assignment behind the A1 gate, D39; D300), and every review of the course this run did not load again
        (D155)."""
        root = u.storage.root
        rel = lambda path: path.relative_to(root).as_posix()
        kept = {rel(destinations.activities[a.id]) for a in structure.activities
                if a.module not in ('label', 'forum') and a.id not in pages and a.id in destinations.activities}
        loaded = {d.attempt for d in drafts}
        for attempt, entry in status.load(u.storage).manifest['reviews'].items():
            if entry['course'] == course.id and int(attempt) not in loaded:
                kept |= {entry['path'], entry['path'].removesuffix('.md')}
        seen = frozenset(rel(p) for p in (*result.files, *result.pending))
        return CourseReading(course.id, complete, frozenset(t.id for t in structure.topics),
                             frozenset(a.id for a in structure.activities), seen, frozenset(kept),
                             None if announcements is None else frozenset(a.id for a in announcements),
                             {'sections': len(structure.topics),
                              'activities': sum(a.module != 'label' for a in structure.activities),
                              'files': len(seen)})

    def _calendar(self, s, state, now):
        ics, months = None, None
        if s.u.context.aborted is not None:
            return ics, months
        try:
            ics = s.calendar_ics()
        except _EXPECTED as exc:
            _log_error(s.u, exc, _error(exc))
        if s.u.context.aborted is not None:
            return ics, months
        try:
            last = state.fetches.get('panda-month-view', {}).get('fetched')
            last = datetime.fromisoformat(last) if last else None
            semester = semester_of(now.date(), self.boundaries)
            boundary = next((g.begin for g in self.boundaries if g.name == semester), None)
            if boundary is None:
                boundary = date(int(semester[2:6]), 10 if semester.startswith('WS') else 4, 1)
            numbers = months_to_read(last, boundary, now)
            payload = s.ajax([('core_calendar_get_calendar_monthly_view', {
                'year':year, 'month':month, 'day':1, 'courseid':1, 'includenavigation':False, 'mini':False})
                for year,month in numbers])
            months = dict(zip(numbers, payload))
        except (*_EXPECTED, ValueError, TypeError):
            s.u.log.event(level='error', source='panda', error=ErrorCode.MONTH_VIEW_UNKNOWN)
        return ics, months
