"""Redirects in all Y3 fetch phases; resource and version binding stay strict."""

from urllib.parse import urlsplit

import pytest

from helpers.media_routes import range_route
from helpers.policy_cases import YT_LINK, VIDEO_A
from helpers.testserver import Route
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import State, FileEntry
from upb_sync_core.media.download import Loader, MediaError, _source_identity, sha256
from upb_sync_core.net.context import Origin

SOURCE = 'https://rr1---sn-test.googlevideo.com/videoplayback?itag=137'
TARGET = 'https://rr2---sn-test.googlevideo.com/videoplayback?itag=137'
PATH = 'youtube/'+VIDEO_A


@pytest.fixture
def case(net, tmp_path, monkeypatch):
    call = net.context.start_ytdlp(YT_LINK, 1)
    net.context.remember_link(SOURCE, Origin('Y2', call=call.id, video=call.video))
    a = Storage(tmp_path, net.register, net.log)
    replies = []
    original = net.client.send
    def send(*args, **kw):
        r = original(*args, **kw)
        replies.append(r)
        if r.status in (301,302,303,307,308):
            def forbidden(*args, **kw): raise AssertionError('Redirectbody gelesen')
            r.stream = forbidden
        return r
    monkeypatch.setattr(net.client, 'send', send)
    yield Loader(net.client, a, State()), a, net, replies
    assert all(r.closed for r in replies)
    assert not net.context._y3_replies and net.context._y3_redirect is None
    net.context.stop_ytdlp(call)


def route(n, url, handler):
    u = urlsplit(url)
    n.server.routes[('GET',u.hostname,u.path)] = handler


def load(l, a, payload):
    return l.load_youtube([{'url':SOURCE,'filesize':len(payload),'format_id':'137'}],1,a.root/'data/video.mp4',PATH)


@pytest.mark.parametrize('multiple', [False, True])
def test_first_and_follow_up_ranges_follow_original_source_without_extra_probes(case, multiple):
    l,a,n,_ = case
    payload = b'x'*(10*1024*1024+5 if multiple else 10)
    route(n,SOURCE,lambda req: Route(302,{'Location':TARGET},b'private-redirect-body'))
    route(n,TARGET,range_route(payload))
    ds, vs, equal = load(l,a,payload)
    assert not equal and ds[0].part.read_bytes() == payload
    assert len(n.server.requests) == (6 if multiple else 4)  # head round plus pieces, each with redirect and destination
    assert vs[0]['quellidentitaet'] != _source_identity(SOURCE,PATH,'137')
    for nr in range(0,len(n.server.requests),2):
        x,y = n.server.requests[nr:nr+2]
        assert x.header['Range'] == y.header['Range']
        assert x.header['Accept-Encoding'] == y.header['Accept-Encoding'] == 'identity'


def test_without_etag_pieces_bound_to_redirect_destination_of_head(case):
    """Plan Medien-zweistufig §10 (M21): replaces the single-response fallback; head and pieces end at the same destination."""
    l,a,n,_ = case
    payload = b'x'*(10*1024*1024+5)
    route(n,SOURCE,lambda req: Route(302,{'Location':TARGET},b''))
    route(n,TARGET,range_route(payload, etag=None))
    ds,vs,_ = load(l,a,payload)
    assert ds[0].part.read_bytes() == payload
    assert [r.header['Range'] for r in n.server.requests] == [
        'bytes=0-0','bytes=0-0','bytes=0-10485759','bytes=0-10485759','bytes=10485760-10485764','bytes=10485760-10485764']
    assert vs[0]['quellidentitaet'] == _source_identity(SOURCE,PATH,'137',TARGET)
    assert vs[0]['etag'] is None


