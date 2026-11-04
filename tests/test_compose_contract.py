"""Operational limits stay visible in the resolved Compose structure.

Plan repo-layout §7 (RL6): the root compose.yaml only names the project and includes one file per service;
each service file declares what it uses and spells out its security values.
"""

import yaml

from helpers.paths import ROOT

SERVICE_FILES={'initialize-storage':'services/util/compose.yaml','sync':'services/sync/compose.yaml',
               'encode-videos':'services/encode-videos/compose.yaml'}
OVERRIDE='docs/examples/compose.override.yaml'


def _load(rel):
    return yaml.safe_load((ROOT/rel).read_text())


def _project():
    """The service files as one structure, as `include:` in the root compose.yaml merges them."""
    merged={'services':{},'volumes':{},'configs':{},'secrets':{}}
    for rel in _load('compose.yaml')['include']:
        part=_load(rel)
        for key in merged:
            for name,value in (part.get(key) or {}).items():
                assert merged[key].setdefault(name,value)==value, (rel,key,name)
    return merged


def test_root_names_the_project_and_includes_only_the_service_files():
    c=_load('compose.yaml')
    assert c=={'name':'upb-sync','include':['services/util/compose.yaml','services/sync/compose.yaml',
                                           'services/encode-videos/compose.yaml']}


def test_every_service_file_names_the_project_and_declares_what_it_uses():
    for service,rel in SERVICE_FILES.items():
        c=_load(rel)
        assert c['name']=='upb-sync', rel
        assert service in c['services'], rel
        for name,definition in c['services'].items():
            assert 'env_file' not in definition, (rel,name)
            used={m['source'] for m in definition.get('volumes',[]) if m['type']=='volume'}
            assert used<=set(c.get('volumes') or {}), (rel,name)
            assert {x if isinstance(x,str) else x['source'] for x in definition.get('secrets',[])}<=set(c.get('secrets') or {})
            assert {x['source'] for x in definition.get('configs',[])}<=set(c.get('configs') or {})
    assert _load('services/sync/compose.yaml')['include']==['../util/compose.yaml']
    assert _load('services/encode-videos/compose.yaml')['include']==['../util/compose.yaml']
    assert 'include' not in _load('services/util/compose.yaml')


def test_every_service_builds_its_own_image_from_the_repository_root():
    images={'initialize-storage':('upb-sync-util:local','util'),'sync':('upb-sync:local','sync'),
            'encode-videos':('upb-sync-encode-videos:local','encode-videos')}
    for service,(image,directory) in images.items():
        definition=_load(SERVICE_FILES[service])['services'][service]
        assert definition['image']==image and definition['pull_policy']=='build'
        assert definition['build']=={'context':'../..','dockerfile':f'services/{directory}/Dockerfile','target':'runtime'}


def test_security_values_spelled_out_per_service():
    for service,rel in SERVICE_FILES.items():
        definition=_load(rel)['services'][service]
        assert definition['init'] is True and definition['read_only'] is True, service
        assert definition['cap_drop']==['ALL'] and definition['security_opt']==['no-new-privileges:true'], service


def test_override_template_lives_under_docs_examples():
    assert (ROOT/OVERRIDE).is_file() and not (ROOT/'compose.bind.yaml').exists()
    assert '/compose.override.yaml' in (ROOT/'.gitignore').read_text().splitlines()


def test_default_without_hostprep_with_restricted_init():
    c=_project()
    sync,init=c['services']['sync'],c['services']['initialize-storage']
    assert sync['depends_on']['initialize-storage']['condition']=='service_completed_successfully'
    assert init['network_mode']=='none' and init['user']=='0:0'
    assert init['cap_drop']==['ALL'] and init['cap_add']==['CHOWN']
    assert 'secrets' not in init
    assert sync['cap_drop']==['ALL'] and sync['read_only'] is True
    assert sync['restart']=='no' and sync['entrypoint']==['upb-sync-start']
    assert sync['pull_policy']==init['pull_policy']=='build'
    assert 'env_file' not in sync and c['secrets']['uni_credentials']['file']=='../../.env'
    assert all(m['type']=='volume' for m in sync['volumes'])
    assert {m['target'] for m in sync['volumes']}=={'/srv/panda/'+n for n in ('data','submissions','logs','state')}
    assert not {'IMT_USER','IMT_PASS'} & sync['environment'].keys()
    assert sync['configs'][0]['target']=='/srv/panda/config/deadline-rules.yaml'


def test_bind_opt_in_touches_no_initializer_mounts():
    c=_load(OVERRIDE)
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
    c=_project()
    sync,service=c['services']['sync'],c['services']['encode-videos']
    assert service['image']=='upb-sync-encode-videos:local' and service['pull_policy']=='build'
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
    c=_project()
    sync=c['services']['sync']
    env=sync['environment']
    assert env['PANDA_SOURCE']=='${PANDA_SOURCE:-}' and env['PANDA_COURSE']=='${PANDA_COURSE:-}'
    assert env['PANDA_QUELLE']=='${PANDA_QUELLE:-}' and env['PANDA_KURS']=='${PANDA_KURS:-}'
    assert env['PANDA_CREDENTIALS_FORMAT']=='operator-env'
    assert sync['secrets']==['uni_credentials'] and c['configs']=={'deadline_rules':{'file':'./config/deadline-rules.yaml'}}
    assert sync['configs']==[{'source':'deadline_rules','target':'/srv/panda/config/deadline-rules.yaml'}]
    assert set(c['volumes'])=={'data','submissions','logs','state'}
    bind=_load(OVERRIDE)
    sources={m['target']:m['source'] for m in bind['services']['sync']['volumes']}
    assert sources['/srv/panda/submissions']=='./.local/export/abgaben'


def test_encoder_settings_only_for_the_encoding_service_od6():
    """Plan ops-diagnostics OD6: the sync never gets VIDEO_*; the template names both with their default."""
    c=_project()
    for name,service in c['services'].items():
        if name!='encode-videos':
            assert not any(k.startswith('VIDEO_') for k in (service.get('environment') or {})), name
    lines=(ROOT/'template.env').read_text().splitlines()
    assert 'VIDEO_PRESET=veryslow' in lines and 'VIDEO_THREADS=auto' in lines
