"""OIDC login via PolicyClient: at most one A3, no re-login."""
import re
import time
from urllib.parse import urlencode,urljoin,urlsplit,parse_qs
from bs4 import BeautifulSoup
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.paul_page import fingerprint
from upb_sync_core.output.paul_chain import chain
from upb_sync_core.secret.register import SecretTooShort
from upb_sync_core.net import rules
from upb_sync_core.net.response import Reply,ResponseTooLarge,ReplyWithheld,NetError
from upb_sync_core.net.client import PolicyRejected
from upb_sync_core.net.context import normalize
from upb_sync import login_report

DSF='https://'+rules.HOST_PAUL_DSF
DLL='https://'+rules.HOST_PAUL+'/scripts/mgrqispi.dll'
# D451: redirect_uri as in the browser's A1 (HAR paul_cal_export #0), encoded once only: a literal comma in ARGUMENTS
LOGINCHECK=DLL+'?APPNAME=CampusNet&PRGNAME=LOGINCHECK&ARGUMENTS=-N'+'0'*14+'1,ids_mode&ids_mode=Y'
LOGIN_START=DSF+'/IdentityServer/connect/authorize?'+urlencode(dict(client_id='ClassicWeb',scope='openid DSF email',response_mode='query',response_type='code',redirect_uri=LOGINCHECK))
# D550: C2 again after PAUL's anonymous answer, at most len(C2_WAITS) times, after these waits in seconds: the browser
# sent C2 51–194 ms after C1 (0.25 s covers it), C1 itself took 0.7–1.4 s (1 s, then 2 s for a slower server).
C2_WAITS=(0.25,1.0,2.0)
SLEEP=time.sleep;CLOCK=time.monotonic  # injected in the tests: no real sleeping
_FIELDS={'ReturnUrl','CancelUrl','Username','Password','RememberLogin','button','__RequestVerificationToken'}


class PaulLoginError(ValueError):
    """`comparison`: the failed check of the chain as a fixed name, never a value (field-fixes-2 §2, D410);
    `page`: value-free fingerprint of an unrecognised C1 or C2 page (D540)."""
    def __init__(self,error,comparison=None,page=None):
        super().__init__(error.value);self.error=error;self.comparison=comparison;self.page=page


# D410: an expected exception class after A4 names itself by a fixed value
_CAUGHT={NetError:'net_error',ResponseTooLarge:'response_too_large',ReplyWithheld:'reply_withheld',
         PolicyRejected:'policy_rejected',SecretTooShort:'secret_too_short'}


def _reply(a,rule,step):
    if not isinstance(a,Reply) or a.rule!=rule:
        if isinstance(a,Reply):a.close()
        raise PaulLoginError(ErrorCode.PAUL_LOGIN_CHAIN,step+'_reply')
    return a


def _text(a,step):
    if a.status!=200:raise PaulLoginError(ErrorCode.PAUL_LOGIN_CHAIN,step+'_status')
    try:return a.content(max_bytes=2*1024*1024).decode('utf-8-sig')
    except UnicodeError:raise PaulLoginError(ErrorCode.PAUL_LOGIN_CHAIN,step+'_encoding') from None


def _form(text,register,url):
    """Observed 2026-11-08 (D380): action "" posts back to the page URL, CancelUrl is empty,
    RememberLogin comes as checkbox plus hidden field (ASP.NET)."""
    try:
        soup=BeautifulSoup(text,'html.parser');forms=soup.select('form')
        if len(forms)!=1:raise ValueError('form')
        form=forms[0];target=urlsplit(urljoin(url,form.get('action','')))
        if form.get('method','').lower()!='post' or (target.scheme,target.netloc,target.path)!=('https',rules.HOST_PAUL_DSF,'/IdentityServer/Account/Login'):raise ValueError('form target')
        controls=form.select('input[name],button[name],select[name],textarea[name]')
        names=[x['name'] for x in controls];remember=names.count('RememberLogin')
        if set(names)!=_FIELDS or remember>2 or len(names)!=len(_FIELDS)+remember-1:raise ValueError('form fields')
        payload={x['name']:x.get('value','') for x in controls}
        for name in ('ReturnUrl','CancelUrl'):
            if name=='CancelUrl' and payload[name]=='':continue
            if not payload[name].startswith('/IdentityServer/connect/authorize/callback?'):raise ValueError('return jump')
            register.remember(payload[name])
        register.remember(payload['__RequestVerificationToken'])
        if not payload['__RequestVerificationToken']:raise ValueError('token missing')
        return payload
    except (ValueError,SecretTooShort,TypeError,AttributeError):
        raise PaulLoginError(ErrorCode.PAUL_LOGIN_FORM) from None