@pytest.mark.parametrize('fraction', ['terminal','etag','range','gesamt','encoding'])
def test_follow_up_range_may_no_resource_or_version_mix(case, fraction):
    l,a,n,_ = case
    payload = b'x'*(10*1024*1024+5)
    nr = 0
    def quelle(req):
        nonlocal nr
        nr += 1
        return Route(302,{'Location':TARGET+('&new=1' if fraction=='terminal' and nr==3 else '')},b'')
    normal = range_route(payload)
    def terminal(req):
        r = normal(req)
        if nr == 3:  # head, first piece, follow-up piece
            if fraction == 'etag': r.header['ETag'] = '"new"'
            if fraction == 'range': r.header['Content-Range'] = 'bytes 10485759-10485763/10485765'
            if fraction == 'gesamt': r.header['Content-Range'] = 'bytes 10485760-10485764/10485766'
            if fraction == 'encoding': r.header['Content-Encoding'] = 'gzip'
        return r
    route(n,SOURCE,quelle); route(n,TARGET,terminal)
    a.write(a.root/'data/video.mp4',b'alter bestand')
    with pytest.raises(MediaError) as info: load(l,a,payload)
    assert info.value.error.value == 'youtube_version'
    assert info.value.step == {'terminal':'youtube_redirect_resource','etag':'youtube_validator',
        'range':'youtube_range','gesamt':'youtube_total_size','encoding':'youtube_encoding'}[fraction]
    assert info.value.__context__ is None and info.value.__cause__ is None
    assert not list((a.root/'state').rglob('*.teil'))
    assert (a.root/'data/video.mp4').read_bytes() == b'alter bestand'


@pytest.mark.parametrize('old_redirect',[False,True])
def test_direct_digest_and_cache_against_changed_terminal(case,old_redirect):
    l,a,n,_ = case
    payload = b'x'*10
    route(n,SOURCE,range_route(payload))
    if old_redirect:
        route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
        route(n,TARGET,range_route(payload))
    ds,vs,_ = load(l,a,payload)
    if not old_redirect: assert vs[0]['quellidentitaet'] == _source_identity(SOURCE,PATH,'137')
    destination = a.root/'data/video.mp4'
    a.write(destination,b'kodiert')
    l.state.dateien=[FileEntry(PATH,**ds[0].version,sha256=sha256(destination),lokaler_pfad='data/video.mp4',
                                  kodiert=True,spuren=vs,quellidentitaet=ds[0].quellidentitaet)]
    route(n,SOURCE,lambda req: Route(302,{'Location':TARGET+'&new=1'},b''))
    route(n,TARGET,range_route(payload))
    ds2,vs2,equal = load(l,a,payload)
    assert not equal and ds2 and vs2[0]['quellidentitaet'] != vs[0]['quellidentitaet']


def test_unchanged_redirectcache_needs_no_body(case,monkeypatch):
    l,a,n,replies=case
    payload=b'x'*10
    route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
    route(n,TARGET,range_route(payload))
    ds,vs,_=load(l,a,payload)
    destination=a.root/'data/video.mp4';a.write(destination,b'kodiert')
    l.state.dateien=[FileEntry(PATH,**ds[0].version,sha256=sha256(destination),lokaler_pfad='data/video.mp4',
                                  kodiert=True,spuren=vs,quellidentitaet=ds[0].quellidentitaet)]
    original=n.client.send
    def send(*args,**kw):
        r=original(*args,**kw)
        head_round=kw.get('range')==(0,0) or kw.get('headers',{}).get('Range')=='bytes=0-0'
        if r.status==206 and not head_round:
            def forbidden(*args,**kw):raise AssertionError('Body bei unverändertem Cache')
            r.stream=forbidden
        return r
    monkeypatch.setattr(n.client,'send',send)
    before=len(n.server.requests)
    assert load(l,a,payload)==([],vs,True)
    assert {r.header['Range'] for r in n.server.requests[before:]}=={'bytes=0-0'}


@pytest.mark.parametrize('metadata_entry',['url','sprung'])
def test_source_identity_uses_actual_request_instead_of_mutable_metadata(case,monkeypatch,metadata_entry):
    l,a,n,_=case
    route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
    route(n,TARGET,range_route(b'x'*10))
    original=n.client.send
    def send(*args,**kw):
        r=original(*args,**kw)
        if r.status==206: setattr(r,metadata_entry,SOURCE if metadata_entry=='url' else 0)
        return r
    monkeypatch.setattr(n.client,'send',send)
    _,vs,_=load(l,a,b'x'*10)
    assert vs[0]['quellidentitaet']==_source_identity(SOURCE,PATH,'137',TARGET)


