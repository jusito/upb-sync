"""A PANDA course with real downloads for runs that move files (plan operator-config OC10, OC19–OC24).

Course 980013 of `PandaScenario` gets the sections and activities of `set`: a `resource` either redirects to one
file (P5) or shows an HTML page with links; a `page` shows its HTML; the course page carries an optional course text
per activity (`.activity-altcontent`, P4). Files are served from `files` and every file request is recorded.
"""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from helpers.media_routes import range_route
from helpers.panda_routes import HOST, PANDA, PandaScenario, page
from helpers.testserver import Route
from upb_sync_core.net.client import PolicyClient
from upb_sync_core.net.context import Context
from upb_sync_core.net.transport import Transport
from upb_sync_core.storage.storage import Storage
from upb_sync.sources.panda import PandaSource

COURSE = 980013
NOW = datetime(2026, 10, 28, 10, tzinfo=UTC)
CONTEXT = '/pluginfile.php/960013'


def source(name, cmid=1):
    """The source path of a resource file."""
    return f'{CONTEXT}/mod_resource/content/{cmid}/{name}'


class MediaCourse:
    def __init__(self, panda, net):
        self.u, self.r = panda
        self.net = net
        self.scenario = PandaScenario(self.r, four=False)
        self.files: dict[str, bytes] = {}
        self.pages: dict[int, str] = {}  # cmid → HTML in #region-main (`page`, or `resource` without redirect)
        self.redirects: dict[int, str] = {}  # cmid → source path of the one file of a `resource`
        self.texts: dict[int, str] = {}  # cmid → course text on the course page
        self.dates: dict[int, str] = {}  # cmid → inner HTML of `.activity-dates` on the course page
        course_page, activity = self.scenario.course, self.scenario.activity
        self.r.server.routes[('GET', HOST, '/course/view.php')] = \
            lambda request: self._course(request) if self._id(request) == COURSE else course_page(request)
        for module in ('resource', 'page', 'folder'):
            self.r.server.routes[('GET', HOST, f'/mod/{module}/view.php')] = \
                lambda request, activity=activity: self._activity(request) or activity(request)

    @staticmethod
    def _id(request):
        return int(parse_qs(urlsplit(request.path).query)['id'][0])

    def set(self, sections):
        """`sections`: (section ID, title, [(cmid, name, module)][, parent section ID]) in order; a subsection sits in
        its parent's list as a delegate activity 99<section ID>."""
        rows = [(s[0], s[1], s[2], s[3] if len(s) > 3 else None) for s in sections]
        cms, out = [], []
        for sid, title, items, parent in rows:
            ids = [str(c) for c, _, _ in items] + [f'99{c}' for c, _, _, p in rows if p == sid]
            out.append({'id': str(sid), 'title': title, 'visible': True, 'cmlist': ids})
            cms += [{'id': str(c), 'name': n, 'module': m, 'sectionid': str(sid), 'uservisible': True}
                    for c, n, m in items]
        for sid, title, _, parent in rows:
            if parent is not None:
                cms.append({'id': f'99{sid}', 'name': title, 'module': 'subsection', 'sectionid': str(parent),
                            'uservisible': True, 'hasdelegatedsection': True, 'delegatesectionid': str(sid)})
        self.scenario.statuses[COURSE] = {
            'course': {'id': str(COURSE), 'editmode': False, 'sectionlist': [s['id'] for s in out]},
            'section': out, 'cm': cms}

    def serve(self, path, body, *, content_type='application/octet-stream'):
        """With ETag and Last-Modified: an unchanged file is revalidated by a GET whose body is not written."""
        self.files[path] = body
        self.r.server.routes[('GET', HOST, path)] = lambda request, path=path: (
            range_route(self.files[path], **{'Content-Type': content_type})(request)
            if path in self.files else Route(status=404))

    def _course(self, request):
        state = self.scenario.statuses[COURSE]
        html = ''
        for section in state['section']:
            html += f'<li class="section" data-id="{section["id"]}"><div class="summary">Abschnittstext</div>'
            for cmid in section['cmlist']:
                text = self.texts.get(int(cmid))
                html += f'<li class="activity" id="module-{cmid}">'
                if text is not None:
                    html += f'<div class="activity-altcontent">{text}</div>'
                if int(cmid) in self.dates:
                    html += f'<div class="activity-dates">{self.dates[int(cmid)]}</div>'
                html += '</li>'
            html += '</li>'
        return self.r.html(page('course', COURSE, content=html))

    def _activity(self, request):
        cmid = self._id(request)
        if cmid in self.redirects:
            return Route(status=303, header={'Location': PANDA + self.redirects[cmid]})
        if cmid in self.pages:
            module = urlsplit(request.path).path.split('/')[2]
            content = self.pages[cmid] if module == 'resource' else f'<div class="box generalbox">{self.pages[cmid]}</div>'
            return self.r.html(page(module, COURSE, cmid, content))
        return None

    def identities(self):
        """Every file below data/ of the course with (inode, mtime, bytes): a new download changes the inode."""
        data = self.u.storage.root / 'data'
        return {p.stat().st_ino: (p.relative_to(data).as_posix(), p.stat().st_mtime_ns, p.read_bytes())
                for p in data.rglob('*') if p.is_file() and p.name not in ('instructions.md', 'events.json',
                                                                          'events.md', 'grades.md')}

    def file_requests(self, start=0):
        return [r.path for r in self.net.server.requests[start:] if r.path.startswith('/pluginfile.php/')]

    def environment(self, root: Path | None = None, videos: bool = True):
        context = Context()
        client = PolicyClient(context, self.net.log, self.net.register, Transport(self.net.redirected))
        storage = self.u.storage if root is None else Storage(root, self.net.register, self.net.log)
        return replace(self.u, context=context, client=client, storage=storage, videos=videos)

    def run(self, root: Path | None = None, videos: bool = True):
        """One pilot run of the course, as `upb-sync --source panda --course 980013` runs it after the start;
        `videos`: SYNC_VIDEOS (plan env-options §F)."""
        from upb_sync.sources.panda.writing import recover_placement
        from upb_sync_core.storage import state as status
        u = self.environment(root, videos)
        u.storage.remove_temp_leftovers()
        if (u.storage.root / 'state' / status.PLACEMENT_FILE).exists():
            recover_placement(u.storage, status.load(u.storage))
        return PandaSource(course=COURSE, now=NOW).sync(u)
