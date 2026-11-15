from urllib.parse import parse_qs,urlsplit
import pytest
from upb_sync.sources.paul_login import log_in,PaulLoginError
from upb_sync_core.output.errors import ErrorCode


def rules(testserver):
    result=[]
    for a in testserver.requests:
        p=urlsplit(a.path)
        if '/Account/Login' in p.path:result.append('A3' if a.method=='POST' else 'A2')
        elif p.path.endswith('/callback'):result.append('A4')
        elif '/authorize' in p.path:result.append('A1')
        else:result.append('C1' if parse_qs(p.query).get('PRGNAME')==['LOGINCHECK'] else 'C2')
    return result


def test_login_exact_chain_and_secrets(d_environment,paul_mock,testserver):
    assert log_in(d_environment)==paul_mock.session
    assert rules(testserver)==['A1','A2','A3','A4','C1','C2','C2']
    assert d_environment.context.paul_session==paul_mock.session
    body=parse_qs(testserver.requests[2].body.decode(),keep_blank_values=True)
    assert body['RememberLogin']==['false'] and body['button']==['login']
    # Observed A2 form (2026-11-08): action "", CancelUrl empty, RememberLogin as checkbox plus hidden field.
    assert body['CancelUrl']==[''] and body['ReturnUrl']==[paul_mock.returnurl] and body['__RequestVerificationToken']==[paul_mock.token]
    for val in (paul_mock.session,paul_mock.token,paul_mock.returnurl,paul_mock.code,paul_mock.session_state,paul_mock.cookie):
        assert d_environment.register.contains(val)
    assert d_environment.context.aborted is None

@pytest.mark.parametrize('variant,code,abort,a3',[('login_extra','paul_login_form',False,0),('c1_without_refresh','paul_login_chain',False,1),('session_wrong','paul_login_chain',False,1),('a3_status','login_failed',True,1),('a1_status','paul_login_chain',False,0)])
def test_login_counter_checks(d_environment,paul_mock,variant,code,abort,a3):
    setattr(paul_mock,variant,200 if variant=='a3_status' else 500 if variant=='a1_status' else True)
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error.value==code
    assert (d_environment.context.aborted is not None)==abort
    assert d_environment.context.count_sent('A3')==a3


def test_a3_timeout_aborts_run_no_second_attempt(d_environment,paul_mock):
    paul_mock.a3_delay=.1
    original=d_environment.client.send
    def send(method,url,**kw):
        if method=='POST':kw['timeout']=.01
        return original(method,url,**kw)
    d_environment.client.send=send
    with pytest.raises(PaulLoginError):log_in(d_environment)
    assert d_environment.context.aborted==ErrorCode.LOGIN_FAILED
    assert d_environment.context.count_sent('A3')==1
    with pytest.raises(PaulLoginError):log_in(d_environment)
    assert d_environment.context.count_sent('A3')==1


@pytest.mark.parametrize('destination',['A1','A4'])
def test_net_error_outside_a3_no_run_abort(d_environment,paul_mock,destination):
    from upb_sync_core.net.response import NetError
    original=d_environment.client.send
    def send(method,url,**kw):
        if (destination=='A1' and '/connect/authorize?' in url) or (destination=='A4' and '/callback?' in url):raise NetError('timeout')
        return original(method,url,**kw)
    d_environment.client.send=send
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error.value=='paul_login_chain' and d_environment.context.aborted is None



def test_foreign_a4_destination_after_a3_abort_before_the_get(d_environment,paul_mock,testserver):
    from helpers.testserver import Route
    original=paul_mock.route
    def route(a):
        if a.host.endswith('paul-dsf.uni-paderborn.de') and a.method=='POST':return Route(302,{'Location':paul_mock.returnurl+'&fremd=1'})
        return original(a)
    for key in list(testserver.routes):
        if key[1].endswith('paul-dsf.uni-paderborn.de'):testserver.routes[key]=route
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error.value=='login_failed'
    assert d_environment.context.count_sent('A3')==1 and d_environment.context.count_sent('A4')==0


# SCH12 (plan scheduler §5.2; D194): A3 with 200 and the login form of A2 again is login_refused.

def _form_again(paul_mock,token):
    return paul_mock.fixture('login.html').replace(paul_mock.token,token).encode()


