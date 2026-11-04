"""Operational limits stay visible in the resolved Compose structure."""

from pathlib import Path
import yaml

ROOT=Path(__file__).resolve().parents[1]


def test_default_without_hostprep_with_restricted_init():
    c=yaml.safe_load((ROOT/'compose.yaml').read_text())
    sync,init=c['services']['sync'],c['services']['initialize-storage']
    assert sync['depends_on']['initialize-storage']['condition']=='service_completed_successfully'
    assert init['network_mode']=='none' and init['user']=='0:0'
    assert init['cap_drop']==['ALL'] and init['cap_add']==['CHOWN']
    assert 'secrets' not in init
    assert sync['cap_drop']==['ALL'] and sync['read_only'] is True
    assert sync['restart']=='no' and sync['entrypoint']==['panda-start']
    assert sync['pull_policy']==init['pull_policy']=='build'
    assert 'env_file' not in sync and c['secrets']['uni_credentials']['file']=='./.env'
    assert all(m['type']=='volume' for m in sync['volumes'])
    assert {m['target'] for m in sync['volumes']}=={'/srv/panda/'+n for n in ('data','submissions','logs','state')}
    assert not {'IMT_USER','IMT_PASS'} & sync['environment'].keys()
    assert sync['configs'][0]['target']=='/srv/panda/config/deadline-rules.yaml'


def test_bind_opt_in_touches_no_initializer_mounts():
    c=yaml.safe_load((ROOT/'compose.bind.yaml').read_text())
    assert set(c['services'])=={'sync','encode-videos'}
    for service in c['services'].values():
        for mount in service['volumes']:
            assert mount['type']=='bind' and mount['bind']['create_host_path'] is False
    service=c['services']['encode-videos']
    assert [m['target'] for m in service['volumes']]==['/srv/panda/'+n for n in ('data','logs','state')]
    sources={m['target']:m['source'] for m in c['services']['sync']['volumes']}
    assert all(sources[m['target']]==m['source'] for m in service['volumes'])  # the same host paths (V3)


def test_encoding_service_without_net_secrets_and_submissions():
    """Plan Medien-zweistufig §9 (M16)."""
    c=yaml.safe_load((ROOT/'compose.yaml').read_text())
    sync,service=c['services']['sync'],c['services']['encode-videos']
    assert service['image']==sync['image'] and service['build']==sync['build'] and service['pull_policy']=='build'
    assert service['entrypoint']==['encode-videos'] and 'command' not in service
    assert service['restart']=='unless-stopped' and service['network_mode']=='none'
    assert service['read_only'] is True and service['cap_drop']==['ALL'] and 'cap_add' not in service
    assert service['security_opt']==['no-new-privileges:true'] and service['init'] is True
    assert service['user']==sync['user']
    assert service['environment']=={'PANDA_VIDEO_MAX_MIB':'${PANDA_VIDEO_MAX_MIB:-2048}'}
    assert not {'secrets','configs','env_file','ports'} & service.keys()
    assert service['depends_on']=={'initialize-storage':{'condition':'service_completed_successfully'}}
    assert all(m['type']=='volume' for m in service['volumes'])
    assert [(m['source'],m['target']) for m in service['volumes']]==[
        (n,'/srv/panda/'+n) for n in ('data','logs','state')]
