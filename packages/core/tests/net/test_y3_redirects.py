"""Y3 location proofs come from real client responses, never from claims."""

from dataclasses import replace

import httpx
import pytest

from helpers.policy_cases import YT_LINK, VIDEO_A
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.response import Reply
from upb_sync_core.net.client import PolicyClient, DestinationRejected
from upb_sync_core.net.client import PolicyRejected
from upb_sync_core.net.context import Origin, Provenance
from upb_sync_core.net.transport import Transport

SOURCE = 'https://rr1---sn-test.googlevideo.com/videoplayback?itag=137'
TARGET = 'https://rr2---sn-test.googlevideo.com/videoplayback?itag=137'


@pytest.fixture
def y3(net):
    a = net.context.start_ytdlp(YT_LINK, 1)
    net.context.remember_link(SOURCE, Origin('Y2', call=a.id, video=VIDEO_A))
    yield net
    net.context.stop_ytdlp(a)


def start(n, *, location=TARGET, status=302):
    n.server.route('GET', 'rr1---sn-test.googlevideo.com', '/videoplayback', status=status,
                   header={} if location is None else {'Location':location})
    return n.client.send('GET', SOURCE, course=1, headers={'Accept-Encoding':'identity', 'X-Private':'synthetic-private-header'},
                           range=(0, 9))


@pytest.mark.parametrize('status', [301, 302, 303, 307, 308])
@pytest.mark.parametrize('relative', [False, True])
def test_redirect_only_bound_with_range_and_without_other_header(y3, status, relative):
    n = y3
    location = '/videoplayback?itag=137&final=1' if relative else TARGET
    with start(n, location=location, status=status) as a:
        b = n.client.redirect(a, course=1)
        assert isinstance(b, Reply)
        with b:
            assert b.rule == 'Y3' and b.hop == 1
        before = n.state_now()
        assert isinstance(n.client.redirect(a, course=1), DestinationRejected)
        assert n.state_now() == before  # the same proof is consumed
    req = n.server.requests[-1]
    assert req.header['Range'] == 'bytes=0-9' and req.header['Accept-Encoding'] == 'identity'
    assert not {'Cookie','Authorization','X-Private'} & req.header.keys()
    assert not n.context.origins(TARGET)
    assert not n.context._y3_replies and n.context._y3_redirect is None


@pytest.mark.parametrize('location', [None, 'https://evil.example/videoplayback',
    'https://rr2---sn-test.googlevideo.com/wrong', 'http://rr2---sn-test.googlevideo.com/videoplayback',
    'https://rr2---sn-test.googlevideo.com:444/videoplayback',
    'https://user@rr2---sn-test.googlevideo.com/videoplayback', YT_LINK,
    'https://[invalid', '/videoplayback?lang=en'])
def test_inadmissible_location_not_in_transport(y3, location):
    with start(y3, location=location) as a:
        before = y3.state_now()
        result = y3.client.redirect(a, course=1)
        assert isinstance(result, DestinationRejected)
        assert y3.state_now() == before
    assert not y3.context._y3_replies and y3.context._y3_redirect is None


@pytest.mark.parametrize('fraction', ['konstruiert', 'fremdclient', 'geschlossen', 'course', 'aufruf', 'video',
    'url', 'rule', 'method', 'chain', 'hop', 'provenance', 'status', 'location', 'js'])
def test_no_authority_through_forged_or_changed_binding(y3, fraction):
    n = y3
    # A destination link that is known anyway must not hide the missing response proof.
    call = n.context.current_call
    n.context.remember_link(TARGET, Origin('Y2', call=call.id, video=VIDEO_A))
    a = start(n)
    client, course = n.client, 1
    if fraction == 'konstruiert':
        a.close()
        a = Reply(httpx.Response(302, headers={'Location':TARGET}), method='GET', url=SOURCE,
                    rule='Y3', chain='Y3', provenance=None)
    elif fraction == 'fremdclient':
        client = PolicyClient(n.context, n.log, n.register, Transport(n.redirected))
    elif fraction == 'geschlossen': a.close()
    elif fraction == 'course': course = 2
    elif fraction == 'aufruf':
        n.context.stop_ytdlp(call)
        n.context.start_ytdlp(YT_LINK, 1)
    elif fraction == 'video': n.context._call = replace(call, video='ZyXwVuTsRq9')
    elif fraction == 'status': a._response.status_code = 200
    elif fraction == 'location': a._head['Location'] = TARGET+'&changed=1'
    elif fraction != 'js':
        setattr(a, fraction, {'url':TARGET, 'rule':'Y1', 'method':'POST', 'chain':'Y1', 'hop':-10,
                          'provenance':Provenance('Y3','location','Y3',1)}[fraction])
    before = n.state_now()
    try:
        result = client.destination(TARGET, kind='js', from_=a, course=1) if fraction == 'js' else client.redirect(a, course=course)
        assert isinstance(result, DestinationRejected)
        assert n.state_now() == before
    finally:
        a.close()
        if client is not n.client: client.close()
    assert not n.context._y3_replies


@pytest.mark.parametrize('hops', [5, 6])
def test_five_hops_no_origin_or_limit_shortcut(y3, hops):
    from urllib.parse import parse_qs, urlsplit
    from helpers.testserver import Route
    n = y3
    def route(req):
        nr = int(parse_qs(urlsplit(req.path).query).get('hop',['0'])[0])
        return Route(200, {}, b'fertig') if nr == hops else Route(302, {'Location':f'/videoplayback?hop={nr+1}'}, b'')
    n.server.routes[('GET','rr1---sn-test.googlevideo.com','/videoplayback')] = route
    a = n.client.send('GET', SOURCE, course=1)
    for _ in range(5):
        old = a
        try: a = n.client.redirect(old, course=1)
        finally: old.close()
        assert isinstance(a, Reply)
    try:
        if hops == 5: assert a.status == 200
        else:
            before = n.state_now()
            assert n.client.redirect(a, course=1).error == ErrorCode.REDIRECT_LIMIT
            assert n.state_now() == before
    finally: a.close()
    assert len(n.server.requests) == 6 and not n.context._y3_replies


