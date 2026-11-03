"""Unabhängige Reviewfälle APB-R1–R5 und ihre normalen Gegenkontrollen."""

from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from helpers.media_routes import range_route
from helpers.panda_routes import HOST, PANDA, PandaScenario, page
from media.conftest import clips
from panda_sync.storage.storage import PathInvalid
from panda_sync.storage.state import State, load
from panda_sync.output.errors import ErrorCode
from panda_sync.run import exit_code
from panda_sync.media.job import Kind
from panda_sync.net.response import Reply
from panda_sync.net.context import YtDlpRejected
from panda_sync.net.subprocesses import FfmpegError
from panda_sync.sources.panda import PandaSource
from panda_sync.sources.panda.activities import ActivityPage
from panda_sync.sources.panda.course_list import CourseEntry
from panda_sync.sources.panda.writing import paths_for, write_course
from tests.sources.panda.test_run_panda import NOW, fake_media, fresh_run
from tests.sources.panda.test_writing import structure


@pytest.mark.parametrize('symlink', [True, False])
def test_r1_recheck_moved_output_before_noop(panda, monkeypatch, symlink):
    u,_=panda
    kurs=CourseEntry(980011,'Alt.WS2627','Kurs',0,True)
    s=structure()
    state=State()
    soup=BeautifulSoup('', 'html.parser')
    pages={9900001:ActivityPage('<p>Aufgabentext</p>')}
    before=paths_for(u.storage,kurs,'WS2026-27',s)
    write_course(u,kurs,'WS2026-27',s,before,soup,pages,{},(),state)
    old=before.activities[9900001]/'anweisung.md'
    content,mtime=old.read_bytes(),old.stat().st_mtime_ns
    extern=u.storage.root.parent/(u.storage.root.name+'-extern.md')
    extern.write_bytes(content)
    if symlink:
        old.unlink()
        old.symlink_to(extern)
    new=replace(kurs,shortname='Neu.WS2627')
    destinations=paths_for(u.storage,new,'WS2026-27',s)
    reads=[]
    original=Path.read_bytes

    def was_read(p):
        if p.is_symlink():
            reads.append(p)
        return original(p)

    monkeypatch.setattr(Path,'read_bytes',was_read)
    if symlink:
        with pytest.raises(PathInvalid):
            write_course(u,new,'WS2026-27',s,destinations,soup,pages,{},(),state)
        assert not reads
        assert extern.read_bytes()==content
    else:
        write_course(u,new,'WS2026-27',s,destinations,soup,pages,{},(),state)
        destination=destinations.activities[9900001]/'anweisung.md'
        assert destination.read_bytes()==content and destination.stat().st_mtime_ns==mtime
        assert not before.kurs.exists()


def _forum(scenario):
    state=scenario.statuses[980011]
    state['section'][0]['cmlist'].append('9900090')
    state['cm'].append({'id':'9900090','name':'News','module':'forum',
                        'sectionid':state['section'][0]['id'],'uservisible':True})


@pytest.mark.parametrize('ux,mode,ok', [(None,None,True),('0',None,True),(None,'1',True),
                                     ('0','1',True),(None,'4',False),('1',None,False)])
def test_r2_missing_preferences_in_full_path(panda, net, monkeypatch, ux, mode, ok):
    u,r=panda
    scenario=PandaScenario(r,four=False)
    _forum(scenario)
    r.functions['core_user_get_user_preferences']=lambda a: {'preferences':[{
        'name':a['name'],'value':ux if a['name']=='forum_useexperimentalui' else mode}], 'warnings':[]}
    fake_media(monkeypatch,net)
    result=PandaSource(now=NOW).sync(u)
    assert exit_code(result)==(0 if ok else 1)
    assert bool(list((u.storage.root/'data').rglob('*__980011/kurs.json')))==ok
    assert any(a.path.startswith('/mod/forum/view.php') for a in net.server.requests)==ok
    assert not any(b'core_user_set_' in a.body or b'core_user_update_' in a.body for a in net.server.requests)