def _page_kind(soup,text,check):
    """D452, D480: a page without the expected element names its kind with a fixed value, never a value of the page."""
    if soup.select('form'):return check+'_form'
    if re.search(r'(?:window|document)\.location|location\.(?:href|replace|assign)',text):return check+'_script'
    return check


def _unrecognised(reply,text,comparison,session=None,third=()):
    """D540: the failed C1/C2 check with the value-free fingerprint of the page; the numbers only as markers."""
    number=third[0][2:] if third and re.fullmatch(r'-N[0-9]{12,}',third[0]) else None
    try:page=fingerprint(text,reply.head.get('content-type'),session=session,third=number)
    except Exception:page=None  # PCF-R1: the diagnosis must never replace the failed check
    return PaulLoginError(ErrorCode.PAUL_LOGIN_CHAIN,comparison,page)


def _outcome(c2,text,ids,session,third):
    """D550: `dispatch` (own #sessionId), `anonymous` (PAUL answered for the anonymous session without ours, judged by
    the D540 fingerprint) or `other`; only `anonymous` lets C2 go again."""
    if len(ids)==1 and ids[0].get_text(strip=True)==session:return 'dispatch'
    page=_unrecognised(c2,text,'c2',session,third).page
    markers=page['markers'] if page else ()
    return 'anonymous' if 'session_anonymous' in markers and 'session_first' not in markers else 'other'


def _log_chain(environment,c1,c2,gap):
    """D550: one value-free line per login with the facts of C1 and the first C2; never stops the login."""
    try:facts=chain(c1.facts,c2.facts,gap=gap)
    except Exception:return
    environment.log.event(source='paul',step='paul_chain',chain=facts)


def _refused(a3,register):
    """A3 answered with 200 and the login form of A2 again: refused, cause open (plan scheduler §5.2, D194)."""
    try:_form(_text(a3,'a3'),register,a3.url)
    except PaulLoginError:return False
    return True


