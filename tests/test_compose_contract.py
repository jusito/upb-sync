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
    assert service['environment']=={'PANDA_VIDEO_MAX_MIB':'${PANDA_VIDEO_MAX_MIB:-2048}',
                                    'VIDEO_PRESET':'${VIDEO_PRESET:-veryslow}',
                                    'VIDEO_THREADS':'${VIDEO_THREADS:-auto}'}
    assert not {'secrets','configs','env_file','ports'} & service.keys()
    assert service['depends_on']=={'initialize-storage':{'condition':'service_completed_successfully'}}
    assert all(m['type']=='volume' for m in service['volumes'])
    assert [(m['source'],m['target']) for m in service['volumes']]==[
        (n,'/srv/panda/'+n) for n in ('data','logs','state')]


def test_contract_names_and_transition_lock_ec5():
    """Plan english-contracts EC5: new names, plus the two old variables only for the lock (D77)."""
    c=yaml.safe_load((ROOT/'compose.yaml').read_text())
    sync=c['services']['sync']
    env=sync['environment']
    assert env['PANDA_SOURCE']=='${PANDA_SOURCE:-}' and env['PANDA_COURSE']=='${PANDA_COURSE:-}'
    assert env['PANDA_QUELLE']=='${PANDA_QUELLE:-}' and env['PANDA_KURS']=='${PANDA_KURS:-}'
    assert env['PANDA_CREDENTIALS_FORMAT']=='operator-env'
    assert sync['secrets']==['uni_credentials'] and c['configs']=={'deadline_rules':{'file':'./config/deadline-rules.yaml'}}
    assert sync['configs']==[{'source':'deadline_rules','target':'/srv/panda/config/deadline-rules.yaml'}]
    assert set(c['volumes'])=={'data','submissions','logs','state'}
    bind=yaml.safe_load((ROOT/'compose.bind.yaml').read_text())
    sources={m['target']:m['source'] for m in bind['services']['sync']['volumes']}
    assert sources['/srv/panda/submissions']=='./.local/export/abgaben'


def test_encoder_settings_only_for_the_encoding_service_od6():
    """Plan ops-diagnostics OD6: the sync never gets VIDEO_*; the template names both with their default."""
    c=yaml.safe_load((ROOT/'compose.yaml').read_text())
    for name,service in c['services'].items():
        if name!='encode-videos':
            assert not any(k.startswith('VIDEO_') for k in (service.get('environment') or {})), name
    lines=(ROOT/'template.env').read_text().splitlines()
    assert 'VIDEO_PRESET=veryslow' in lines and 'VIDEO_THREADS=auto' in lines