@pytest.mark.parametrize('location', [None,'https://evil.example/private-synthetic-name', 'https://[private-synthetic-name'])
def test_rejected_redirects_without_sensitive_channel_or_exception_chain(case, location):
    l,a,n,_ = case
    route(n,SOURCE,lambda req: Route(302,{} if location is None else {'Location':location},b''))
    with pytest.raises(MediaError) as info: load(l,a,b'x'*10)
    assert info.value.error.value == 'youtube_version'
    assert info.value.step.startswith('youtube_redirect_')
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert len(n.server.requests)==1
    assert 'private-synthetic-name' not in str(n.log_lines())+n.log._stderr.getvalue()+repr(info.value.args)


@pytest.mark.parametrize('hops',[5,6])
def test_loader_respects_chain_limit_and_closes_all_replies(case,hops):
    from urllib.parse import parse_qs
    l,a,n,_ = case
    def quelle(req):
        nr = int(parse_qs(urlsplit(req.path).query).get('hop',['0'])[0])
        if nr < hops: return Route(302,{'Location':f'/videoplayback?hop={nr+1}'},b'')
        return range_route(b'x'*10)(req)
    route(n,SOURCE,quelle)
    if hops == 5:
        assert load(l,a,b'x'*10)[0][0].part.read_bytes() == b'x'*10
    else:
        with pytest.raises(MediaError) as info: load(l,a,b'x'*10)
        assert info.value.step == 'youtube_redirect_limit'
    assert len(n.server.requests) == (12 if hops == 5 else 6)  # head and piece each follow the whole chain


@pytest.mark.parametrize('length',[9,11])
def test_body_size_after_redirect_stays_strict(case,monkeypatch,length):
    import httpx
    l,a,n,_ = case
    nr = 0
    def reply(checked):
        nonlocal nr
        nr += 1
        if str(checked.request().url) == SOURCE:
            return httpx.Response(302,headers={'Location':TARGET},stream=httpx.ByteStream(b''))
        if checked.request().headers.get('Range') == 'bytes=0-0':  # head round correct
            return httpx.Response(206,headers={'ETag':'"v1"','Content-Range':'bytes 0-0/10'},
                                  stream=httpx.ByteStream(b'x'))
        return httpx.Response(206,headers={'ETag':'"v1"','Content-Range':'bytes 0-9/10'},
                              stream=httpx.ByteStream(b'x'*length))
    monkeypatch.setattr(n.client._transport,'send',reply)
    with pytest.raises(MediaError) as info: load(l,a,b'x'*10)
    assert info.value.step == ('youtube_body_too_short' if length==9 else 'youtube_body_too_long')
    assert nr==4 and not list((a.root/'state').rglob('*.teil'))


def test_net_error_in_destination_hop_closes_reply_without_exception_text(case,monkeypatch):
    import httpx
    from upb_sync_core.net.response import NetError
    l,a,n,_=case
    route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
    original=n.client._transport.send
    def send(request):
        if str(request.request().url)==TARGET: raise httpx.ReadTimeout('synthetic-private-exception-url')
        return original(request)
    monkeypatch.setattr(n.client._transport,'send',send)
    with pytest.raises(NetError) as info: load(l,a,b'x'*10)
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert 'synthetic-private' not in str(n.log_lines())+n.log._stderr.getvalue()+repr(info.value.args)


def test_raw_header_error_after_redirect_has_no_exception_chain(case,monkeypatch):
    import httpx
    l,a,n,_=case
    def reply(request):
        if str(request.request().url)==SOURCE:
            return httpx.Response(302,headers={'Location':TARGET},stream=httpx.ByteStream(b''))
        return httpx.Response(206,headers={'ETag':'"v1"','Content-Range':'bytes 0-9/10',
                                          'Content-Length':'synthetic-private-header'},stream=httpx.ByteStream(b''))
    monkeypatch.setattr(n.client._transport,'send',reply)
    with pytest.raises(MediaError) as info: load(l,a,b'x'*10)
    assert info.value.step=='youtube_first_head'
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert 'synthetic-private' not in str(n.log_lines())+n.log._stderr.getvalue()+repr(info.value.args)