@pytest.mark.parametrize('fraction', ['range','encoding','header','host','method','body','course','target','provenance',
                                  'ursprung_entfernt','ursprung_fremdregel','geschlossen'])
def test_redirect_binds_actual_request(y3, monkeypatch, fraction):
    n = y3
    call=n.context.current_call
    n.context.remember_link(TARGET,Origin('Y2',call=call.id,video=call.video))
    a = start(n)
    original = n.client.send
    def manipulated(method, url, **kw):
        if fraction == 'range': kw['headers']['Range'] = 'bytes=1-9'
        if fraction == 'encoding': kw['headers']['Accept-Encoding'] = 'gzip'
        if fraction == 'header': kw['headers']['X-New'] = 'synthetic-private-header'
        if fraction == 'host': kw['headers']['Host'] = 'evil.example'
        if fraction == 'method': method = 'POST'
        if fraction == 'body': kw['content'] = b'synthetic-private-body'
        if fraction == 'course': kw['course'] = 2
        if fraction == 'target': url += '&changed=1'
        if fraction == 'provenance': kw['provenance'] = Provenance('Y3','location','Y3',0)
        if fraction == 'ursprung_entfernt': kw['provenance'] = None
        if fraction == 'ursprung_fremdregel': kw['provenance'] = Provenance('Y1','location','Y1',-10)
        if fraction == 'geschlossen': a.close()
        return original(method, url, **kw)
    monkeypatch.setattr(n.client, 'send', manipulated)
    before = n.state_now()
    try:
        assert isinstance(n.client.redirect(a, course=1), DestinationRejected)
        assert n.state_now() == before and n.context._y3_redirect is None
    finally: a.close()


def test_location_is_read_from_immutable_response_proof(y3,monkeypatch):
    from upb_sync_core.net import client as module_name
    a=start(y3)
    original=module_name._y3_binding
    def changed_during_check(reply):
        binding=original(reply)
        reply._head['Location']=TARGET+'&invented=1'
        return binding
    monkeypatch.setattr(module_name,'_y3_binding',changed_during_check)
    try:
        b=y3.client.redirect(a,course=1)
        assert isinstance(b,Reply)
        with b: assert b.url == TARGET
        assert y3.server.requests[-1].path == '/videoplayback?itag=137'
    finally: a.close()


def test_rejected_stream_body_consumes_redirect_proof(y3,monkeypatch):
    a=start(y3)
    original=y3.client.send
    def reuse(method,url,**kw):
        with pytest.raises(PolicyRejected):
            original(method,url,**kw,content=iter([b'synthetic-private-stream']))
        return original(method,url,**kw)
    monkeypatch.setattr(y3.client,'send',reuse)
    before=y3.state_now()
    try:
        assert isinstance(y3.client.redirect(a,course=1),DestinationRejected)
        assert y3.state_now()==before and y3.context._y3_redirect is None
    finally:a.close()


@pytest.mark.parametrize('kind', ['behauptete_y3_herkunft','ursprung_ohne_nachweis','replay'])
def test_origin_or_provenance_alone_suffice_not(y3, kind):
    n = y3
    call = n.context.current_call
    n.context.remember_link(TARGET,Origin('Y3' if kind=='behauptete_y3_herkunft' else 'Y2',
                                      call=call.id,video=call.video))
    if kind == 'replay':
        with start(n) as a:
            b = n.client.redirect(a,course=1)
            assert isinstance(b,Reply)
            b.close()
    before = n.state_now()
    with pytest.raises(PolicyRejected):
        n.client.send('GET',TARGET,course=1,headers={'Accept-Encoding':'identity','Range':'bytes=0-9'},
                        provenance=None if kind=='behauptete_y3_herkunft' else Provenance('Y3','location','Y3',1))
    assert n.state_now() == before


@pytest.mark.parametrize('name', ['Cookie','Authorization'])
def test_credential_header_create_no_reply_proof(y3,name):
    before = y3.state_now()
    with pytest.raises(PolicyRejected):
        y3.client.send('GET',SOURCE,course=1,headers={name:'synthetic-private-credential'})
    assert y3.state_now() == before and not y3.context._y3_replies


def test_client_end_invalidates_own_open_proofs(y3):
    a = start(y3)
    y3.client.close()
    before = y3.state_now()
    try:
        assert isinstance(y3.client.redirect(a,course=1),DestinationRejected)
        assert y3.state_now() == before and not y3.context._y3_replies
    finally: a.close()


def test_withheld_cookie_reply_created_no_proof(y3,monkeypatch):
    from upb_sync_core.net.response import ReplyWithheld
    replies=[]
    original=y3.client._transport.send
    def send(request):
        r=original(request);replies.append(r);return r
    monkeypatch.setattr(y3.client._transport,'send',send)
    y3.server.route('GET','rr1---sn-test.googlevideo.com','/videoplayback',status=302,
                    header={'Location':TARGET,'Set-Cookie':'invalid=abc'})
    with pytest.raises(ReplyWithheld): y3.client.send('GET',SOURCE,course=1)
    assert all(a.is_closed for a in replies) and not y3.context._y3_replies
