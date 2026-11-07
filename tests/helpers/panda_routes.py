"""PANDA responses for the existing loopback test server; no real secrets."""

import json
import secrets
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from helpers.testserver import Route

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "panda"
HOST = "panda.uni-paderborn.de"
PANDA = "https://" + HOST


def page(type, course=None, cmid=None, content=""):
    bodyid = {"course": "course-view-topics", "grade": "grade-report-user-index",
              "login": "login-index", "courses": "my-index"}.get(type, f"mod-{type}-view")
    classes = f"course-{course}" if course else ""
    if cmid:
        classes += f" cmid-{cmid}"
    return f'<body id="page-{bodyid}" class="{classes}"><main id="region-main">{content}</main></body>'


class PandaRoutes:
    def __init__(self, server):
        self.server = server
        self.secrets = {n: secrets.token_hex(20 if n == "AUTHTOKEN" else 12)
                        for n in ("SESSKEY", "LOGINTOKEN", "AUTHTOKEN", "VIMP_KEY", "VIMP_KEY2", "VIMP_TOKEN")}
        self.functions = {}
        self.login_reply = None
        self.login_form = '<form id="login" method="post" action="/login/index.php"><input name="username"><input name="password"><input name="logintoken" value="<LOGINTOKEN>"><input name="anchor" value=""></form>'
        self.my = (FIXTURES/'html/my_courses.html').read_text()
        server.routes[("GET", HOST, "/login/index.php")] = self.login
        server.routes[("POST", HOST, "/login/index.php")] = lambda r: self.login_reply or Route(status=303, header={"Location": PANDA+"/login/index.php?testsession=999001"})
        server.routes[("GET", HOST, "/my/courses.php")] = lambda r: self.html(self.my)
        server.routes[("POST", HOST, "/lib/ajax/service.php")] = self.ajax
        months = [a['data'] for a in json.loads((FIXTURES.parent/'termine/panda_monate_batch.json').read_text())]
        self.functions["core_calendar_get_calendar_monthly_view"] = lambda a: next(
            (d for d in months if d['year']==a['year'] and d['month']==a['month']),
            {"year": a["year"], "month": a["month"], "weeks": []})
        server.routes[("GET", HOST, "/calendar/export.php")] = lambda r: self.html('<form><input name="sesskey" value="<SESSKEY>"></form>')
        server.routes[("POST", HOST, "/calendar/export.php")] = lambda r: Route(status=303, header={"Location": PANDA+"/calendar/export_execute.php?userid=999001&authtoken="+self.secrets["AUTHTOKEN"]+"&preset_what=all&preset_time=custom"})
        calendar = FIXTURES.parent / "termine" / "panda_export.ics"
        server.route("GET", HOST, "/calendar/export_execute.php", body=calendar.read_bytes())

    def replace(self, text):
        for key, value in self.secrets.items():
            text = text.replace("<"+key+">", value).replace("&lt;"+key+"&gt;", value)
        return text

    def html(self, text):
        return Route(body=self.replace(text).encode(), header={"Content-Type": "text/html; charset=utf-8"})

    def login(self, request):
        if "testsession" in parse_qs(urlsplit(request.path).query):
            return Route(status=303, header={"Location": PANDA+"/my/"})
        return self.html(page("login", content=self.login_form))

    def ajax(self, request):
        replies = []
        for call in json.loads(request.body):
            handler = self.functions[call["methodname"]]
            data = handler(call["args"]) if callable(handler) else handler
            replies.append(data if isinstance(data, dict) and "error" in data else {"error": False, "data": data})
        return Route(body=self.replace(json.dumps(replies)).encode())

    def get(self, path, text):
        self.server.routes[("GET", HOST, path)] = lambda r: self.html(text)


def view_url(module, cmid):
    """`url` of a cm in `get_state` (`state/cm.php`): every activity with its own page, never a label or a
    subsection (plan moodle-coverage §4.2, D236)."""
    return {} if module in ('label', 'subsection') else {'url': f'{PANDA}/mod/{module}/view.php?id={cmid}'}


def with_view_urls(state):
    """`url` as Moodle sends it, for every cm without one: the redacted `get_state` samples lost it with the other
    unknown fields, and the scenarios of older tests never had it."""
    for cm in state['cm']:
        cm.update(view_url(cm['module'], cm['id']) if 'url' not in cm else {})
    return state


