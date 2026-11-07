"""Independent review cases APB-R1–R5 and their normal counter-checks."""

from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from helpers.media_routes import range_route
from helpers.panda_routes import HOST, PANDA, PandaScenario, page
from upb_sync_core.storage.storage import PathInvalid
from upb_sync_core.storage.state import State, load
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import exit_code
from upb_sync.media.job import Kind
from upb_sync_core.net.response import Reply
from upb_sync_core.net.context import YtDlpRejected
from upb_sync_core.net.subprocesses import FfmpegError
from upb_sync.sources.panda import PandaSource
from upb_sync.sources.panda.activities import ActivityPage
from upb_sync.sources.panda.course_list import CourseEntry
from upb_sync.sources.panda.writing import paths_for, write_activity_texts, write_course
from sources.panda.test_run_panda import NOW, fake_media, folder, fresh_run
from sources.panda.test_writing import structure


@pytest.mark.parametrize('symlink', [True, False])
def test_r1_recheck_moved_output_before_noop(panda, monkeypatch, symlink):
    u,_=panda
    course=CourseEntry(980011,'Alt.WS2627','Kurs',0,True)
    s=structure()
    state=State()
    soup=BeautifulSoup('', 'html.parser')
    pages={9900001:ActivityPage('<p>Aufgabentext</p>')}
    before=paths_for(u.storage,course,'WS2026-27',s,state.manifest)
    _, texts=write_course(u,course,'WS2026-27',s,before,soup,pages,(),(),state)
    write_activity_texts(u,state,texts,())
    old=before.activities[9900001]/'instructions.md'
    content,mtime=old.read_bytes(),old.stat().st_mtime_ns
    extern=u.storage.root.parent/(u.storage.root.name+'-extern.md')
    extern.write_bytes(content)
    if symlink:
        old.unlink()
        old.symlink_to(extern)
    new=replace(course,fullname='Kurs neu')
    destinations=paths_for(u.storage,new,'WS2026-27',s,state.manifest)
    reads=[]
    original=Path.read_bytes

    def was_read(p):
        if p.is_symlink():
            reads.append(p)
        return original(p)

    monkeypatch.setattr(Path,'read_bytes',was_read)
    if symlink:
        with pytest.raises(PathInvalid):
            _, texts=write_course(u,new,'WS2026-27',s,destinations,soup,pages,(),(),state)
            write_activity_texts(u,state,texts,())
        assert not reads
        assert extern.read_bytes()==content
    else:
        _, texts=write_course(u,new,'WS2026-27',s,destinations,soup,pages,(),(),state)
        write_activity_texts(u,state,texts,())
        destination=destinations.activities[9900001]/'instructions.md'
        assert destination.read_bytes()==content and destination.stat().st_mtime_ns==mtime
        assert not before.course.exists()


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
    # moodle-coverage D234: the news forum is an element of its own; the course is written either way
    assert '980011' in load(u.storage).manifest['courses']
    area = next(b for b in result if b.name=='panda:announcements:980011')
    assert area.error == (None if ok else ErrorCode.FORUM_PREFERENCE)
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
    detail=folder(u,'activities',9900001)/'instructions.md'
    assert 'Seitentext' in detail.read_text()
    assert not any(a.path.startswith(('/mod/quiz/view.php','/mod/quiz/review.php')) for a in net.server.requests)
    links=[l for _,_,ls in calls for l in ls if l.url==file]
    assert len(links)==1 and links[0].dir==folder(u,'activities',9900003)
    assert u.context.origins(file)[0].rule=='P4'
    with u.client.send('GET',file,course=980011):
        pass
    assignment=folder(u,'activities',9900023)/'instructions.md'
    old=(assignment.read_bytes(),assignment.stat().st_mtime_ns)
    scenario.graded.add(9900023)
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net)))==0
    text=assignment.read_text()  # the grade appears; the course page text stays (plan readability §6.2)
    assert '## Bewertung' in text and 'Aufgabenhinweis' in text and old[0].decode().split('## Beschreibung')[1] in text
    assert not any(a.path.startswith(('/mod/quiz/view.php','/mod/quiz/review.php')) for a in net.server.requests)


