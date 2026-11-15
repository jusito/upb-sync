"""Own PAUL routes; all session values are created only at test run time."""
import html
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
        self.token=secrets.token_urlsafe(24);self.code=secrets.token_urlsafe(24)
        self.session_state=secrets.token_urlsafe(24);self.cookie=secrets.token_urlsafe(24)
        self.filetransfer='https://'+PAUL+'/scripts/filetransfer.exe?'+secrets.token_urlsafe(30)
        self.returnurl='/IdentityServer/connect/authorize/callback?'+urlencode({'request':secrets.token_urlsafe(24)})
        self.a3_status=302;self.a3_delay=0;self.a3_body=b'form';self.login_extra=False;self.session_wrong=False
        self.c1_without_refresh=False;self.a1_status=302;self.c2_body=None
        self.redirect_uri=None
        self.c1_observed=False  # C1 as in redacted HAR paul_cal_export #1: `refresh` header, body without meta
        self.c1_refresh='0; URL={}'  # format of that `refresh` header (paul-c2-fingerprint)
        self.c1_cookies=None  # Set-Cookie lines of C1 instead of the one `cnsc` line (paul-c2-denied)
        # paul-c2-denied: bodies of the next C2 dispatch answers in order (None = the dispatch page); then dispatch
        self.c2_sequence=[];self.c2_gzip=False
        self.a3_cookies=[]  # Set-Cookie lines of A3 (paul-c2-denied, D554)
        self.now=0.0  # injected clock of paul_login
        self.months={};self.listings={};self.form=None
        for host,path,method in [(DSF,'/IdentityServer/connect/authorize','GET'),(DSF,'/IdentityServer/Account/Login','GET'),(DSF,'/IdentityServer/Account/Login','POST'),(DSF,'/IdentityServer/connect/authorize/callback','GET'),(PAUL,DLL,'GET'),(PAUL,DLL,'POST'),(PAUL,'/scripts/filetransfer.exe','GET')]:
            server.routes[(method,host,path)]=self.route
        self.last_month=None

    def clock(self):
        return self.now

    def fixture(self,name):
        s=(F/name).read_text()
        for a,b in [('{{SESSIONNO}}',self.session),('{{TOKEN}}',self.token),('{{RETURNURL}}',html.escape(self.returnurl,quote=True)),('{{FILETRANSFER}}',self.filetransfer)]:s=s.replace(a,b)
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
                return Route(self.a3_status,{'Location':self.returnurl,**({'Set-Cookie':self.a3_cookies} if self.a3_cookies else {})},body=self.a3_body,delay=self.a3_delay)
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
            return Route(header={'Set-Cookie':self.c1_cookies or 'cnsc='+self.cookie+'; Path=/','refresh':self.c1_refresh.format(target)},
                         body=b'<html>  <header>\r\n\r\n</header>    <body> </body>  </html>\r\n\r\n')
        if prg=='LOGINCHECK':
            return Route(header={'Set-Cookie':'cnsc='+self.cookie+'; Path=/'},body=(self.c1_without_refresh if isinstance(self.c1_without_refresh,bytes) else b'<html></html>' if self.c1_without_refresh else self.fixture('logincheck.html').encode()))
        if prg=='STARTPAGE_DISPATCH':
            s=self.fixture('dispatch.html')
            if self.c2_sequence:
                body=self.c2_sequence.pop(0)
                if body is not None:return Route(body=body)
            # session_wrong: True puts the third C1 element of c1_observed into #sessionId, a string puts itself
            if self.session_wrong:s=s.replace('>'+self.session+'<','>'+(self.session_wrong if isinstance(self.session_wrong,str) else '9'*15)+'<')
            if self.c2_gzip:
                import gzip
                return Route(header={'Content-Encoding':'gzip'},body=gzip.compress(s.encode()))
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
        if prg=='SCHEDULER_EXPORT':return Route(body=(self.form or self.fixture('export.html')).encode())
        raise AssertionError('Unerwartete PAUL-Mock-Route')