def coverage_course(scenario, course_page='kurs_abdeckung'):
    """Course 980013 as the synthetic coverage course (plan moodle-coverage §9): `get_state` from
    `ajax/state_abdeckung.json`, its course page from `html/<course_page>.html`, its section pages from
    `html/abschnitt_<n>.html`; returns the route table of the section pages (section ID → file name)."""
    r = scenario.r
    scenario.statuses[980013] = json.loads((FIXTURES/'ajax/state_abdeckung.json').read_text())
    scenario.exact.add(980013)
    original = scenario.course
    files = {9700402: 'abschnitt_2', 9700403: 'abschnitt_3'}

    def course(request):
        if parse_qs(urlsplit(request.path).query)['id'] == ['980013']:
            return r.html((FIXTURES/'html'/f'{course_page}.html').read_text())
        return original(request)

    def section(request):
        name = files.get(int(parse_qs(urlsplit(request.path).query)['id'][0]))
        return r.html((FIXTURES/'html'/f'{name}.html').read_text()) if name else Route(status=404)
    activity = scenario.activity

    def forum(request):  # the general forum of the course (D230)
        if parse_qs(urlsplit(request.path).query)['id'] == ['9900409']:
            return r.html((FIXTURES/'html/forum_allgemein.html').read_text())
        return activity(request)
    r.server.routes[('GET', HOST, '/course/view.php')] = course
    r.server.routes[('GET', HOST, '/course/section.php')] = section
    r.server.routes[('GET', HOST, '/mod/forum/view.php')] = forum
    r.server.routes[('GET', HOST, '/mod/book/tool/print/index.php')] = lambda request: r.html(
        (FIXTURES/'html/book_print.html').read_text())
    return files


def ajax_calls(server):
    return [a for r in server.requests if r.path.startswith('/lib/ajax/') for a in json.loads(r.body)]


