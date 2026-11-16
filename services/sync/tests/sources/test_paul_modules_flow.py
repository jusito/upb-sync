"""Plan paul-modules (D564–D567): C10/C11 in the PAUL run, area `paul:modules`, file general/modules.md."""
import base64
import html
import json
from urllib.parse import parse_qs,quote,urlsplit
import pytest
from upb_sync_core.storage.state import load,save
from upb_sync_core.storage.storage import SecretInOutput
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.response import NetError
from upb_sync.sources.paul import read_paul,prepare_paul,write_paul,ModulesRaw
from sources.test_uni_web_source import NOW,prepare,run as uni_run
from helpers.paul_mock import module_row,blob,third,modules_page

FILE='data/WS2026-27/general/modules.md'


def setup(u,courses=(('Real World Crypto Engineering','L.079.05704.WS2627'),)):
    prepare(u);_,_,s=uni_run(u)  # lecture period and Christmas break of the uni-web fixture: 14,8 weeks
    for n,(name,short) in enumerate(courses):
        s.manifest['courses'][str(990001+n)]={'path':f'data/WS2026-27/{name}','semester':'WS2026-27','shortname':short,
            'fullname':name,'url':f'https://panda.uni-paderborn.de/course/view.php?id={990001+n}'}
    save(u.storage,s)


def full(u):
    r=read_paul(u,load(u.storage),now=NOW);p=prepare_paul(u,r,now=NOW);s=load(u.storage)
    b=write_paul(u,p,s,complete=p.complete);save(u.storage,s)
    return r,b


def prgs(testserver):
    return [parse_qs(urlsplit(a.path).query).get('PRGNAME',[''])[0] for a in testserver.requests]


def area(b):
    return next(x for x in b if x.name=='paul:modules')


def log_lines(u):
    return [json.loads(l) for p in sorted((u.storage.root/'logs').iterdir()) for l in p.read_text().splitlines() if l.startswith('{')]


def logs(u):
    return ''.join(p.read_text() for p in (u.storage.root/'logs').iterdir())


def test_c10_then_one_c11_per_row_in_table_order(d_environment,paul_mock,testserver):
    u=d_environment;setup(u);r,b=full(u)
    names=prgs(testserver);assert names.count('MYMODULES')==1 and names.count('MODULEDETAILS')==2
    assert names.index('MYMODULES')<names.index('MODULEDETAILS')
    details=[a.path for a in testserver.requests if 'MODULEDETAILS' in a.path]
    assert [any(x['blob'] in d for d in details[i:i+1]) for i,x in enumerate(paul_mock.module_rows)]==[True,True]
    assert isinstance(r.modules,ModulesRaw) and r.modules.semester=='WS2026-27' and len(r.modules.modules)==2
    assert area(b).status=='complete'
    t=(u.storage.root/FILE).read_text()
    assert '| Real World Crypto Engineering | L.079.05704 | M.079.4067 Real World Crypto Engineering |' in t
    assert '**Teilsumme der eindeutig zugeordneten Module: 12,2 h je Vorlesungswoche** (180,0 h im Semester, 1 Modul).' in t
    assert '| A.079.2910 Bachelor-Abschlussarbeit |' in t
    line=[x for x in log_lines(u) if x.get('step')=='paul_modules']
    assert len(line)==1 and line[0]['count']==2 and line[0]['level']=='info'
    text=logs(u)
    for secret in (paul_mock.session,*(x['blob'] for x in paul_mock.module_rows),*(x['third'] for x in paul_mock.module_rows),
                   'Erika','Vorname','Real World','M.079.4067','L.079.05704'):
        assert secret not in text and secret not in t.replace('Real World','').replace('M.079.4067','').replace('L.079.05704','')


def test_same_input_same_bytes_and_no_rewrite(d_environment,paul_mock,testserver):
    u=d_environment;setup(u);r,_=full(u);path=u.storage.root/FILE
    first=path.read_bytes();mtime=path.stat().st_mtime_ns
    p=prepare_paul(u,r,now=NOW);write_paul(u,p,load(u.storage),complete=p.complete)
    assert path.read_bytes()==first and path.stat().st_mtime_ns==mtime


def keep(u):
    path=u.storage.root/FILE;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('alt\n');return path


@pytest.mark.parametrize('name',['tbdata2','tbsubhead'])
def test_unknown_row_keeps_file_and_sends_no_c11(d_environment,paul_mock,testserver,name):
    """Review PM-R1 end to end: an unknown row between valid rows, or only unknown rows."""
    u=d_environment;setup(u);path=keep(u)
    odd=modules_page([module_row('M.079.9999','X','6,0',third(),blob())],paul_mock.session).split('<tbody>\n')[1].split('</tbody>')[0].replace('tbdata ',name)
    paul_mock.modules_body=modules_page(paul_mock.module_rows if name=='tbdata2' else [],paul_mock.session,body_rows=odd)
    r,b=full(u)
    assert 'MODULEDETAILS' not in prgs(testserver) and r.modules==ErrorCode.PAUL_MODULES_UNKNOWN
    assert area(b).status=='incomplete' and area(b).error==ErrorCode.PAUL_MODULES_UNKNOWN
    assert path.read_text()=='alt\n'
    assert any(x.get('step')=='paul_modules' and x['level']=='warning' and x['error']=='paul_modules_unknown' for x in log_lines(u))


def test_empty_list_is_incomplete(d_environment,paul_mock,testserver):
    u=d_environment;setup(u);path=keep(u);paul_mock.module_rows=[]
    r,b=full(u);assert area(b).status=='incomplete' and path.read_text()=='alt\n'