def test_a3_with_the_login_form_again_is_refused(d_environment,paul_mock,testserver):
    import secrets
    token=secrets.token_urlsafe(24)
    paul_mock.a3_status=200;paul_mock.a3_body=_form_again(paul_mock,token)
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error==ErrorCode.LOGIN_REFUSED
    assert d_environment.context.aborted==ErrorCode.LOGIN_REFUSED
    assert rules(testserver)==['A1','A2','A3']
    assert d_environment.register.contains(token)


@pytest.mark.parametrize('body',[b'<html>Fehler</html>',b'',
    b'<form method="post" action="/IdentityServer/Account/Login"><input name="Username"></form>',
    'other target'])
def test_a3_with_another_page_stays_login_failed(d_environment,paul_mock,testserver,body):
    paul_mock.a3_status=200
    paul_mock.a3_body=body if isinstance(body,bytes) else _form_again(paul_mock,'x'*24).replace(b'action=""',b'action="/IdentityServer/Account/Other"')
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error==ErrorCode.LOGIN_FAILED
    assert d_environment.context.aborted==ErrorCode.LOGIN_FAILED
    assert d_environment.context.count_sent('A3')==1


def test_login_with_observed_c1_reply_field_fixes_2(d_environment,paul_mock,testserver):
    """Plan field-fixes-2 §2: C1 as observed (refresh header, three ARGUMENTS elements, no meta) reaches C2 twice."""
    paul_mock.c1_observed=True
    assert log_in(d_environment)==paul_mock.session
    assert rules(testserver)==['A1','A2','A3','A4','C1','C2','C2']


@pytest.mark.parametrize('variant,comparison',[('c1_without_refresh','c1_refresh'),('session_wrong','c2_session_id_other'),
                                               ('c1_short_session','c1_session'),('c1_absolute_http','c2_reply')])
def test_chain_error_names_the_failed_check_field_fixes_2(d_environment,paul_mock,variant,comparison):
    """Plan field-fixes-2 §2 (D410): `paul_login_chain` after C1 names the failed check with a fixed value."""
    if variant=='c1_short_session':
        paul_mock.c1_observed=True;paul_mock.session=paul_mock.session[:14]
    elif variant=='c1_absolute_http':
        paul_mock.c1_observed='http'
    else:
        setattr(paul_mock,variant,True)
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error==ErrorCode.PAUL_LOGIN_CHAIN and e.value.comparison==comparison


def test_paul_source_logs_the_comparison_field_fixes_2(d_environment,paul_mock,testserver):
    from upb_sync.sources.paul import PaulSource
    import json
    paul_mock.c1_without_refresh=True
    PaulSource().sync(d_environment)
    lines=[json.loads(z) for p in (d_environment.storage.root/'logs').rglob('*') if p.is_file() for z in p.read_text().splitlines() if z.startswith('{')]
    (line,)=[z for z in lines if z.get('error')=='paul_login_chain']
    assert line['comparison']=='c1_refresh' and line['location']=='upb_sync.sources.paul:sync'


# Plan field-fixes-3 §2 (D451): the browser's A1 (redacted HAR paul_cal_export #0) carries the LOGINCHECK URL in
# `redirect_uri` encoded once, with a literal comma in ARGUMENTS; IdentityServer redirects to it unchanged.
OBSERVED_REDIRECT_URI=('https://paul.uni-paderborn.de/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME=LOGINCHECK'
                       '&ARGUMENTS=-N000000000000001,ids_mode&ids_mode=Y')


def test_a1_redirect_uri_as_observed_field_fixes_3(d_environment,paul_mock,testserver):
    assert log_in(d_environment)==paul_mock.session
    a1=testserver.requests[0]
    assert parse_qs(urlsplit(a1.path).query)['redirect_uri']==[OBSERVED_REDIRECT_URI]
    c1=testserver.requests[4]
    assert urlsplit(c1.path).query.startswith('APPNAME=CampusNet&PRGNAME=LOGINCHECK&ARGUMENTS=-N000000000000001,ids_mode&ids_mode=Y&code=')


@pytest.mark.parametrize('body,comparison',[
    (b'<html><form name="cn_loginForm" method="post" action="/scripts/mgrqispi.dll"><input name="usrname"></form></html>','c1_refresh_form'),
    (b'<html><script>window.location.href = "/scripts/mgrqispi.dll?APPNAME=CampusNet";</script></html>','c1_refresh_script'),
    (b'<html><body>Fehler</body></html>','c1_refresh')])