def test_r3_p4_descriptions_all_activities_without_detail_loss(panda, net, monkeypatch):
    u,r=panda
    scenario=PandaScenario(r,four=False)
    original=scenario.course
    file=PANDA+'/pluginfile.php/960001/mod_quiz/intro/0/hinweise.pdf'

    def course(request):
        route=original(request)
        for cmid,text in [(9900003,'Quizhinweis'),(9900001,'Seitenhinweis'),(9900023,'Aufgabenhinweis')]:
            node=f'<div class="activity-altcontent activity-description"><p>{text}</p>'
            if cmid==9900003:
                node+=f'<a href="{file}">Anhang</a>'
            node+='</div>'
            route.body=route.body.replace(f'id="module-{cmid}">'.encode(),f'id="module-{cmid}">{node}'.encode())
        return route

    r.server.routes[('GET',HOST,'/course/view.php')]=course
    calls=fake_media(monkeypatch,net)
    assert exit_code(PandaSource(now=NOW).sync(u))==0
    markdown='\n'.join(p.read_text() for p in (u.storage.root/'data').rglob('*.md'))
    assert 'Quizhinweis' in markdown and 'Seitenhinweis' in markdown
    detail=next((u.storage.root/'data').rglob('*__m9900001/anweisung.md'))
    assert 'Seitentext' in detail.read_text()
    assert not any(a.path.startswith(('/mod/quiz/view.php','/mod/quiz/review.php')) for a in net.server.requests)
    links=[l for _,_,ls in calls for l in ls if l.url==file]
    assert len(links)==1 and links[0].dir.name.endswith('__m9900003')
    assert u.context.origins(file)[0].rule=='P4'
    with u.client.send('GET',file,kurs=980011):
        pass
    assignment=next((u.storage.root/'data').rglob('*__m9900023/anweisung.md'))
    old=(assignment.read_bytes(),assignment.stat().st_mtime_ns)
    scenario.graded.add(9900023)
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net)))==0
    assert (assignment.read_bytes(),assignment.stat().st_mtime_ns)==old
    assert not any(a.path.startswith(('/mod/quiz/view.php','/mod/quiz/review.php')) for a in net.server.requests)


@pytest.mark.parametrize('destination,video', [
    ('https://www.youtube.com/watch?v=abcdefghijk',True),
    ('https://youtu.be/abcdefghijk',True),
    ('https://example.org/watch?v=abcdefghijk',False),
    ('https://www.youtube.com/playlist?list=PLsynthetisch',False),
    # E canonicalisiert eine explizite Video-ID und setzt noplaylist=True.
    ('https://www.youtube.com/watch?v=abcdefghijk&list=PLsynthetisch',True),
    ('https://www.youtube.com/channel/synthetisch',False),
])
def test_r4_url_redirect_video_job_or_only_link_data(panda, net, monkeypatch, destination, video):
    u,r=panda
    scenario=PandaScenario(r,four=False)
    scenario.statuses[980013]['cm'][0]['module']='url'
    net.server.route('GET',HOST,'/mod/url/view.php',status=303,header={'Location':destination})
    calls=fake_media(monkeypatch,net)
    assert exit_code(PandaSource(now=NOW).sync(u))==0
    links=[l for _,_,ls in calls for l in ls if l.kind==Kind.YOUTUBE]
    assert bool(links)==video
    assert all(a.host==HOST for a in net.server.requests)
    if video:
        assert links[0].url==destination and u.context.origins(destination)[0].rule=='P5'
        call=u.context.start_ytdlp(destination,980013)
        assert call.start_url=='https://www.youtube.com/watch?v=abcdefghijk'
        u.context.stop_ytdlp(call)
    else:
        with pytest.raises(YtDlpRejected):
            u.context.start_ytdlp(destination,980013)


def _active_service(u):
    """Laufender Kodierdienst mit frischem Herzschlag (Plan Medien-zweistufig §7.3)."""
    from datetime import UTC, datetime
    from panda_sync.storage import state as status
    state_now=status.load_service_state(u.storage) or status.newer_service_state()
    state_now['herzschlag']=status.timestamp(datetime.now(UTC))
    status.save_service_state(u.storage,state_now)