def test_error_closing_redirect_also_closes_destination(case,monkeypatch):
    import httpx
    from upb_sync_core.net.response import NetError
    l,a,n,_=case
    route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
    route(n,TARGET,range_route(b'x'*10))
    original=n.client.send
    def send(*args,**kw):
        r=original(*args,**kw)
        if r.status==302:
            close=r._response.close
            def error():
                close()
                raise httpx.CloseError('synthetic-private-close-exception')
            r._response.close=error
        return r
    monkeypatch.setattr(n.client,'send',send)
    with pytest.raises(NetError) as info: load(l,a,b'x'*10)
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert 'synthetic-private' not in str(n.log_lines())+n.log._stderr.getvalue()+repr(info.value.args)


@pytest.mark.parametrize('mode',['dry_run','cache','status'])
@pytest.mark.parametrize('both_errors',[False,True])
def test_all_track_replies_despite_close_error_close(case,monkeypatch,mode,both_errors):
    """Never two open Y3 responses (plan Medien-zweistufig §10): the first close error ends the track."""
    import httpx
    from upb_sync_core.net.response import NetError
    l,a,n,replies=case
    call=n.context.current_call
    source2=SOURCE.replace('137','140');target2=TARGET.replace('137','140')
    n.context.remember_link(source2,Origin('Y2',call=call.id,video=call.video))
    streams=[]
    class Stream(httpx.SyncByteStream):
        def __init__(self,nr,payload):self.nr,self.payload,self.closed=nr,payload,False
        def __iter__(self):yield self.payload
        def close(self):
            self.closed=True
            if self.nr==1:raise httpx.CloseError('synthetic-private-first-close')
            if self.nr==3 and both_errors:raise httpx.ReadTimeout('synthetic-private-second-close')
    def send(checked):
        req=checked.request()
        head=req.headers.get('Range')=='bytes=0-0'
        stream=Stream(len(streams),b'x' if head else b'x'*10);streams.append(stream)
        if req.url.host=='rr1---sn-test.googlevideo.com':
            return httpx.Response(302,headers={'Location':str(req.url.copy_with(host='rr2---sn-test.googlevideo.com'))},stream=stream)
        return httpx.Response(503 if mode=='status' and len(streams)==4 else 206,
            headers={'ETag':'"v1"','Content-Range':'bytes 0-0/10' if head else 'bytes 0-9/10',
                     'Content-Length':'1' if head else '10'},stream=stream)
    monkeypatch.setattr(n.client._transport,'send',send)
    destination=a.root/'data/video.mp4';a.write(destination,b'alter bestand')
    spuren=[{'url':url,'filesize':10,'format_id':fmt} for url,fmt in ((SOURCE,'137'),(source2,'140'))]
    if mode=='dry_run':a.dry_run=True
    if mode=='cache':
        version={'etag':'"v1"','groesse':10,'last_modified':None}
        vs=[{'format_id':fmt,'quellidentitaet':_source_identity(url,PATH,fmt,target),**version}
            for url,fmt,target in ((SOURCE,'137',TARGET),(source2,'140',target2))]
        l.state.dateien=[FileEntry(PATH,**version,sha256=sha256(destination),lokaler_pfad='data/video.mp4',
                                     kodiert=True,spuren=vs,quellidentitaet=vs[0]['quellidentitaet'])]
    with pytest.raises(NetError) as info:l.load_youtube(spuren,1,destination,PATH)
    assert info.value.kind=='netz'  # first cleaned error stays authoritative
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert len(streams)==len(replies)==2  # redirect and head of the first track; no further one opens afterwards
    assert all(r.closed for r in replies) and all(s.closed for s in streams)
    assert not n.context._y3_replies and n.context._y3_redirect is None
    assert destination.read_bytes()==b'alter bestand'
    assert 'synthetic-private' not in str(n.log_lines())+n.log._stderr.getvalue()+repr(info.value.args)


