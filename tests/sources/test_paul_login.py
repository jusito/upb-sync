from urllib.parse import parse_qs,urlsplit
import pytest
from panda_sync.sources.paul_login import log_in,PaulLoginError
from panda_sync.output.errors import ErrorCode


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
    body=parse_qs(testserver.requests[2].body.decode())
    assert body['RememberLogin']==['false'] and body['button']==['login']
    for val in (paul_mock.session,paul_mock.token,paul_mock.returnurl,paul_mock.code,paul_mock.session_state,paul_mock.cookie):
        assert d_environment.register.contains(val)
    assert d_environment.context.aborted is None

@pytest.mark.parametrize('variant,code,abort,a3',[('login_extra','paul_login_formular',False,0),('c1_without_refresh','paul_login_kette',False,1),('session_wrong','paul_login_kette',False,1),('a3_status','login_fehlgeschlagen',True,1),('a1_status','paul_login_kette',False,0)])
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
    from panda_sync.net.response import NetError
    original=d_environment.client.send
    def send(method,url,**kw):
        if (destination=='A1' and '/connect/authorize?' in url) or (destination=='A4' and '/callback?' in url):raise NetError('timeout')
        return original(method,url,**kw)
    d_environment.client.send=send
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error.value=='paul_login_kette' and d_environment.context.aborted is None



def test_foreign_a4_destination_after_a3_abort_before_the_get(d_environment,paul_mock,testserver):
    from helpers.testserver import Route
    original=paul_mock.route
    def route(a):
        if a.host.endswith('paul-dsf.uni-paderborn.de') and a.method=='POST':return Route(302,{'Location':paul_mock.returnurl+'&fremd=1'})
        return original(a)
    for key in list(testserver.routes):
        if key[1].endswith('paul-dsf.uni-paderborn.de'):testserver.routes[key]=route
    with pytest.raises(PaulLoginError) as e:log_in(d_environment)
    assert e.value.error.value=='login_fehlgeschlagen'
    assert d_environment.context.count_sent('A3')==1 and d_environment.context.count_sent('A4')==0
