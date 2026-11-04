"""Read PANDA, write complete courses and serve the merged C/E contracts."""

from dataclasses import replace
from datetime import UTC, date, datetime
from collections import Counter

from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import Area, AreaStatus
from upb_sync_core.media import encoding
from upb_sync.media import sync as media
from upb_sync_core.net.response import ResponseTooLarge, NetError
from upb_sync_core.net.context import Role
from upb_sync.sources.panda.activities import read_activity
from upb_sync.sources.panda.announcements import read_forum
from upb_sync.sources.panda.course_list import read_courses
from upb_sync.sources.panda.role import check_role
from upb_sync.sources.panda.writing import paths_for, write_course
from upb_sync.sources.panda.pages import PandaError, date_lines
from upb_sync.sources.panda.semester import zuordnung
from upb_sync.sources.panda.session import NET_ERROR, Session
from upb_sync.sources.panda.structure import check_course_page, structure_of
from upb_sync_core.events import months_to_read
from upb_sync_core.events import panda as cal_events
from upb_sync_core.events.panda import CourseEventsRaw, PandaEventsRaw, PandaDestinations, Page
from upb_sync_core.events.semester import semester_of

_EXPECTED = (PandaError, *NET_ERROR, OSError, SecretInOutput, PathInvalid)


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


def _area(name, error=None):
    return Area(name, AreaStatus.INCOMPLETE if error else AreaStatus.COMPLETE, error)


