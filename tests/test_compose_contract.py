"""Betriebsgrenzen bleiben in der aufgelösten Compose-Struktur sichtbar."""

from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parents[1]


def test_standard_ohne_hostprep_mit_beschraenktem_init():
    c=yaml.safe_load((ROOT/'compose.yaml').read_text())
    sync,init=c['services']['sync'],c['services']['initialize-storage']
    assert sync['depends_on']['initialize-storage']['condition']=='service_completed_successfully'
    assert init['network_mode']=='none' and init['user']=='0:0'
    assert init['cap_drop']==['ALL'] and init['cap_add']==['CHOWN']
    assert 'secrets' not in init
    assert sync['cap_drop']==['ALL'] and sync['read_only'] is True
    assert sync['restart']=='no' and sync['entrypoint']==['panda-start']
    assert sync['pull_policy']==init['pull_policy']=='build'
    assert 'env_file' not in sync and c['secrets']['uni_zugang']['file']=='./.env'
    assert all(m['type']=='volume' for m in sync['volumes'])
    assert {m['target'] for m in sync['volumes']}=={'/srv/panda/'+n for n in ('data','abgaben','logs','state')}
    assert not {'IMT_USER','IMT_PASS'} & sync['environment'].keys()
    assert sync['configs'][0]['target']=='/srv/panda/config/fristen-regeln.yaml'


def test_bind_opt_in_beruehrt_keine_initializer_mounts():
    c=yaml.safe_load((ROOT/'compose.bind.yaml').read_text())
    assert set(c['services'])=={'sync','encode-videos'}
    for dienst in c['services'].values():
        for mount in dienst['volumes']:
            assert mount['type']=='bind' and mount['bind']['create_host_path'] is False
    dienst=c['services']['encode-videos']
    assert [m['target'] for m in dienst['volumes']]==['/srv/panda/'+n for n in ('data','logs','state')]
    quellen={m['target']:m['source'] for m in c['services']['sync']['volumes']}
    assert all(quellen[m['target']]==m['source'] for m in dienst['volumes'])  # dieselben Hostpfade (V3)


def test_kodierdienst_ohne_netz_secrets_und_abgaben():
    """Plan Medien-zweistufig §9 (M16)."""
    c=yaml.safe_load((ROOT/'compose.yaml').read_text())
    sync,dienst=c['services']['sync'],c['services']['encode-videos']
    assert dienst['image']==sync['image'] and dienst['build']==sync['build'] and dienst['pull_policy']=='build'
    assert dienst['entrypoint']==['encode-videos'] and 'command' not in dienst
    assert dienst['restart']=='unless-stopped' and dienst['network_mode']=='none'
    assert dienst['read_only'] is True and dienst['cap_drop']==['ALL'] and 'cap_add' not in dienst
    assert dienst['security_opt']==['no-new-privileges:true'] and dienst['init'] is True
    assert dienst['user']==sync['user']
    assert dienst['environment']=={'PANDA_VIDEO_MAX_MIB':'${PANDA_VIDEO_MAX_MIB:-2048}'}
    assert not {'secrets','configs','env_file','ports'} & dienst.keys()
    assert dienst['depends_on']=={'initialize-storage':{'condition':'service_completed_successfully'}}
    assert all(m['type']=='volume' for m in dienst['volumes'])
    assert [(m['source'],m['target']) for m in dienst['volumes']]==[
        (n,'/srv/panda/'+n) for n in ('data','logs','state')]
