"""Own PAUL routes; all session values are created only at test run time."""
import calendar
import datetime
import html
import re
import secrets
from pathlib import Path
from urllib.parse import urlencode,parse_qs,urlsplit
from helpers.testserver import Route

F=Path(__file__).parents[1]/'fixtures/paul'
PAUL='paul.uni-paderborn.de';DSF='paul-dsf.uni-paderborn.de';DLL='/scripts/mgrqispi.dll'


class PaulMock:
    def __init__(self,server):
        self.server=server
        self.session=''.join(secrets.choice('123456789') for _ in range(15))
        self.person=''.join(secrets.choice('123456789') for _ in range(8))  # -N<digits> of the timetable links
        self.token=secrets.token_urlsafe(24);self.code=secrets.token_urlsafe(24)
        self.session_state=secrets.token_urlsafe(24);self.cookie=secrets.token_urlsafe(24)
        self.filetransfer='https://'+PAUL+'/scripts/filetransfer.exe?'+secrets.token_urlsafe(30)
        self.returnurl='/IdentityServer/connect/authorize/callback?'+urlencode({'request':secrets.token_urlsafe(24)})
        self.a3_status=302;self.a3_delay=0;self.a3_body=b'form';self.login_extra=False;self.session_wrong=False
        self.c1_without_refresh=False;self.a1_status=302;self.c2_body=None
        self.redirect_uri=None
        self.c1_observed=False  # C1 as in redacted HAR paul_cal_export #1: `refresh` header, body without meta
        self.c1_refresh='0; URL={}'  # format of that `refresh` header (paul-c2-fingerprint)
        self.c1_set_cookie='cnsc={}; Path=/'  # format of the Set-Cookie line of C1; live: 'cnsc ={}; HttpOnly; secure'
        self.months={};self.listings={};self.form=None
        for host,path,method in [(DSF,'/IdentityServer/connect/authorize','GET'),(DSF,'/IdentityServer/Account/Login','GET'),(DSF,'/IdentityServer/Account/Login','POST'),(DSF,'/IdentityServer/connect/authorize/callback','GET'),(PAUL,DLL,'GET'),(PAUL,DLL,'POST'),(PAUL,'/scripts/filetransfer.exe','GET')]:
            server.routes[(method,host,path)]=self.route
        self.last_month=None
        # Plan paul-timetable-fallback: C8 week page shows the month `week_month`; C9 month pages from `month_entries`
        # ({(year, month): {day: [(title attribute, link text)]}}), `month_pages` replaces a whole page
        self.week_month=(2026,10);self.month_entries={};self.month_pages={};self.week_body=None

    def fixture(self,name):
        s=(F/name).read_text()
        for a,b in [('{{SESSIONNO}}',self.session),('{{PERSON}}',self.person),('{{TOKEN}}',self.token),('{{RETURNURL}}',html.escape(self.returnurl,quote=True)),('{{FILETRANSFER}}',self.filetransfer)]:s=s.replace(a,b)
        return s

    def route(self,a):
        p=urlsplit(a.path);q=parse_qs(p.query)
        if a.host==DSF:
            if p.path.endswith('/authorize'):
                self.redirect_uri=q.get('redirect_uri',[None])[0]  # IdentityServer keeps it decoded once
                return Route(self.a1_status,{'Location':'/IdentityServer/Account/Login?'+urlencode({'ReturnUrl':self.returnurl})})
            if p.path.endswith('/Account/Login'):
                if a.method=='GET':
                    s=self.fixture('login.html')
                    if self.login_extra:s=s.replace('</form>','<input name="extra" value="x"></form>')
                    return Route(body=s.encode())
                return Route(self.a3_status,{'Location':self.returnurl},body=self.a3_body,delay=self.a3_delay)
            if p.path.endswith('/callback'):
                # As IdentityServer: the redirect_uri of A1 as received, plus code, scope and session_state
                redirect=self.redirect_uri+'&'+urlencode(dict(code=self.code,scope='openid DSF email',session_state=self.session_state))
                return Route(302,{'Location':redirect})
        if p.path.endswith('/filetransfer.exe'):
            data=self.months.get(self.last_month,(F/'oktober.ics').read_bytes())
            if self.last_month!=(2026,10) and self.last_month not in self.months:
                t=(F/'oktober.ics').read_bytes().decode('utf-16-le');data=(t[:t.index('BEGIN:VEVENT')]+'END:VCALENDAR\r\n').encode('utf-16-le')
            return Route(header={'Content-Type':'text/calendar','Content-Disposition':'attachment; filename='+self.session+'.ics'},body=data)
        if a.method=='POST':
            form=parse_qs(a.body.decode());m=form.get('month',[''])[0]
            self.last_month=(int(m[1:5]),int(m[6:8]))
            return Route(body=self.fixture('download.html').encode())
        prg=q.get('PRGNAME',[''])[0]
        if prg=='LOGINCHECK' and self.c1_observed:
            # Observed (HAR #1, field-fixes-2 §2): third element `-N<number of 12 or more digits>`, empty body
            target=DLL+'?APPNAME=CampusNet&PRGNAME=STARTPAGE_DISPATCH&ARGUMENTS=-N'+self.session+',-N000434,-N'+'9'*15
            if self.c1_observed=='http':target='http://'+PAUL+target
            return Route(header={'Set-Cookie':self.c1_set_cookie.format(self.cookie),'refresh':self.c1_refresh.format(target)},
                         body=b'<html>  <header>\r\n\r\n</header>    <body> </body>  </html>\r\n\r\n')
        if prg=='LOGINCHECK':
            return Route(header={'Set-Cookie':'cnsc='+self.cookie+'; Path=/'},body=(self.c1_without_refresh if isinstance(self.c1_without_refresh,bytes) else b'<html></html>' if self.c1_without_refresh else self.fixture('logincheck.html').encode()))
        if prg=='STARTPAGE_DISPATCH':
            s=self.fixture('dispatch.html')
            # session_wrong: True puts the third C1 element of c1_observed into #sessionId, a string puts itself
            if self.session_wrong:s=s.replace('>'+self.session+'<','>'+(self.session_wrong if isinstance(self.session_wrong,str) else '9'*15)+'<')
            return Route(body=self.c2_body if self.c2_body is not None else s.encode())
        if prg=='MLSSTART':return Route(body=self.fixture('mlsstart.html').encode())
        if prg=='EXAMREGISTRATION':
            args=q.get('ARGUMENTS',[''])[0].split(',');sem=args[2][2:] if len(args)>2 and args[2].startswith('-N') else None
            s=self.listings.get(sem,self.fixture('pruefungen.html'))
            if sem and sem not in self.listings:
                from bs4 import BeautifulSoup
                soup=BeautifulSoup(s,'html.parser')
                for o in soup.select('option'):
                    o.attrs.pop('selected',None)
                    if o.get('value')==sem:o['selected']=''
                s=str(soup)
            return Route(body=s.encode())
        if prg=='SCHEDULER':
            if self.week_body is not None:return Route(body=self.week_body)
            y,m=self.week_month
            return Route(body=self.fixture('week.html').replace('-A01.11.2026,-A,',f'-A01.{m:02d}.{y},-A,').encode())
        if prg=='MONTH':
            d,direction=re.fullmatch(r'-N[0-9]+,-N000440,-A([0-9.]{10}),-A([NP]?),-N[0-9]+',q['ARGUMENTS'][0]).groups()
            y,m=int(d[6:]),int(d[3:5]);m+={'N':1,'P':-1,'':0}[direction]
            y,m=(y+1,1) if m==13 else (y-1,12) if m==0 else (y,m)
            if (y,m) in self.month_pages:return Route(body=self.month_pages[(y,m)].encode())
            return Route(body=month_page(y,m,self.month_entries.get((y,m),{}),self.session,self.person).encode())
        if prg=='SCHEDULER_EXPORT':return Route(body=(self.form or self.fixture('export.html')).encode())
        raise AssertionError('Unerwartete PAUL-Mock-Route')