def test_c1_without_redirect_names_the_page_kind_field_fixes_3(d_environment,paul_mock,testserver,body,comparison):
    """Plan field-fixes-3 §2 (D452): without `refresh` the comparison tells a form page and a script jump apart."""
    paul_mock.c1_without_refresh=body
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error==ErrorCode.PAUL_LOGIN_CHAIN and e.value.comparison==comparison
    assert rules(testserver)==['A1','A2','A3','A4','C1']


# D470 (plan login-backoff): the child reports attempt, acceptance and refusal to the scheduler

@pytest.fixture
def notes(monkeypatch):
    import os
    from upb_sync import login_report
    read,write=os.pipe()
    monkeypatch.setenv(login_report.VARIABLE,str(write))
    os.set_blocking(read,False)
    def lines():
        try:return os.read(read,4096).decode().splitlines()
        except BlockingIOError:return []
    yield lines
    os.close(read);os.close(write)


def test_login_reports_attempt_before_a3_and_accepted_after_it(d_environment,paul_mock,notes):
    sent=[];original=d_environment.client.send
    def send(method,url,**kw):
        sent.append((method,notes()))
        return original(method,url,**kw)
    d_environment.client.send=send
    log_in(d_environment)
    a3=sent.index(('POST',['attempt paul']))  # noted before the credentials leave, nothing before
    assert all(lines==[] for _,lines in sent[:a3])
    assert sum((lines for _,lines in sent[a3+1:]),[])+notes()==['accepted paul']


def test_refused_a3_reports_refused(d_environment,paul_mock,notes):
    paul_mock.a3_status=200;paul_mock.a3_body=_form_again(paul_mock,'x'*32)
    with pytest.raises(PaulLoginError):log_in(d_environment)
    assert notes()==['attempt paul','refused paul']


@pytest.mark.parametrize('variant,lines',[('a3_status',['attempt paul']),('c1_without_refresh',['attempt paul','accepted paul']),('a1_status',[])])
def test_failed_chain_reports_only_what_happened(d_environment,paul_mock,notes,variant,lines):
    setattr(paul_mock,variant,200 if variant=='a3_status' else 500 if variant=='a1_status' else True)
    with pytest.raises(PaulLoginError):log_in(d_environment)
    assert notes()==lines


# Plan paul-c2 (D480): the observed STARTPAGE_DISPATCH (redacted HAR paul_cal_export #3, fixture dispatch.html) passes;
# a C2 page without the expected #sessionId names the failed check with a fixed name, never a value of the page.
def test_login_with_observed_c1_and_c2_paul_c2(d_environment,paul_mock,testserver):
    paul_mock.c1_observed=True
    assert log_in(d_environment)==paul_mock.session
    assert rules(testserver)==['A1','A2','A3','A4','C1','C2','C2']
    mls=parse_qs(urlsplit(testserver.requests[-1].path).query)
    assert mls['PRGNAME']==['MLSSTART'] and mls['ARGUMENTS']==['-N'+paul_mock.session+',-N000434,']


_SESSION_ELEMENT='<div id="sessionId" style="display: none;">{}</div>'


@pytest.mark.parametrize('c2,comparison',[
    ('no_div','c2_session_id_missing_script'),
    (b'<html><form name="cn_loginForm" method="post" action="/scripts/mgrqispi.dll"><input name="usrname"></form></html>','c2_session_id_missing_form'),
    (b'<html><body>Fehler</body></html>','c2_session_id_missing'),
    ('twice','c2_session_id_multiple'),
    (True,'c2_session_id_third'),
    ('0'*14+'1','c2_session_id_anonymous'),
    ('','c2_session_id_other'),
    ('8'*15,'c2_session_id_other')])
def test_c2_names_the_failed_session_id_check_paul_c2(d_environment,paul_mock,testserver,c2,comparison):
    paul_mock.c1_observed=True
    page=paul_mock.fixture('dispatch.html')
    if c2=='no_div':paul_mock.c2_body=page.replace(_SESSION_ELEMENT.format(paul_mock.session),'').encode()
    elif c2=='twice':paul_mock.c2_body=page.replace(_SESSION_ELEMENT.format(paul_mock.session),_SESSION_ELEMENT.format(paul_mock.session)*2).encode()
    elif isinstance(c2,bytes):paul_mock.c2_body=c2
    else:paul_mock.session_wrong=c2 if c2 else ' '
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error==ErrorCode.PAUL_LOGIN_CHAIN and e.value.comparison==comparison
    assert rules(testserver)==['A1','A2','A3','A4','C1','C2']