class PandaScenario:
    """Synthetically reconstructed consistent run; real snapshot deviations stay separate."""

    def __init__(self, routes, *, four=True, subtopics=False):
        self.r = routes
        timeline = json.loads((FIXTURES/'ajax/timeline.json').read_text())['courses'][0]
        self.courses = {980011: timeline,
                      980013: {'id':980013,'shortname':'Langzeitkurs','fullname':'Zweiter Kurs','startdate':0}}
        if four:
            self.courses.update({980012:{'id':980012,'shortname':'Tutor','fullname':'Tutor','startdate':0},
                               980090:{'id':980090,'shortname':'Unklar','fullname':'Unklar','startdate':0}})
        self.roles = {980012:'teaching',980090:'unclear'}
        self.statuses = {}
        self.graded = set()
        self.grade_value = '10'
        self.assign_payload = True
        self.course_page_editmode = set()
        self.news = {}
        self.updates = {}
        self.activity_dates = {}  # cmid → inner HTML of `.activity-dates` on the course page (default: „Fällig“)
        self.grade_cells = {}  # cmid → extra cells of its P13 row (e.g. range, rank, weight)
        self.feedback = {}  # cmid → feedback of its P13 row instead of „Feedback“
        for kid in self.courses:
            cms = [('page',9900001),('assign',9900023),('quiz',9900003),('workshop',9900004),('label',9900061)] if kid == 980011 else [('page',9900045)]
            if kid not in (980011,980013):
                cms = []
            sid = 9700010+kid
            self.statuses[kid] = {'course':{'id':str(kid),'editmode':False,'sectionlist':[str(sid)]},
                'section':[{'id':str(sid),'title':'Abschnitt','visible':True,'cmlist':[str(cmid) for _,cmid in cms]}],
                'cm':[{'id':str(cmid),'name':f'Aktivität {n}','module':mod,'sectionid':str(sid),'uservisible':True} for n,(mod,cmid) in enumerate(cms,1)]}
        if subtopics:
            self.statuses[980011] = json.loads((FIXTURES/'ajax/state_unterabschnitte.json').read_text())
        routes.functions['core_course_get_enrolled_courses_by_timeline_classification'] = lambda a: {'courses':list(self.courses.values()) if a['offset']==0 else [],'nextoffset':50}
        self.exact = set()  # courses whose `get_state` is sent as it is; the others get `url` (with_view_urls)
        routes.functions['core_courseformat_get_state'] = lambda a: json.dumps(
            self.statuses[a['courseid']] if a['courseid'] in self.exact else with_view_urls(self.statuses[a['courseid']]))
        routes.functions['core_course_check_updates'] = self.check_updates
        routes.functions['core_user_get_user_preferences'] = lambda a: {'preferences':[{'name':a['name'],'value':'0' if a['name']=='forum_useexperimentalui' else '1'}],'warnings':[]}
        routes.functions['mod_forum_get_discussion_posts'] = lambda a: self.news[a['discussionid']]
        routes.server.routes[('GET',HOST,'/grade/report/user/index.php')] = self.grade
        routes.server.routes[('GET',HOST,'/course/view.php')] = self.course
        for module_name in ('page','assign','folder','resource','url','vimp','forum'):
            routes.server.routes[('GET',HOST,f'/mod/{module_name}/view.php')] = self.activity

    def check_updates(self, a):
        return {'instances':[{'id':cm['id'],'updates':self.updates.get(cm['id'], [{'name':'grades','itemids':[920001]}] if cm['id'] in self.graded else [])} for cm in a['tocheck']],'warnings':[]}

    def grade(self, request):
        kid = int(parse_qs(urlsplit(request.path).query)['id'][0])
        role = self.roles.get(kid)
        if role == 'teaching':
            html = '<div class="zero-state"></div>'
        elif role == 'unclear':
            html = '<p>Zugriff unbekannt</p>'
        else:
            html = '<table class="user-grade">'+''.join(
                f'<tr><th class="column-itemname" id="row_{int(c["id"]) + 1000}_77"><a href="{PANDA}/mod/{c["module"]}/view.php?id={c["id"]}">Aktivität</a></th><td class="column-grade">{self.grade_value if int(c["id"]) in self.graded else "-"}</td><td class="column-feedback">{self.feedback.get(int(c["id"]), "Feedback") if int(c["id"]) in self.graded else ""}</td>{self.grade_cells.get(int(c["id"]), "")}</tr>'
                for c in self.statuses[kid]['cm'] if c['module'] in ('assign','quiz'))+'</table>'
        return self.r.html(page('grade',kid,content=html))

    def course(self, request):
        kid = int(parse_qs(urlsplit(request.path).query)['id'][0])
        state = self.statuses[kid]
        html = '<form class="editmode-switch-form"></form>' if kid in self.course_page_editmode else ''
        for section in state['section']:
            if not section.get('visible',True):
                continue
            html += f'<li class="section" data-id="{section["id"]}"><div class="summary">Abschnittstext</div>'
            for cmid in section['cmlist']:
                cm = next(c for c in state['cm'] if c['id']==cmid)
                if not cm.get('uservisible',True):
                    continue
                html += f'<li class="activity" id="module-{cmid}">'
                if cm['module']=='label':
                    html += '<div class="activity-altcontent"><p>Labeltext</p></div>'
                if cm['module'] in ('quiz','workshop','assign'):
                    dates = self.activity_dates.get(int(cmid), '<div><strong>Fällig:</strong> Montag, 19. Oktober 2026, 11:00</div>')
                    html += f'<div class="activity-dates">{dates}</div>'
                html += '</li>'
            html += '</li>'
        return self.r.html(page('course',kid,content=html))

    def activity(self, request):
        mod = urlsplit(request.path).path.split('/')[2]
        cmid = int(parse_qs(urlsplit(request.path).query)['id'][0])
        kid = next(k for k,s in self.statuses.items() if any(int(c['id'])==cmid for c in s['cm']))
        if mod == 'resource':
            return Route(status=303,header={'Location':PANDA+f'/pluginfile.php/960001/mod_resource/content/0/datei{cmid}.pdf'})
        if mod == 'url':  # with redirect=1 (moodle-coverage D241)
            return Route(status=303,header={'Location':'https://example.org/ziel'})
        html = '<div class="box generalbox"><p>Seitentext</p></div>'
        if mod == 'assign':
            html = '<div id="intro">Aufgabentext</div><div class="submissionstatustable"><table><tr><th>Abgabestatus</th><td>Keine Abgabe</td></tr></table></div>'
            if self.assign_payload:
                html += '<div class="activity-dates"><div><strong>Öffnet:</strong> Montag, 12. Oktober 2026, 11:00</div><div><strong>Letzte Abgabemöglichkeit:</strong> Montag, 26. Oktober 2026, 11:00</div></div>'
        elif mod == 'folder':
            html = '<div class="foldertree"></div>'
        elif mod == 'vimp':
            html = '<iframe src="https://videos.uni-paderborn.de/media/embed?key=<VIMP_KEY>&amp;token=<VIMP_TOKEN>"></iframe>'
        elif mod == 'forum':
            html = '<div class="forum-no-discussions"></div>'
        text = page(mod,kid,cmid,html)
        if mod == 'forum':
            text = text.replace('class="course-','class="forumtype-news course-')
        return self.r.html(text)