_GERMAN=('Januar','Februar','März','April','Mai','Juni','Juli','August','September','Oktober','November','Dezember')


def month_page(y,m,entries,session='{{SESSIONNO}}',person='{{PERSON}}'):
    """Month view (month.htm) in the structure of the redacted live page of 2026-11-16, with synthetic entries."""
    D='/scripts/mgrqispi.dll?APPNAME=CampusNet&amp;PRGNAME=';S=f'-N{session},-N000440';P=f'-N{person}'
    first=f'01.{m:02d}.{y}';h=[]
    h.append('<!-- filename: month.htm -->\n<!-- version: 15.00.007 -->\n<html><body class="month">\n')
    h.append('<a class="depth_1 link000440 navLink branchLink " href="'+D+'SCHEDULER&amp;ARGUMENTS='+S+',-A,-A,-N1,'+P+',-N0" >Stundenplan</a>\n')
    h.append(f'<h1>Stundenplan {_GERMAN[m-1]} {y}</h1>\n<div class="tb tbMonthContainer" id="tbmonthContainer">\n<div class="tbhead">{_GERMAN[m-1]} {y}</div>\n<div class="tbcontrol">\n<div class="arrow_skipBtn">\n')
    h.append('<a href="'+D+'MONTH&amp;ARGUMENTS='+S+f',-A{first},-AP,'+P+f'" title="{_GERMAN[m-2]}" class="img img_arrowLeft skipLeft" name="skipBack_btn">&nbsp;</a>\n')
    h.append('<a href="'+D+'MONTH&amp;ARGUMENTS='+S+',-A16.11.2026,-A,'+P+'" class="link">Heute</a>\n')
    h.append('<a href="'+D+'MONTH&amp;ARGUMENTS='+S+f',-A{first},-AN,'+P+f'" title="{_GERMAN[m%12]}" class="img img_arrowRight skipRight" name="skipForward_btn">&nbsp;</a>\n</div>\n')
    h.append('<a href="'+D+'SCHEDULER&amp;ARGUMENTS='+S+f',-A{first},-A,-N1,'+P+'" class="arrow">Woche</a>\n</div>\n')
    h.append('<table class="nb" summary="Month" id="tbMonth">\n<tr>\n<th id="KW" scope="col">KW</th>\n')
    for d in ('Montag','Dienstag','Mittwoch','Donnerstag','Freitag','Samstag','Sonntag'):h.append(f'<th id="{d}" scope="col" class="monthColHead">{d}</th>\n')
    h.append('</tr>\n')
    for w in calendar.Calendar().monthdayscalendar(y,m):
        week=datetime.date(y,m,next(d for d in w if d)).isocalendar()[1]
        h.append('<tr>\n<th class="nb KW_month" scope="row"><a href="'+D+'SCHEDULER&amp;ARGUMENTS='+S+f',-A{first},-A,-N1,'+P+f'">  {week}</a></th>\n')
        for d in w:
            if d==0:
                h.append('<td class="tbMonthDayCell">\n<div class="tbMonthDay nb emptyDay">\n<img src="/gfx/_default/clear.gif" alt="empty" />\n</div>\n</td>\n');continue
            h.append(f'<td class="tbMonthDayCell">\n<div class="tbMonthDay" title="{d:2d}" >\n<!-- Rows with Appointments in each day -->\n<div class="tbsubhead">\n')
            h.append('<a title="Tag" href="'+D+'SCHEDULER&amp;ARGUMENTS='+S+f',-A{d:02d}.{m:02d}.{y},-A,-N0,'+P+f'">{d:2d}</a>\n</div>\n')
            for t,x in entries.get(d,()):
                h.append(f'<div class="appMonth">\n<a title="{html.escape(t,quote=True)}" href="'+D+'COURSEPREP&amp;ARGUMENTS='+S+f',-N0,-N4711{d:03d},-ACODA,-N4711999" class="apmntLink" style="overflow:hidden;">\n{html.escape(x)}\n</a>\n<br />\n</div>\n')
            h.append('<!-- Rows with Appointments in each day END-->\n</div>\n</td>\n')
        h.append('</tr>\n')
    h.append('</table>\n</div>\n</body></html>\n')
    return ''.join(h)