# Plan paul-session (D520): fresh browser login (redacted HAR paul_fresh_login_2026-11-10, fixture browser_headers.json).
# The browser sends no `cnsc` on C1 either; it differs from the sync in its navigation headers. Every PAUL request
# carries User-Agent, Accept and Accept-Language as observed; requests to paul.uni-paderborn.de carry the Referer
# as an origin only, as under PAUL's Referrer-Policy strict-origin (C1 from paul-dsf, every later one from PAUL, as
# also observed for C4, C5 and C7 in HAR #102, #111, #127). A following request to another host carries none of them.
def test_paul_requests_carry_the_browser_headers_paul_session(d_environment,paul_mock,testserver):
    import json
    from helpers.paul_mock import F
    from upb_sync_core.storage.state import State
    from upb_sync.sources.paul import read_paul
    from sources.test_uni_web_source import NOW,prepare
    browser=json.loads((F/'browser_headers.json').read_text(encoding='utf-8'))
    paul_mock.c1_observed=True;prepare(d_environment)
    read_paul(d_environment,State(),now=NOW)
    def step(a):
        p=urlsplit(a.path);prg=parse_qs(p.query).get('PRGNAME',[''])[0]
        if p.path.endswith('/filetransfer.exe'):return 'C7'
        if a.host=='paul.uni-paderborn.de' and a.method=='POST':return 'C5'
        return {'EXAMREGISTRATION':'C3','SCHEDULER_EXPORT':'C4','MLSSTART':'MLSSTART'}.get(prg) or rules(testserver)[testserver.requests.index(a)]
    steps=[step(a) for a in testserver.requests]
    assert steps==['A1','A2','A3','A4','C1','C2','MLSSTART','C3','C3','C4']+['C5','C7']*6
    for name,a in zip(steps,testserver.requests):
        head={k.lower():v for k,v in a.header.items()}
        for header in ('User-Agent','Accept','Accept-Language'):
            assert head.get(header.lower())==browser['A1'][header],(name,header)
        expected=None if a.host=='paul-dsf.uni-paderborn.de' else browser.get(name,browser['MLSSTART'])['Referer']
        assert head.get('referer')==expected,name
    testserver.route('GET','www.uni-paderborn.de','/zv/3-3/studienorganisation/termine/',body=b'ok')
    with d_environment.client.send('GET','https://www.uni-paderborn.de/zv/3-3/studienorganisation/termine/'):pass
    other={k.lower() for k in testserver.requests[-1].header}
    assert testserver.requests[-1].host=='www.uni-paderborn.de' and not other&{'user-agent','accept','accept-language','referer'}


# Plan paul-c2-fingerprint (D540): an unrecognised C1 or C2 page logs one value-free `page` line before the error.
_NAME='Mustermann'


def _log_lines(d_environment):
    import json
    return [json.loads(z) for p in (d_environment.storage.root/'logs').rglob('*') if p.is_file()
            for z in p.read_text().splitlines() if z.startswith('{')]


def _log_text(d_environment):
    return ''.join(p.read_text() for p in (d_environment.storage.root/'logs').rglob('*') if p.is_file())


def test_unrecognised_c2_page_logs_a_value_free_fingerprint_paul_c2_fingerprint(d_environment,paul_mock,testserver):
    from upb_sync.sources.paul import PaulSource
    paul_mock.c1_observed=True;s=paul_mock.session
    query='ARGUMENTS=-N'+s+',-N000434,-N'+'9'*15
    paul_mock.c2_body=(f'<!-- filename: {_NAME.lower()}.htm --><html><head><title>{_NAME}</title></head>'
                       f'<body class="{_NAME.lower()}"><div id="{_NAME}">Hallo {_NAME}, Ihre Sitzung ist abgelaufen.</div>'
                       f'<a href="/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME=EXTERNALPAGES&{query}">x</a>'
                       f'<form method="post" action="/scripts/mgrqispi.dll?{query}"><input type="password" name="pass"></form>'
                       f'</body></html>').encode()
    PaulSource().sync(d_environment)
    lines=_log_lines(d_environment)
    (page,)=[z for z in lines if z.get('step')=='paul_page']
    (error,)=[z for z in lines if z.get('error')=='paul_login_chain']
    assert (page['level'],page['source'],page['comparison'])==('info','paul','c2_session_id_missing_form')
    assert error['comparison']=='c2_session_id_missing_form' and lines.index(page)<lines.index(error)
    # the mock sends no Content-Type
    assert page['page']=={'size':'below_1k','type':'none','templates':['other'],'body':'other','title':'other','ids':[],
                          'other_ids':1,'programs':['EXTERNALPAGES'],'actions':['/scripts/mgrqispi.dll'],
                          'markers':['expired_text','password_input','session_first','session_third'],
                          'forms':1,'scripts':0,'iframes':0,'refresh_metas':0}
    text=_log_text(d_environment)
    for value in (_NAME,_NAME.lower(),s,'9'*15,query,'ARGUMENTS','Hallo'):
        assert value not in text,value