def test_limit_60_sends_no_c11(d_environment,paul_mock,testserver):
    u=d_environment;setup(u);path=keep(u)
    paul_mock.module_rows=[module_row(f'M.079.{4000+n}',f'Modul {n}','6,0',third(),blob(20)) for n in range(61)]
    r,b=full(u)
    assert 'MODULEDETAILS' not in prgs(testserver) and area(b).status=='incomplete' and path.read_text()=='alt\n'


def test_limit_60_reads_60(d_environment,paul_mock,testserver):
    u=d_environment;setup(u)
    paul_mock.module_rows=[module_row(f'M.079.{4000+n}',f'Modul {n}','6,0',third(),blob(20)) for n in range(60)]
    paul_mock.module_details={x['number']:(x['name'],'6,0',1,0,['Hauptfach'],None) for x in paul_mock.module_rows}
    r,b=full(u);assert prgs(testserver).count('MODULEDETAILS')==60 and area(b).status=='complete'


def test_c11_failure_in_the_middle_ends_the_reading(d_environment,paul_mock,testserver):
    u=d_environment;setup(u);path=keep(u)
    paul_mock.module_rows.insert(1,module_row('M.079.4212','Agentic Software Engineering','6,0',third(),blob()))
    paul_mock.details_bodies['M.079.4212']='<!-- filename: moduledetails.htm -->\n<html><body><h1>M.079.4212 X</h1></body></html>'
    r,b=full(u)
    assert prgs(testserver).count('MODULEDETAILS')==2 and area(b).status=='incomplete' and path.read_text()=='alt\n'


def test_network_error_is_incomplete(d_environment,paul_mock,testserver,monkeypatch):
    u=d_environment;setup(u);path=keep(u);send=u.client.send
    def failing(method,url,**kw):
        if 'MODULEDETAILS' in str(url):raise NetError('net_error')
        return send(method,url,**kw)
    monkeypatch.setattr(u.client,'send',failing)
    r,b=full(u)
    assert area(b).status=='incomplete' and area(b).error==ErrorCode.NET_ERROR and path.read_text()=='alt\n'


def test_without_panda_courses_the_file_lists_all_modules(d_environment,paul_mock,testserver):
    """L-MOD3 round 2: a PAUL-only run (no PANDA course of the semester in the manifest) writes the file too."""
    u=d_environment;setup(u,());path=keep(u)
    other=u.storage.root/'data/SS2027/general/modules.md';other.parent.mkdir(parents=True,exist_ok=True);other.write_text('alt\n')
    r,b=full(u);t=path.read_text()
    assert area(b).status=='complete' and 'Keine PANDA-Kurse dieses Semesters im Bestand' in t and other.read_text()=='alt\n'
    assert '| M.079.4067 Real World Crypto Engineering |' in t and '| A.079.2910 Bachelor-Abschlussarbeit |' in t


def test_unmatched_courses_write_the_file(d_environment,paul_mock,testserver):
    u=d_environment;setup(u,(('Vorkurs','Vorkurs Mathe'),('Fremd','L.999.00001.WS2627')));r,b=full(u)
    t=(u.storage.root/FILE).read_text()
    assert '| Vorkurs | – | keine LV-Nummer im Kurznamen |' in t and '| Fremd | L.999.00001 | LV-Nummer in keinem eigenen Modul |' in t
    assert 'Nicht enthalten: 2 Kurse ohne Modul, 2 Module ohne eindeutig zugeordneten PANDA-Kurs' in t


def test_isolated_blob_and_third_are_secrets(d_environment,paul_mock,testserver):
    """Review PM-R2: the blob alone (without `-A`, without the link) and the third element are registered; the register
    finds them plain and encoded, and a file containing one is not written."""
    u=d_environment;setup(u);full(u)
    target=u.storage.root/'data/WS2026-27/general/probe.md'
    for row in paul_mock.module_rows:
        for value in (row['blob'],row['third']):
            for form in (value,quote(value),html.escape(value),json.dumps(value),base64.b64encode(value.encode()).decode()):
                assert u.register.contains('vorher '+form+' nachher')
            with pytest.raises(SecretInOutput):u.storage.write(target,'x '+value+' y')
            assert not target.exists()


def test_winter_break_missing_gives_unknown_weekly_value(d_environment,paul_mock,testserver):
    """Code review PMC-2 end to end: lecture period known, general store of the semester (with the break) missing."""
    u=d_environment;setup(u)
    for p in (u.storage.root/'data/WS2026-27/general/events.json',u.storage.root/'state/events/general-WS2026-27.json'):p.unlink()
    r,b=full(u);t=(u.storage.root/FILE).read_text()
    assert area(b).status=='complete' and '| 6,0 | 1 | unbekannt |' in t and '180,0 h im Semester' in t


def test_failed_store_write_skips_modules_md(d_environment,paul_mock,testserver,monkeypatch):
    """Code review PMC-3: after a failed store write no modules.md is written and `paul:write` appears once."""
    import upb_sync.sources.uni_web as uni_web
    u=d_environment;setup(u);path=keep(u)
    r=read_paul(u,load(u.storage),now=NOW);p=prepare_paul(u,r,now=NOW)
    def failing(*a,**k):raise OSError('disk')
    monkeypatch.setattr(uni_web,'write',failing)
    b=write_paul(u,p,load(u.storage),complete=p.complete)
    assert [x.name for x in b].count('paul:write')==1 and path.read_text()=='alt\n'