def _service(u, monkeypatch, *, encodes, fails):
    """Dienst arbeitet die Warteschlange ab; zählt Kodierungen, optional mit Kodierfehler (D63)."""
    from contextlib import contextmanager
    from helpers.encoding_service import encode_jobs
    from panda_sync.media import encoding_service
    original=encoding_service.encode_stream

    @contextmanager
    def count(*args,**kwargs):
        encodes.append(args[0])
        if fails:
            raise FfmpegError(ErrorCode.FFMPEG_ERROR)
        with original(*args,**kwargs) as stream:
            yield stream

    with monkeypatch.context() as m:
        m.setattr(encoding_service,'encode_stream',count)
        return encode_jobs(u.storage)


def test_r4_youtube_redirect_with_productive_e_exported_video(panda, net, clips, monkeypatch):
    from helpers.media_routes import youtube_replay
    from helpers.policy_cases import YT_LINK

    u,r=panda
    scenario=PandaScenario(r,four=False)
    scenario.statuses[980013]['cm'][0]['module']='url'
    net.server.route('GET',HOST,'/mod/url/view.php',status=303,header={'Location':YT_LINK})
    youtube_replay(net,clips)
    _active_service(u)
    quelle=PandaSource(now=NOW)
    assert exit_code(quelle.sync(u))==0
    (destination,)=quelle.pending_files[980013]
    assert not destination.exists() and any(a.host.endswith('googlevideo.com') for a in net.server.requests)
    assert _service(u,monkeypatch,encodes=[],fails=False).dateien=={destination}
    (video,)=list((u.storage.root/'data').rglob('*.mp4'))
    assert video==destination and video.stat().st_size>0


@pytest.mark.parametrize('first_encoding_missing', [False,True])
def test_r5_second_course_moved_after_first_e_call_no_reload(panda, net, clips, monkeypatch, first_encoding_missing):
    u,r=panda
    scenario=PandaScenario(r,four=False)
    scenario.statuses[980013]['cm'][0]['module']='resource'
    second='/pluginfile.php/960001/mod_resource/content/0/datei9900045.pdf'
    first='/pluginfile.php/960001/mod_page/content/0/erstes.mp4'
    for path in (first,second):
        net.server.routes[('GET',HOST,path)]=range_route(clips['aac'].read_bytes(),**{'Content-Type':'video/mp4'})
    original_activity=scenario.activity
    phase=[0]

    def activity(request):
        route=original_activity(request)
        if phase[0] and 'id=9900001' in request.path:
            route.body=route.body.replace(b'Seitentext',f'Seitentext <video src="{PANDA+first}"></video>'.encode())
        return route

    r.server.routes[('GET',HOST,'/mod/page/view.php')]=activity
    encodes,bodies,queues=[],[],[]
    original_stream=Reply.stream

    def stream(reply,*args,**kwargs):
        if reply.rule=='P7':
            bodies.append(reply.url)
        yield from original_stream(reply,*args,**kwargs)

    monkeypatch.setattr(Reply,'stream',stream)
    _active_service(u)
    counts=[]
    previous=None
    unchanged=None
    requests=[]
    for n in range(3):
        phase[0]=n
        if n==1:
            scenario.kurse[980013]['shortname']='Langzeitkurs umbenannt'
        run=u if n==0 else fresh_run(u,net)
        result=PandaSource(now=NOW).sync(run)
        # Ein verworfener Auftrag erscheint im folgenden PANDA-Lauf als Meldung (D63).
        assert exit_code(result)==(1 if n==1 and first_encoding_missing else 0)
        state=load(run.storage)
        assert all(part.is_file() for a in state.kodierung.values()
                   for part in (run.storage.root/'state/teile'/f'{e}.teil' for e in a['eingaben']))
        queues.append(sorted(a['kurs'] for a in state.kodierung.values()))
        if n>=1:
            current=next((run.storage.root/'data').rglob('*__980013'))
            assert current!=previous and not previous.exists()
            assert all(not (run.storage.root/e.lokaler_pfad).is_relative_to(previous) for e in state.dateien)
            assert all(not (run.storage.root/t['ziel']).is_relative_to(previous) for t in state.teile.values())
            assert all(not p.is_relative_to(previous) for p in run._media_run.occupied)
        _service(run,monkeypatch,encodes=encodes,fails=first_encoding_missing and n==0)
        state=load(run.storage)
        assert not state.kodierung and not state.teile and not list((run.storage.root/'state/teile').glob('*.teil'))
        assert all((run.storage.root/e.lokaler_pfad).exists() for e in state.dateien)
        if n==0:
            previous=next((run.storage.root/'data').rglob('*__980013'))
            if not first_encoding_missing:
                (video,)=list(previous.rglob('*.mp4'))
                unchanged=(video.read_bytes(),video.stat().st_mtime_ns)
        elif unchanged is not None:
            current=next((run.storage.root/'data').rglob('*__980013'))
            (video,)=list(current.rglob('*.mp4'))
            assert (video.read_bytes(),video.stat().st_mtime_ns)==unchanged
        counts.append((len(bodies),len(encodes)))
        requests.append(sum(a.path.split('?')[0] in (first,second) for a in net.server.requests))
    # Nach einem Kodierfehler lädt der nächste Sync das Original neu (D63); sonst keine Neuladung.
    assert counts==([(1,1),(3,3),(3,3)] if first_encoding_missing else [(1,1),(2,2),(2,2)])
    assert queues==([[980013],[980011,980013],[]] if first_encoding_missing else [[980013],[980011],[]])
    assert requests==[1,3,5]