def test_observed_dispatch_with_another_session_logs_its_fingerprint_paul_c2_fingerprint(d_environment,paul_mock,testserver):
    from upb_sync.sources.paul import PaulSource
    paul_mock.c1_observed=True;paul_mock.session_wrong=True
    PaulSource().sync(d_environment)
    (page,)=[z for z in _log_lines(d_environment) if z.get('step')=='paul_page']
    assert page['comparison']=='c2_session_id_third'
    assert (page['page']['templates'],page['page']['ids'],page['page']['programs'],page['page']['markers'])==(
        ['redirect_startpage_dispatch'],['sessionId','wrapper'],['MLSSTART'],['location_script','session_first','session_third'])


def test_unrecognised_c1_page_logs_its_fingerprint_paul_c2_fingerprint(d_environment,paul_mock,testserver):
    from upb_sync.sources.paul import PaulSource
    paul_mock.c1_without_refresh=f'<html><title>{_NAME}</title><body>Zugriff verweigert</body></html>'.encode()
    PaulSource().sync(d_environment)
    (page,)=[z for z in _log_lines(d_environment) if z.get('step')=='paul_page']
    assert page['comparison']=='c1_refresh' and page['page']['markers']==['denied_text'] and page['page']['title']=='other'
    assert _NAME not in _log_text(d_environment)


def test_failure_before_c1_logs_no_page_paul_c2_fingerprint(d_environment,paul_mock,testserver):
    from upb_sync.sources.paul import PaulSource
    paul_mock.a1_status=500
    PaulSource().sync(d_environment)
    lines=_log_lines(d_environment)
    assert [z['comparison'] for z in lines if z.get('error')=='paul_login_chain']==['a1_status']
    assert not [z for z in lines if z.get('step')=='paul_page']


# Plan paul-c2-fingerprint §2: C2 as the browser sent it (redacted HAR paul_fresh_login_2026-11-10 #53, #54): the
# target of C1's `refresh` byte for byte (commas literal, order kept), `cnsc` from C1 as the only cookie, none on C1.
@pytest.mark.parametrize('refresh',['0; URL={}','0;URL={}','0; url={}',"0; URL='{}'",'0 ; URL = {}'])
def test_c2_request_as_in_the_browser_paul_c2_fingerprint(d_environment,paul_mock,testserver,refresh):
    paul_mock.c1_observed=True;paul_mock.c1_refresh=refresh
    assert log_in(d_environment)==paul_mock.session
    c1,c2=testserver.requests[4],testserver.requests[5]
    assert c2.path==('/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME=STARTPAGE_DISPATCH&ARGUMENTS=-N'
                     +paul_mock.session+',-N000434,-N'+'9'*15)
    assert not any(k.lower()=='cookie' for k in c1.header)
    assert [v for k,v in c2.header.items() if k.lower()=='cookie']==['cnsc='+paul_mock.cookie]


def test_passed_login_logs_no_page_paul_c2_fingerprint(d_environment,paul_mock,testserver):
    """Review round 1: a login that passes C1 and C2 writes no `paul_page` line."""
    from upb_sync.sources.paul import PaulSource
    from sources.test_uni_web_source import prepare
    paul_mock.c1_observed=True;prepare(d_environment)
    PaulSource().sync(d_environment)
    lines=_log_lines(d_environment)
    assert any(z.get('rule')=='C3' for z in lines)  # the chain passed C2 and went on
    assert not [z for z in lines if z.get('step')=='paul_page' or z.get('error')=='paul_login_chain']