def log_in(environment):
    client=environment.client;context=environment.context;register=environment.register
    if context.aborted or context.count_sent('A3'):
        raise PaulLoginError(context.aborted or ErrorCode.PAUL_LOGIN_CHAIN,'a3_sent')
    attempt=False
    try:
        with _reply(client.send('GET',LOGIN_START),'A1','a1') as a1:
            if a1.status!=302:raise PaulLoginError(ErrorCode.PAUL_LOGIN_CHAIN,'a1_status')
            a2=_reply(client.redirect(a1),'A2','a2')
        with a2:form=_form(_text(a2,'a2'),register,a2.url)
        if environment.credentials is None:raise PaulLoginError(ErrorCode.CREDENTIALS_MISSING)
        form.update({'Username':environment.credentials.user,'Password':environment.credentials.user_password,'RememberLogin':'false','button':'login'})
        attempt=True
        login_report.report('attempt','paul')  # D470: before the credentials leave
        with _reply(client.send('POST',DSF+'/IdentityServer/Account/Login',form=form),'A3','a3') as a3:
            if a3.status==200 and _refused(a3,register):
                login_report.report('refused','paul')
                context.abort(ErrorCode.LOGIN_REFUSED)
                raise PaulLoginError(ErrorCode.LOGIN_REFUSED)
            destination=urljoin(a3.url,a3.head.get('location',''))
            if a3.status!=302 or normalize(destination)!=context.a4_destination:
                context.abort(ErrorCode.LOGIN_FAILED)
                raise PaulLoginError(ErrorCode.LOGIN_FAILED)
            attempt=False
            login_report.report('accepted','paul')  # A3 to the bound A4 destination: credentials accepted
            a4=_reply(client.redirect(a3),'A4','a4')
        # After the bound A4 an error means an incomplete PAUL area.
        attempt=False
        with a4:
            if a4.status!=302:raise PaulLoginError(ErrorCode.PAUL_LOGIN_CHAIN,'a4_status')
            destination=urljoin(a4.url,a4.head.get('location',''));q=parse_qs(urlsplit(destination).query)
            for name in ('code','session_state'):
                if len(q.get(name,()))!=1:raise PaulLoginError(ErrorCode.PAUL_LOGIN_CHAIN,'a4_query')
                register.remember(q[name][0])
            c1=_reply(client.redirect(a4),'C1','c1')
        with c1:
            text=_text(c1,'c1');finished=CLOCK();soup=BeautifulSoup(text,'html.parser')
            refresh=c1.head.get('refresh')
            if refresh is None:
                metas=[m for m in soup.select('meta[http-equiv]') if m['http-equiv'].casefold()=='refresh']
                if len(metas)!=1:raise _unrecognised(c1,text,_page_kind(soup,text,'c1_refresh'))
                refresh=metas[0].get('content','')
            m=re.fullmatch(r'\s*[0-9]+\s*;\s*url\s*=\s*(.+)',refresh,re.I)
            if not m:raise _unrecognised(c1,text,'c1_refresh')
            destination=urljoin(c1.url,m[1].strip(' \"\''));query=parse_qs(urlsplit(destination).query)
            args=query.get('ARGUMENTS',[])
            n=re.match(r'-N([0-9]{15})(?:,|$)',args[0]) if len(args)==1 else None
            if not n:raise _unrecognised(c1,text,'c1_session')
            session=n[1];register.remember(session);context.set_paul_session(session)
            third=args[0].split(',')[2:3]  # observed -N<number>; only to name a failed C2 check (D480, D540)
            gap=CLOCK()-finished
            c2=_reply(client.destination(destination,kind='refresh',from_=c1),'C2','c2')
        _log_chain(environment,c1,c2,gap)
        tries,wait=1,0.0  # not `attempt`: that flag decides login_failed in the handler below
        while True:
            with c2:
                # #sessionId stands on STARTPAGE_DISPATCH, not on MLSSTART (observed, D380).
                text=_text(c2,'c2');soup=BeautifulSoup(text,'html.parser');ids=soup.select('#sessionId')
            outcome=_outcome(c2,text,ids,session,third)
            environment.log.event(source='paul',step='paul_c2_attempt',count=tries,metric='wait_ms',
                                  value=int(wait*1000),comparison=outcome)
            if outcome!='anonymous' or tries>len(C2_WAITS):break
            wait=C2_WAITS[tries-1];SLEEP(wait);tries+=1  # D550: same URL, same cookies, nothing else
            c2=_reply(client.destination(destination,kind='refresh',from_=c1),'C2','c2')
        if not ids:raise _unrecognised(c2,text,_page_kind(soup,text,'c2_session_id_missing'),session,third)
        value=ids[0].get_text(strip=True)
        if len(ids)!=1 or value!=session:  # D480: the failed check by a fixed name, never the value
            kind=('multiple' if len(ids)!=1 else 'third' if ['-N'+value]==third else
                  'anonymous' if value=='0'*14+'1' else 'other')
            raise _unrecognised(c2,text,'c2_session_id_'+kind,session,third)
        m=re.search(r'window\.location\.href\s*=\s*([\'"])(.*?)\1\s*;',text,re.S)
        if not m:raise _unrecognised(c2,text,'c2_redirect',session,third)
        mls=_reply(client.destination(urljoin(c2.url,m[2]),kind='js',from_=c2),'C2','mls')
        with mls:_text(mls,'mls')
        return session
    except PaulLoginError:raise
    except (NetError,ResponseTooLarge,ReplyWithheld,PolicyRejected,SecretTooShort,ValueError) as exc:
        if attempt:
            context.abort(ErrorCode.LOGIN_FAILED)
            raise PaulLoginError(ErrorCode.LOGIN_FAILED) from None
        raise PaulLoginError(ErrorCode.PAUL_LOGIN_CHAIN,_CAUGHT.get(type(exc),'value_error')) from None
