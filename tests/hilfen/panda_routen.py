"""PANDA-Antworten für den bestehenden Loopback-Testserver; keine echten Secrets."""

import json
import secrets
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from hilfen.testserver import Route

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "panda"
HOST = "panda.uni-paderborn.de"
PANDA = "https://" + HOST


def seite(typ, kurs=None, cmid=None, inhalt=""):
    bodyid = {"kurs": "course-view-topics", "grade": "grade-report-user-index",
              "login": "login-index", "courses": "my-index"}.get(typ, f"mod-{typ}-view")
    classes = f"course-{kurs}" if kurs else ""
    if cmid:
        classes += f" cmid-{cmid}"
    return f'<body id="page-{bodyid}" class="{classes}"><main id="region-main">{inhalt}</main></body>'


class PandaRouten:
    def __init__(self, server):
        self.server = server
        self.secrets = {n: secrets.token_hex(20 if n == "AUTHTOKEN" else 12)
                        for n in ("SESSKEY", "LOGINTOKEN", "AUTHTOKEN", "VIMP_KEY", "VIMP_TOKEN")}
        self.funktionen = {}
        self.login_antwort = None
        self.login_formular = '<form id="login" method="post" action="/login/index.php"><input name="username"><input name="password"><input name="logintoken" value="<LOGINTOKEN>"><input name="anchor" value=""></form>'
        self.my = (FIXTURES/'html/my_courses.html').read_text()
        server.routen[("GET", HOST, "/login/index.php")] = self.login
        server.routen[("POST", HOST, "/login/index.php")] = lambda r: self.login_antwort or Route(status=303, header={"Location": PANDA+"/login/index.php?testsession=999001"})
        server.routen[("GET", HOST, "/my/courses.php")] = lambda r: self.html(self.my)
        server.routen[("POST", HOST, "/lib/ajax/service.php")] = self.ajax
        monate = [a['data'] for a in json.loads((FIXTURES.parent/'termine/panda_monate_batch.json').read_text())]
        self.funktionen["core_calendar_get_calendar_monthly_view"] = lambda a: next(
            (d for d in monate if d['year']==a['year'] and d['month']==a['month']),
            {"year": a["year"], "month": a["month"], "weeks": []})
        server.routen[("GET", HOST, "/calendar/export.php")] = lambda r: self.html('<form><input name="sesskey" value="<SESSKEY>"></form>')
        server.routen[("POST", HOST, "/calendar/export.php")] = lambda r: Route(status=303, header={"Location": PANDA+"/calendar/export_execute.php?userid=999001&authtoken="+self.secrets["AUTHTOKEN"]+"&preset_what=all&preset_time=custom"})
        kalender = FIXTURES.parent / "termine" / "panda_export.ics"
        server.route("GET", HOST, "/calendar/export_execute.php", body=kalender.read_bytes())

    def ersetze(self, text):
        for key, value in self.secrets.items():
            text = text.replace("<"+key+">", value).replace("&lt;"+key+"&gt;", value)
        return text

    def html(self, text):
        return Route(body=self.ersetze(text).encode(), header={"Content-Type": "text/html; charset=utf-8"})

    def login(self, request):
        if "testsession" in parse_qs(urlsplit(request.pfad).query):
            return Route(status=303, header={"Location": PANDA+"/my/"})
        return self.html(seite("login", inhalt=self.login_formular))

    def ajax(self, request):
        antworten = []
        for aufruf in json.loads(request.body):
            handler = self.funktionen[aufruf["methodname"]]
            data = handler(aufruf["args"]) if callable(handler) else handler
            antworten.append(data if isinstance(data, dict) and "error" in data else {"error": False, "data": data})
        return Route(body=self.ersetze(json.dumps(antworten)).encode())

    def get(self, pfad, text):
        self.server.routen[("GET", HOST, pfad)] = lambda r: self.html(text)


def ajax_aufrufe(server):
    return [a for r in server.anfragen if r.pfad.startswith('/lib/ajax/') for a in json.loads(r.body)]