@pytest.mark.parametrize('page',[b'<form action="https://[invalid/"></form>',b'<form action="http://[::1"><i id="x">'])
def test_malformed_c2_page_keeps_its_comparison_and_page_paul_c2_fingerprint(d_environment,paul_mock,testserver,page):
    """Review round 1 (PCF-R1): a malformed target no longer turns the failed check into `value_error`."""
    from upb_sync.sources.paul import PaulSource
    paul_mock.c1_observed=True;paul_mock.c2_body=page
    PaulSource().sync(d_environment)
    lines=_log_lines(d_environment)
    (line,)=[z for z in lines if z.get('step')=='paul_page']
    (error,)=[z for z in lines if z.get('error')=='paul_login_chain']
    assert line['comparison']==error['comparison']=='c2_session_id_missing_form' and line['page']['actions']==['other']


def test_failing_fingerprint_keeps_the_comparison_paul_c2_fingerprint(d_environment,paul_mock,testserver,monkeypatch):
    """Review round 1 (PCF-R1): even an unforeseen parser error never replaces the failed check."""
    from upb_sync.sources import paul_login
    def broken(*a,**k):raise RecursionError
    monkeypatch.setattr(paul_login,'fingerprint',broken)
    paul_mock.c1_observed=True;paul_mock.c2_body=b'<html></html>'
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert (e.value.comparison,e.value.page)==('c2_session_id_missing',None)


# Plan paul-c2-denied (D550–D552): value-free diagnosis of C1 → C2; C2 once (the live probe ruled out timing).
def _denied():
    from helpers.paul_mock import F
    return (F/'denied.html').read_bytes()


def _steps(lines,step):
    return [z for z in lines if z.get('step')==step]


def _c2_count(testserver):
    return sum('PRGNAME=STARTPAGE_DISPATCH' in a.path for a in testserver.requests)


def test_c2_once_after_the_anonymous_page_paul_c2_denied(d_environment,paul_mock,testserver):
    """D551: live probe 2026-11-11T22:03Z, four C2 after 0–2 s all anonymous; the repetition is gone again."""
    from upb_sync.sources import paul_login
    paul_mock.c1_observed=True;paul_mock.c2_sequence=[_denied()]*4
    with pytest.raises(PaulLoginError) as info:log_in(d_environment)
    assert info.value.comparison=='c2_session_id_missing' and info.value.page['markers']==['denied_text','session_anonymous']
    assert _c2_count(testserver)==1 and not hasattr(paul_login,'C2_WAITS') and not hasattr(paul_login,'SLEEP')
    assert not _steps(_log_lines(d_environment),'paul_c2_attempt')


# D552: browser navigation headers per step, as in the capture paul_fresh_login_2026-11-10 (#41–#127)
_SITE={'A1':'same-site','A2':'same-site','A3':'same-origin','A4':'same-origin','C1':'same-site'}
_WITHOUT_USER=('C2','MLSSTART')  # navigations by `refresh` and script, not by the user


def test_paul_requests_carry_the_navigation_headers_paul_c2_denied(d_environment,paul_mock,testserver):
    from upb_sync_core.storage.state import State
    from upb_sync.sources.paul import read_paul
    from sources.test_uni_web_source import NOW,prepare
    paul_mock.c1_observed=True;prepare(d_environment)
    read_paul(d_environment,State(),now=NOW)
    def step(a):
        p=urlsplit(a.path);prg=parse_qs(p.query).get('PRGNAME',[''])[0]
        if p.path.endswith('/filetransfer.exe'):return 'C7'
        if a.host=='paul.uni-paderborn.de' and a.method=='POST':return 'C5'
        return {'EXAMREGISTRATION':'C3','SCHEDULER_EXPORT':'C4','MLSSTART':'MLSSTART'}.get(prg) or rules(testserver)[testserver.requests.index(a)]
    steps=[step(a) for a in testserver.requests]
    assert steps==['A1','A2','A3','A4','C1','C2','MLSSTART','C3','C3','C4']+['C5','C7']*6
    for name,a in zip(steps,testserver.requests):
        head={k.lower():v for k,v in a.header.items()}
        expected={'sec-fetch-dest':'document','sec-fetch-mode':'navigate','sec-fetch-site':_SITE.get(name,'same-origin'),
                  'upgrade-insecure-requests':'1','accept-encoding':'gzip, deflate'}
        if name not in _WITHOUT_USER:expected['sec-fetch-user']='?1'
        assert {k:head.get(k) for k in (*expected,'sec-fetch-user')}=={'sec-fetch-user':None,**expected},name
    testserver.route('GET','www.uni-paderborn.de','/zv/3-3/studienorganisation/termine/',body=b'ok')
    with d_environment.client.send('GET','https://www.uni-paderborn.de/zv/3-3/studienorganisation/termine/'):pass
    other={k.lower() for k in testserver.requests[-1].header}
    assert not other&{'sec-fetch-dest','sec-fetch-mode','sec-fetch-site','sec-fetch-user','upgrade-insecure-requests',
                      'accept-encoding'}