@pytest.mark.parametrize('destination,video', [
    ('https://www.youtube.com/watch?v=abcdefghijk',True),
    ('https://youtu.be/abcdefghijk',True),
    ('https://example.org/watch?v=abcdefghijk',False),
    ('https://www.youtube.com/playlist?list=PLsynthetisch',False),
    # E canonicalizes an explicit video ID and sets noplaylist=True.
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
    """Running encoding service with a fresh heartbeat (plan Medien-zweistufig §7.3)."""
    from datetime import UTC, datetime
    from upb_sync_core.storage import state as status
    state_now=status.load_service_state(u.storage) or status.newer_service_state()
    state_now['heartbeat']=status.timestamp(datetime.now(UTC))
    status.save_service_state(u.storage,state_now)


def _service(u, monkeypatch, *, encodes, fails):
    """Service works off the queue; counts encodings, optionally with an encoding error (D63)."""
    from contextlib import contextmanager
    from helpers.encoding_service import encode_jobs
    from upb_sync_encode_videos import encoding_service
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
    source=PandaSource(now=NOW)
    assert exit_code(source.sync(u))==0
    (destination,)=source.pending_files[980013]
    assert not destination.exists() and any(a.host.endswith('googlevideo.com') for a in net.server.requests)
    assert _service(u,monkeypatch,encodes=[],fails=False).files=={destination}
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
            scenario.courses[980013]['fullname']='Zweiter Kurs umbenannt'
        run=u if n==0 else fresh_run(u,net)
        result=PandaSource(now=NOW).sync(run)
        # A discarded job shows up as a report in the following PANDA run (D63).
        assert exit_code(result)==(1 if n==1 and first_encoding_missing else 0)
        state=load(run.storage)
        assert all(part.is_file() for a in state.encoding_jobs.values()
                   for part in (run.storage.root/'state/parts'/f'{e}.part' for e in a['inputs']))
        queues.append(sorted(a['course'] for a in state.encoding_jobs.values()))
        if n>=1:
            current=folder(run,'courses',980013)
            assert current!=previous and not previous.exists()
            assert all(not (run.storage.root/e.local_path).is_relative_to(previous) for e in state.files)
            assert all(not (run.storage.root/t['target']).is_relative_to(previous) for t in state.parts.values())
            assert all(not p.is_relative_to(previous) for p in run._media_run.occupied)
        _service(run,monkeypatch,encodes=encodes,fails=first_encoding_missing and n==0)
        state=load(run.storage)
        assert not state.encoding_jobs and not state.parts and not list((run.storage.root/'state/parts').glob('*.part'))
        assert all((run.storage.root/e.local_path).exists() for e in state.files)
        if n==0:
            previous=folder(run,'courses',980013)
            if not first_encoding_missing:
                (video,)=list(previous.rglob('*.mp4'))
                unchanged=(video.read_bytes(),video.stat().st_mtime_ns)
        elif unchanged is not None:
            current=folder(run,'courses',980013)
            (video,)=list(current.rglob('*.mp4'))
            assert (video.read_bytes(),video.stat().st_mtime_ns)==unchanged
        counts.append((len(bodies),len(encodes)))
        requests.append(sum(a.path.split('?')[0] in (first,second) for a in net.server.requests))
    # After an encoding error the next sync reloads the original (D63); otherwise no reload.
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
            scenario.courses[980013]['fullname']='YouTube-Kurs umbenannt'
        run=u if n==0 else fresh_run(u,net)
        assert exit_code(PandaSource(now=NOW).sync(run))==(1 if n==1 else 0)
        state=load(run.storage)
        if n==0:
            old=folder(run,'courses',980013)
            assert len(state.parts)==2 and len(state.encoding_jobs)==1
            assert all(t['complete'] for t in state.parts.values())
        else:
            assert not old.exists()
            assert all(not (run.storage.root/t['target']).is_relative_to(old) for t in state.parts.values())
        _service(run,monkeypatch,encodes=encodes,fails=n==0)
        state=load(run.storage)
        assert not state.parts and not list((run.storage.root/'state/parts').glob('*.part'))
        if n>=1:
            assert all(not (run.storage.root/e.local_path).is_relative_to(old) for e in state.files)
            (entry,)=state.files
            assert entry.encoded and len(entry.tracks)==2
            video=run.storage.root/entry.local_path
            assert video.is_file()
            if n==1:
                unchanged=(video.read_bytes(),video.stat().st_mtime_ns)
            else:
                assert (video.read_bytes(),video.stat().st_mtime_ns)==unchanged
        counts.append((len(bodies),len(encodes)))
        requests.append(sum(a.host.endswith('googlevideo.com') for a in net.server.requests))
    # Encoding error → discarded → the next sync reloads (D63); afterwards unchanged, only the head round.
    # Per track one head `bytes=0-0` and one piece (plan Medien-zweistufig §10).
    assert counts==[(4,1),(8,2),(10,2)]
    assert requests==[4,8,10]