def test_r5_youtube_tracks_after_encoding_error_and_course_move(panda, net, clips, monkeypatch):
    from helpers.media_routes import youtube_replay
    from helpers.policy_cases import YT_LINK

    u,r=panda
    scenario=PandaScenario(r,four=False)
    scenario.statuses[980013]['cm'][0]['module']='url'
    net.server.route('GET',HOST,'/mod/url/view.php',status=303,header={'Location':YT_LINK})
    youtube_replay(net,clips)
    original_stream=Reply.stream
    encodes,bodies=[],[]

    def stream(reply,*args,**kwargs):
        if reply.rule=='Y3':
            bodies.append(reply.url)
        yield from original_stream(reply,*args,**kwargs)

    monkeypatch.setattr(Reply,'stream',stream)
    _active_service(u)
    counts=[]
    old=None
    requests=[]
    unchanged=None
    for n in range(3):
        if n==1:
            scenario.kurse[980013]['shortname']='YouTube-Kurs umbenannt'
        run=u if n==0 else fresh_run(u,net)
        assert exit_code(PandaSource(now=NOW).sync(run))==(1 if n==1 else 0)
        state=load(run.storage)
        if n==0:
            old=next((run.storage.root/'data').rglob('*__980013'))
            assert len(state.teile)==2 and len(state.kodierung)==1
            assert all(t['vollstaendig'] for t in state.teile.values())
        else:
            assert not old.exists()
            assert all(not (run.storage.root/t['ziel']).is_relative_to(old) for t in state.teile.values())
        _service(run,monkeypatch,encodes=encodes,fails=n==0)
        state=load(run.storage)
        assert not state.teile and not list((run.storage.root/'state/teile').glob('*.teil'))
        if n>=1:
            assert all(not (run.storage.root/e.lokaler_pfad).is_relative_to(old) for e in state.dateien)
            (entry,)=state.dateien
            assert entry.kodiert and len(entry.spuren)==2
            video=run.storage.root/entry.lokaler_pfad
            assert video.is_file()
            if n==1:
                unchanged=(video.read_bytes(),video.stat().st_mtime_ns)
            else:
                assert (video.read_bytes(),video.stat().st_mtime_ns)==unchanged
        counts.append((len(bodies),len(encodes)))
        requests.append(sum(a.host.endswith('googlevideo.com') for a in net.server.requests))
    # Kodierfehler → verworfen → der nächste Sync lädt neu (D63); danach unverändert, nur die Kopfrunde.
    # Je Spur ein Kopf `bytes=0-0` und ein Stück (Plan Medien-zweistufig §10).
    assert counts==[(4,1),(8,2),(10,2)]
    assert requests==[4,8,10]