class PandaSzenario:
    """Synthetisch rekonstruierter konsistenter Lauf; reale Snapshotabweichungen bleiben separat."""

    def __init__(self, routen, *, vier=True, unterabschnitte=False):
        self.r = routen
        timeline = json.loads((FIXTURES/'ajax/timeline.json').read_text())['courses'][0]
        self.kurse = {980011: timeline,
                      980013: {'id':980013,'shortname':'Langzeitkurs','fullname':'Zweiter Kurs','startdate':0}}
        if vier:
            self.kurse.update({980012:{'id':980012,'shortname':'Tutor','fullname':'Tutor','startdate':0},
                               980090:{'id':980090,'shortname':'Unklar','fullname':'Unklar','startdate':0}})
        self.rollen = {980012:'lehrend',980090:'unklar'}
        self.zustaende = {}
        self.bewertet = set()
        self.bewertungswert = '10'
        self.assign_daten = True
        self.kursseite_editmode = set()
        self.news = {}
        self.updates = {}
        for kid in self.kurse:
            cms = [('page',9900001),('assign',9900023),('quiz',9900003),('workshop',9900004),('label',9900061)] if kid == 980011 else [('page',9900045)]
            if kid not in (980011,980013):
                cms = []
            sid = 9700010+kid
            self.zustaende[kid] = {'course':{'id':str(kid),'editmode':False,'sectionlist':[str(sid)]},
                'section':[{'id':str(sid),'title':'Abschnitt','visible':True,'cmlist':[str(cmid) for _,cmid in cms]}],
                'cm':[{'id':str(cmid),'name':f'Aktivität {n}','module':mod,'sectionid':str(sid),'uservisible':True} for n,(mod,cmid) in enumerate(cms,1)]}
        if unterabschnitte:
            self.zustaende[980011] = json.loads((FIXTURES/'ajax/state_unterabschnitte.json').read_text())
        routen.funktionen['core_course_get_enrolled_courses_by_timeline_classification'] = lambda a: {'courses':list(self.kurse.values()) if a['offset']==0 else [],'nextoffset':50}
        routen.funktionen['core_courseformat_get_state'] = lambda a: json.dumps(self.zustaende[a['courseid']])
        routen.funktionen['core_course_check_updates'] = self.check_updates
        routen.funktionen['core_user_get_user_preferences'] = lambda a: {'preferences':[{'name':a['name'],'value':'0' if a['name']=='forum_useexperimentalui' else '1'}],'warnings':[]}
        routen.funktionen['mod_forum_get_discussion_posts'] = lambda a: self.news[a['discussionid']]
        routen.server.routen[('GET',HOST,'/grade/report/user/index.php')] = self.grade
        routen.server.routen[('GET',HOST,'/course/view.php')] = self.course
        for modul in ('page','assign','folder','resource','url','vimp','forum'):
            routen.server.routen[('GET',HOST,f'/mod/{modul}/view.php')] = self.activity

    def check_updates(self, a):
        return {'instances':[{'id':cm['id'],'updates':self.updates.get(cm['id'], [{'name':'grades','itemids':[920001]}] if cm['id'] in self.bewertet else [])} for cm in a['tocheck']],'warnings':[]}

    def grade(self, request):
        kid = int(parse_qs(urlsplit(request.pfad).query)['id'][0])
        rolle = self.rollen.get(kid)
        if rolle == 'lehrend':
            html = '<div class="zero-state"></div>'
        elif rolle == 'unklar':
            html = '<p>Zugriff unbekannt</p>'
        else:
            html = '<table class="user-grade">'+''.join(
                f'<tr><th class="column-itemname"><a href="{PANDA}/mod/{c["module"]}/view.php?id={c["id"]}">Aktivität</a></th><td class="column-grade">{self.bewertungswert if int(c["id"]) in self.bewertet else "-"}</td><td class="column-feedback">{"Feedback" if int(c["id"]) in self.bewertet else ""}</td></tr>'
                for c in self.zustaende[kid]['cm'] if c['module'] in ('assign','quiz'))+'</table>'
        return self.r.html(seite('grade',kid,inhalt=html))

    def course(self, request):
        kid = int(parse_qs(urlsplit(request.pfad).query)['id'][0])
        state = self.zustaende[kid]
        html = '<form class="editmode-switch-form"></form>' if kid in self.kursseite_editmode else ''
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
                    html += '<div class="activity-dates"><div><strong>Fällig:</strong> Montag, 19. Oktober 2026, 11:00</div></div>'
                html += '</li>'
            html += '</li>'
        return self.r.html(seite('kurs',kid,inhalt=html))

    def activity(self, request):
        mod = urlsplit(request.pfad).path.split('/')[2]
        cmid = int(parse_qs(urlsplit(request.pfad).query)['id'][0])
        kid = next(k for k,s in self.zustaende.items() if any(int(c['id'])==cmid for c in s['cm']))
        if mod == 'resource':
            return Route(status=303,header={'Location':PANDA+f'/pluginfile.php/960001/mod_resource/content/0/datei{cmid}.pdf'})
        html = '<div class="box generalbox"><p>Seitentext</p></div>'
        if mod == 'assign':
            html = '<div id="intro">Aufgabentext</div><div class="submissionstatustable"><table><tr><th>Abgabestatus</th><td>Keine Abgabe</td></tr></table></div>'
            if self.assign_daten:
                html += '<div class="activity-dates"><div><strong>Öffnet:</strong> Montag, 12. Oktober 2026, 11:00</div><div><strong>Letzte Abgabemöglichkeit:</strong> Montag, 26. Oktober 2026, 11:00</div></div>'
        elif mod == 'folder':
            html = '<div class="foldertree"></div>'
        elif mod == 'url':
            html = '<div class="urlworkaround"><a href="https://example.org/ziel">Extern</a></div>'
        elif mod == 'vimp':
            html = '<iframe src="https://videos.uni-paderborn.de/media/embed?key=<VIMP_KEY>&amp;token=<VIMP_TOKEN>"></iframe>'
        elif mod == 'forum':
            html = '<div class="forum-no-discussions"></div>'
        text = seite(mod,kid,cmid,html)
        if mod == 'forum':
            text = text.replace('class="course-','class="forumtype-news course-')
        return self.r.html(text)