def test_gzip_answers_are_read_paul_c2_denied(d_environment,paul_mock,testserver):
    """D552: PAUL may now answer compressed; C2 as gzip is decoded before the checks."""
    paul_mock.c1_observed=True
    paul_mock.c2_gzip=True
    assert log_in(d_environment)==paul_mock.session


def test_chain_line_once_per_login_paul_c2_denied(d_environment,paul_mock,testserver):
    from upb_sync.sources.paul import PaulSource
    from sources.test_uni_web_source import prepare
    paul_mock.c1_observed=True;paul_mock.c2_sequence=[_denied()];prepare(d_environment)
    paul_mock.now=100.0
    PaulSource().sync(d_environment)
    lines=_log_lines(d_environment)
    (line,)=_steps(lines,'paul_chain')
    assert (line['level'],line['source'])==('info','paul')
    # the test server answers HTTP/1.0 with a new connection per request; the injected clock stands still until C2
    assert line['chain']=={'c1_http':'http/1.0','c2_http':'http/1.0','c1_set_cookies':1,
                           'c1_cookies':[{'name':'cnsc','attributes':['path'],'deletion':False}],
                           'cnsc_stored':True,'cnsc_deletion':False,'c2_cookies':['cnsc'],'c2_other_cookies':0,
                           'connection_reused':'no','gap':'below_10ms','a3_idsrv':'none'}
    assert lines.index(line)<lines.index(_steps(lines,'paul_page')[0])


def test_no_value_reaches_log_or_stderr_paul_c2_denied(d_environment,paul_mock,testserver):
    """Adversarial: invented values in every position of C1 and C2; none reaches the log file or stderr."""
    import secrets
    from upb_sync.sources.paul import PaulSource
    v1,v2,v3=(secrets.token_hex(16) for _ in range(3))
    path,domain,suffix='/scripts/'+_NAME,_NAME.lower()+'.example.org','Sfx'+_NAME
    paul_mock.c1_observed=True
    paul_mock.c1_cookies=[f'cnsc={v1}; Path={path}; Domain={domain}; HttpOnly; {_NAME}=x',
                          f'cnsc=; expires=Thu, 01 Jan 1970 00:00:01 GMT; Path={path}',
                          f'{_NAME}Cookie={v2}; Priority=High; Max-Age=600',
                          f'Antiforgery.Datenlotsen.IdentityServer_{suffix}={v3}; path=/IdentityServer']
    third='9'*15
    paul_mock.c2_sequence=[_denied().replace(b'Zugang verweigert',
        f'Zugang verweigert {_NAME} {paul_mock.session} {third} {v1} {v2} {path}'.encode())]*10
    PaulSource().sync(d_environment)
    lines=_log_lines(d_environment)
    (line,)=_steps(lines,'paul_chain')
    assert line['chain']['cnsc_stored'] is False and line['chain']['cnsc_deletion'] is True
    assert line['chain']['c1_set_cookies']==4 and line['chain']['c2_cookies']==['antiforgery']
    assert line['chain']['c2_other_cookies']==1
    assert [z['name'] for z in line['chain']['c1_cookies']]==['cnsc','cnsc','other','antiforgery']
    assert not [z for z in lines if z.get('error')=='secret_filtered']
    logged=_log_text(d_environment)+d_environment.log._stderr.getvalue()
    for value in (v1,v2,v3,_NAME,_NAME.lower(),path,domain,suffix,paul_mock.session,third,paul_mock.code,
                  paul_mock.session_state,paul_mock.cookie,'000000000000001','Priority','Partitioned'):
        assert value not in logged,value
    assert 'STARTPAGE_DISPATCH' not in logged and 'ARGUMENTS' not in logged