class PandaSource:
    name = "panda"
    needs_credentials = True

    def __init__(self, *, course_options=None, boundaries=(), now=None, kurs=None):
        self.kurs = kurs
        self.course_options = course_options or {}
        self.boundaries = tuple(boundaries)
        self.now = now
        self.confirmed_files = {}
        self.pending_files = {}

    def sync(self, environment):
        u = environment
        now = self.now or datetime.now(UTC)
        s = Session(u)
        self.confirmed_files = {}
        self.pending_files = {}
        self._unparsed = {}
        try:
            s.login()
        except _EXPECTED as exc:
            code = _error(exc)
            u.context.abort(code)
            u.log.event(level='error', source='panda', error=code)
            return [_area('panda:kursliste', code)]
        state = status.load(u.storage)
        try:
            course_list = read_courses(s)
        except _EXPECTED as exc:
            code = _error(exc)
            u.log.event(level='error', source='panda', error=code)
            return [_area('panda:kursliste', code)]
        areas = [_area('panda:kursliste', None if course_list.complete else ErrorCode.COURSE_LIST_INCOMPLETE)]
        destinations = {}
        frequency = Counter(k.shortname for k in course_list.kurse)
        # C must also recognize excluded courses to discard their ICS events.
        short_names = {k.shortname:k.id for k in course_list.kurse if frequency[k.shortname] == 1}
        kurse = course_list.kurse
        if self.kurs is not None:
            if not course_list.complete:
                return areas
            kurse = tuple(k for k in kurse if k.id == self.kurs)
            if not kurse:
                return [*areas, _area('panda:kursauswahl', ErrorCode.COURSE_UNKNOWN)]
        for kurs in kurse:
            if u.context.aborted is not None:
                areas.append(_area(f'panda:kurs:{kurs.id}', u.context.aborted))
                continue
            try:
                path, new_items = self._course(s, kurs, state, now)
                areas.extend(new_items)
                if path is not None:
                    destinations[kurs.id] = path
            except _EXPECTED as exc:
                code = _error(exc)
                if kurs.id in self._unparsed:
                    self._unparsed[kurs.id] = replace(self._unparsed[kurs.id], complete=False)
                u.log.event(level='error', source='panda', error=code, ids=[kurs.id])
                areas.extend(_area(f'panda:{part}:{kurs.id}', code) for part in ('kurs', 'bewertungen', 'ankuendigungen'))
            if not u.dry_run:
                # E persists its own file state; do not overwrite its changes.
                current = status.load(u.storage)
                current.kurse.update(state.kurse)
                state = current
        ics, months = self._calendar(s, state, now)
        # Encoding happens in the encoding service; here only queue, service and reports of the evaluated courses.
        areas.append(encoding.encoding_state(u, set(self.confirmed_files), pilot=self.kurs is not None))
        unparsed = PandaEventsRaw(ics, now, months, now, tuple(self._unparsed.values()))
        plan = cal_events.prepare_panda(u, unparsed, PandaDestinations(destinations, short_names, self.boundaries), now=now)
        if self.kurs is not None:
            # Discarded foreign course events are still unread in the later full run.
            plan = replace(plan, abrufe={k:v for k,v in plan.abrufe.items() if k != 'panda-monatsansicht'})
        current = status.load(u.storage) if not u.dry_run else state
        current.kurse.update(state.kurse)
        areas.extend(cal_events.write_panda(u, plan, current, complete=plan.complete, delete=frozenset()))
        if not u.dry_run:
            status.save(u.storage, current)
        return areas

    def _course(self, s, kurs, state, now):
        u = s.u
        semester = zuordnung(kurs, self.course_options.get(kurs.id), boundaries=self.boundaries)
        entry = {**state.kurse.get(str(kurs.id), {}), 'semester':semester, 'shortname':kurs.shortname,
                   'inprogress':kurs.inprogress, 'rolle':Role.UNCLEAR.value}
        state.kurse[str(kurs.id)] = entry
        (raw,) = s.ajax([('core_courseformat_get_state', {'courseid':kurs.id})])
        structure = structure_of(raw, kurs.id)
        role = check_role(s, structure)
        entry['rolle'] = role.role.value
        if role.role == Role.TEACHING:  # intentional skip (D54): no error code (plan ops-diagnostics §4.5)
            u.log.event(level='info', source='panda', step='course_skipped',
                          comparison=ErrorCode.ROLE_TEACHING.value, ids=[kurs.id])
            return None, []
        if role.role != Role.STUDENT:
            u.log.event(level='warning', source='panda', step='course_skipped', error=ErrorCode.ROLE_UNCLEAR,
                          ids=[kurs.id])
            return None, [_area(f'panda:kurs:{kurs.id}', ErrorCode.ROLE_UNCLEAR)]
        self._unparsed[kurs.id] = CourseEventsRaw(kurs.id, False, frozenset(), frozenset(), s.profile_timezone, (), now)
        page = s.page(f'/course/view.php?id={kurs.id}', 'kurs', kurs=kurs.id)
        if page.select_one('form.editmode-switch-form'):
            u.context.set_role(kurs.id, Role.TEACHING)
            entry['rolle'] = Role.TEACHING.value
            self._unparsed.pop(kurs.id)
            u.log.event(level='info', source='panda', step='course_skipped', comparison=ErrorCode.ROLE_TEACHING.value,
                          ids=[kurs.id])
            return None, []
        check_course_page(structure, page)
        payload = tuple(d for a in structure.activities for d in date_lines(
            page.select_one(f'#module-{a.id}'), a.id, a.module, a.name, Page.COURSE))
        self._unparsed[kurs.id] = replace(self._unparsed[kurs.id], cmids=structure.cmids, payload=payload)
        destinations = paths_for(u.storage, kurs, semester, structure)
        pages, announcements = {}, []
        for a in structure.activities:
            if a.module == 'label':
                continue
            if a.module == 'forum':
                announcements.extend(read_forum(s, kurs.id, a.id, destinations.kurs))
                continue
            if a.module == 'assign':
                if a.id not in role.a1:
                    continue
                u.context.set_a1(a.id)
            result = read_activity(s, a, kurs.id, destinations.activities[a.id])
            pages[a.id] = result
            if result.assignment_page:
                old = self._unparsed[kurs.id]
                self._unparsed[kurs.id] = replace(old, assignment_pages=old.assignment_pages|{a.id}, payload=old.payload+result.payload)
        self._unparsed[kurs.id] = replace(self._unparsed[kurs.id], complete=True)
        links = write_course(u, kurs, semester, structure, destinations, page, pages,
                             role.grades, tuple(announcements), state)
        entry['pfad'] = str(destinations.kurs.relative_to(u.storage.root))
        if not u.dry_run:
            status.save(u.storage, state)
        result = media.process(links, u)
        self.confirmed_files[kurs.id] = set(result.dateien)
        self.pending_files[kurs.id] = set(result.pending)
        u.log.event(level='info', source='panda', metric='activities', value=len(structure.activities), ids=[kurs.id])
        code = None if result.complete else next(iter(result.error), ErrorCode.DOWNLOAD_INCOMPLETE)
        return destinations.kurs, [_area(f'panda:kurs:{kurs.id}', code), _area(f'panda:bewertungen:{kurs.id}'),
                            _area(f'panda:ankuendigungen:{kurs.id}')]

    def _calendar(self, s, state, now):
        ics, months = None, None
        if s.u.context.aborted is not None:
            return ics, months
        try:
            ics = s.calendar_ics()
        except _EXPECTED as exc:
            s.u.log.event(level='error', source='panda', error=_error(exc))
        if s.u.context.aborted is not None:
            return ics, months
        try:
            last = state.abrufe.get('panda-monatsansicht', {}).get('abgerufen')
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