def test_productive_panda_youtube_redirect_and_strict_f_report(net,tmp_path,clips,monkeypatch,capsys):
    import json
    from datetime import UTC,datetime
    from helpers.panda_routes import PandaRoutes,PandaScenario,HOST
    from helpers.media_routes import youtube_replay
    from upb_sync import cli
    from upb_sync_core.output.pilot_report import evaluate
    from upb_sync_core.secret.credentials import Credentials
    from upb_sync_core.net.transport import Transport
    from upb_sync.sources.panda import PandaSource

    r=PandaRoutes(net.server)
    scenario=PandaScenario(r,four=False)
    def page(req):
        page=scenario.activity(req)
        page.body=page.body.replace(b'<p>Seitentext</p>',f'<a href="{YT_LINK}">Video</a>'.encode())
        return page
    net.server.routes[('GET',HOST,'/mod/page/view.php')]=page
    youtube_replay(net,clips)
    original=net.server.routes[('GET','rr1---sn-test.googlevideo.com','/videoplayback')]
    private='synthetic-private-location-value'
    net.server.routes[('GET','rr1---sn-test.googlevideo.com','/videoplayback')]=lambda req: Route(
        302,{'Location':'https://rr2---sn-test.googlevideo.com'+req.path+'&token='+private},b'')
    net.server.routes[('GET','rr2---sn-test.googlevideo.com','/videoplayback')]=original
    for name in ('data','state','submissions','config'): (tmp_path/name).mkdir(exist_ok=True)
    def credentials(path,register,**kw):
        z=Credentials('synthetic-operator-name','synthetic-operator-password')
        register.remember(z.user); register.remember(z.user_password)
        return z
    monkeypatch.setenv('PANDA_ROOT',str(tmp_path))
    monkeypatch.setenv('PANDA_RUN_ID','fedcba9876543210')
    monkeypatch.setattr(cli,'load_credentials',credentials)
    monkeypatch.setattr(cli,'Transport',lambda: Transport(net.redirected))
    monkeypatch.setitem(cli.SOURCES,'panda',lambda kurs:PandaSource(kurs=kurs,now=datetime(2026,10,28,10,tzinfo=UTC)))
    from upb_sync_core.storage import state as status
    from upb_sync_core.storage.storage import Storage
    from upb_sync_core.secret.register import SecretRegister
    state_now=status.newer_service_state()  # running encoding service (plan Medien-zweistufig §7.3)
    state_now['herzschlag']=status.timestamp(datetime.now(UTC))
    status.save_service_state(Storage(tmp_path,SecretRegister(),net.log),state_now)
    assert cli.main(['--source','panda','--course','980011']) == 0
    (log,)= [p for p in (tmp_path/'logs').iterdir() if p.stat().st_size and
              json.loads(p.read_text().splitlines()[0])['run']=='fedcba9876543210']
    report=evaluate(log,quelle='panda',kurs=980011)
    assert report['complete'] and report['requests']['Y3']==8  # per track head and one piece, each via redirect
    assert sum(report['requests'].values())==len(net.server.requests)
    assert report['ffmpeg']['succeeded']==0  # encoding happens only in the encoding service (D58)
    assert len(status.load(Storage(tmp_path,SecretRegister(),net.log)).kodierung)==1
    assert private not in log.read_text()+capsys.readouterr().err
    assert all(private not in p.read_text() for p in (tmp_path/'state').rglob('*.json'))
    lines=[json.loads(z) for z in log.read_text().splitlines()]
    for fraction in ('fehlender_request','diagnose_als_request'):
        copy_item=json.loads(json.dumps(lines))
        if fraction=='fehlender_request':
            copy_item.remove(next(z for z in copy_item if z.get('rule')=='Y3' and 'duration_ms' in z))
        else: next(z for z in copy_item if z.get('step')=='youtube_redirect')['method']='GET'
        path=tmp_path/(fraction+'.log');path.write_text('\n'.join(json.dumps(z) for z in copy_item)+'\n')
        assert not evaluate(path,quelle='panda',kurs=980011)['complete']