# D554: A3 goes to the form target of A2 (action ""), the A2 URL with its query ReturnUrl, as in the capture (#42 → #51)
def test_a3_posts_to_the_form_target_with_the_query_return_url_paul_c2_denied(d_environment,paul_mock,testserver):
    paul_mock.c1_observed=True
    assert log_in(d_environment)==paul_mock.session
    a2,a3=testserver.requests[1],testserver.requests[2]
    assert (a2.method,a3.method)==('GET','POST') and a3.path==a2.path
    query=parse_qs(urlsplit(a3.path).query);body=parse_qs(a3.body.decode())
    assert list(query)==['ReturnUrl'] and query['ReturnUrl']==body['ReturnUrl']==[paul_mock.returnurl]
    assert body['RememberLogin']==['false']  # unchanged until the user decides (2)


@pytest.mark.parametrize('lines,expected',[
    (['idsrv=0123abcd4567efgh; expires=Fri, 11 Dec 2026 02:23:46 GMT; max-age=2628288; path=/; secure; samesite=lax; httponly'],
     'persistent'),
    (['idsrv=0123abcd4567efgh; path=/; secure; samesite=lax; httponly'],'session'),
    ([],'none'),
])
def test_chain_says_whether_idsrv_from_a3_is_persistent_paul_c2_denied(d_environment,paul_mock,testserver,lines,expected):
    paul_mock.c1_observed=True;paul_mock.a3_cookies=lines
    log_in(d_environment)
    (line,)=_steps(_log_lines(d_environment),'paul_chain')
    assert line['chain']['a3_idsrv']==expected
    assert '0123abcd4567efgh' not in _log_text(d_environment)


# D555: PAUL's anonymous C2 page as a scrubbed local diagnosis file; never with our own session
def _kept(d_environment):
    return sorted((d_environment.storage.root/'logs'/'paul').glob('c2-anonymous-*.html'))


def test_anonymous_c2_page_is_kept_scrubbed_paul_c2_denied(d_environment,paul_mock,testserver):
    import stat
    from upb_sync.sources.paul import PaulSource
    paul_mock.c1_observed=True
    other='55555555555555';hidden=f'<input type="hidden" name="x" value="{paul_mock.cookie}">'
    paul_mock.c2_sequence=[_denied().replace(b'Zugang verweigert',f'Zugang verweigert {other} {hidden}'.encode())]
    PaulSource().sync(d_environment)
    (path,)=_kept(d_environment)
    assert path.name==f'c2-anonymous-{d_environment.log.run}.html' and stat.S_IMODE(path.stat().st_mode)==0o600
    text=path.read_text(encoding='utf-8')
    assert 'Zugang verweigert' in text and '-N000000000000001' in text
    for value in (other,paul_mock.cookie,paul_mock.session,paul_mock.code,paul_mock.session_state):
        assert value not in text
    lines=_log_lines(d_environment)
    (saved,)=_steps(lines,'paul_page_saved')
    assert (saved['level'],saved['source'],saved['comparison'])==('info','paul','c2_anonymous')
    assert lines.index(saved)<lines.index(_steps(lines,'paul_page')[0])
    logged=''.join(q.read_text() for q in (d_environment.storage.root/'logs').glob('*.log'))
    assert 'Zugang' not in logged+d_environment.log._stderr.getvalue()  # the content stays in the file


def test_no_file_after_a_passed_login_paul_c2_denied(d_environment,paul_mock,testserver):
    paul_mock.c1_observed=True
    log_in(d_environment)
    assert not (d_environment.storage.root/'logs'/'paul').exists()
    assert not _steps(_log_lines(d_environment),'paul_page_saved')


@pytest.mark.parametrize('kind',['other','own_session','third'])
def test_no_file_for_other_failed_pages_paul_c2_denied(d_environment,paul_mock,testserver,kind):
    paul_mock.c1_observed=True
    body={'other':b'<html><body>Wartungsarbeiten</body></html>',
          'own_session':_denied().replace(b'Zugang verweigert',f'Zugang verweigert {paul_mock.session}'.encode()),
          'third':_denied().replace(b'Zugang verweigert',b'Zugang verweigert '+b'9'*15)}[kind]
    paul_mock.c2_sequence=[body]
    with pytest.raises(PaulLoginError):log_in(d_environment)
    assert not (d_environment.storage.root/'logs'/'paul').exists()
