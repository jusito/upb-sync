"""Eigene PAUL-Routen; sämtliche Sitzungswerte entstehen nur zur Testlaufzeit."""
import html
import secrets
from pathlib import Path
from urllib.parse import urlencode,parse_qs,urlsplit
from hilfen.testserver import Route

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
        self.a3_status=302;self.a3_delay=0;self.login_extra=False;self.session_falsch=False
        self.c1_ohne_refresh=False;self.a1_status=302
        self.monate={};self.listen={};self.formular=None
        for host,path,method in [(DSF,'/IdentityServer/connect/authorize','GET'),(DSF,'/IdentityServer/Account/Login','GET'),(DSF,'/IdentityServer/Account/Login','POST'),(DSF,'/IdentityServer/connect/authorize/callback','GET'),(PAUL,DLL,'GET'),(PAUL,DLL,'POST'),(PAUL,'/scripts/filetransfer.exe','GET')]:
            server.routen[(method,host,path)]=self.route
        self.letzter_monat=None

    def fixture(self,name):
        s=(F/name).read_text()
        for a,b in [('{{SESSIONNO}}',self.session),('{{TOKEN}}',self.token),('{{RETURNURL}}',html.escape(self.returnurl,quote=True)),('{{FILETRANSFER}}',self.filetransfer)]:s=s.replace(a,b)
        return s

    def route(self,a):
        p=urlsplit(a.pfad);q=parse_qs(p.query)
        if a.host==DSF:
            if p.path.endswith('/authorize'):
                return Route(self.a1_status,{'Location':'/IdentityServer/Account/Login?'+urlencode({'ReturnUrl':self.returnurl})})
            if p.path.endswith('/Account/Login'):
                if a.methode=='GET':
                    s=self.fixture('login.html')
                    if self.login_extra:s=s.replace('</form>','<input name="extra" value="x"></form>')
                    return Route(body=s.encode())
                return Route(self.a3_status,{'Location':self.returnurl},body=b'form',verzoegerung=self.a3_delay)
            if p.path.endswith('/callback'):
                redirect='https://'+PAUL+DLL+'?'+urlencode(dict(APPNAME='CampusNet',PRGNAME='LOGINCHECK',ARGUMENTS='-N'+'0'*14+'1,ids_mode',ids_mode='Y',code=self.code,scope='openid DSF email',session_state=self.session_state))
                return Route(302,{'Location':redirect})
        if p.path.endswith('/filetransfer.exe'):
            data=self.monate.get(self.letzter_monat,(F/'oktober.ics').read_bytes())
            if self.letzter_monat!=(2026,10) and self.letzter_monat not in self.monate:
                t=(F/'oktober.ics').read_bytes().decode('utf-16-le');data=(t[:t.index('BEGIN:VEVENT')]+'END:VCALENDAR\r\n').encode('utf-16-le')
            return Route(header={'Content-Type':'text/calendar','Content-Disposition':'attachment; filename='+self.session+'.ics'},body=data)
        if a.methode=='POST':
            form=parse_qs(a.body.decode());m=form.get('month',[''])[0]
            self.letzter_monat=(int(m[1:5]),int(m[6:8]))
            return Route(body=self.fixture('download.html').encode())
        prg=q.get('PRGNAME',[''])[0]
        if prg=='LOGINCHECK':
            return Route(header={'Set-Cookie':'cnsc='+self.cookie+'; Path=/'},body=(b'<html></html>' if self.c1_ohne_refresh else self.fixture('logincheck.html').encode()))
        if prg=='STARTPAGE_DISPATCH':return Route(body=self.fixture('dispatch.html').encode())
        if prg=='MLSSTART':
            s=self.fixture('mlsstart.html')
            if self.session_falsch:s=s.replace(self.session,'9'*15)
            return Route(body=s.encode())
        if prg=='EXAMREGISTRATION':
            args=q.get('ARGUMENTS',[''])[0].split(',');sem=args[2][2:] if len(args)>2 and args[2].startswith('-N') else None
            s=self.listen.get(sem,self.fixture('pruefungen.html'))
            if sem and sem not in self.listen:
                from bs4 import BeautifulSoup
                soup=BeautifulSoup(s,'html.parser')
                for o in soup.select('option'):
                    o.attrs.pop('selected',None)
                    if o.get('value')==sem:o['selected']=''
                s=str(soup)
            return Route(body=s.encode())
        if prg=='SCHEDULER_EXPORT':return Route(body=(self.formular or self.fixture('export.html')).encode())
        raise AssertionError('Unerwartete PAUL-Mock-Route')
