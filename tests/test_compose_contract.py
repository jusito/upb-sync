"""Operational limits stay visible in the resolved Compose structure.

Plan repo-layout §7 (RL6): the root compose.yaml only names the project and includes one file per service;
each service file declares what it uses and spells out its security values.
"""

import yaml

from helpers.paths import ROOT

SERVICE_FILES={'validate-env':'services/util/compose.yaml','initialize-storage':'services/util/compose.yaml',
               'sync':'services/sync/compose.yaml','encode-videos':'services/encode-videos/compose.yaml',
               'calendar-sync':'services/calendar-sync/compose.yaml','syncthing-init':'services/syncthing/compose.yaml',
               'syncthing':'services/syncthing/compose.yaml'}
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
                                           'services/encode-videos/compose.yaml','services/calendar-sync/compose.yaml',
                                           'services/syncthing/compose.yaml']}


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
    assert _load('services/calendar-sync/compose.yaml')['include']==['../util/compose.yaml']
    assert _load('services/syncthing/compose.yaml')['include']==['../util/compose.yaml']
    assert 'include' not in _load('services/util/compose.yaml')


def test_every_service_builds_its_own_image_from_the_repository_root():
    images={'validate-env':('upb-sync-util:local','util'),'initialize-storage':('upb-sync-util:local','util'),'sync':('upb-sync:local','sync'),
            'encode-videos':('upb-sync-encode-videos:local','encode-videos'),
            'calendar-sync':('upb-sync-calendar-sync:local','calendar-sync'),
            'syncthing-init':('upb-sync-syncthing:local','syncthing'),'syncthing':('upb-sync-syncthing:local','syncthing')}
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
    assert sync['restart']=='unless-stopped' and sync['entrypoint']==['upb-sync-scheduler']  # SCH13
    assert sync['pull_policy']==init['pull_policy']=='build'
    assert 'env_file' not in sync and 'secrets' not in sync and c['secrets']=={}
    assert all(m['type']=='volume' for m in sync['volumes'])
    assert {m['target'] for m in sync['volumes']}=={'/srv/upb-sync/'+n for n in ('data','logs','state')}
    assert sync['configs'][0]['target']=='/srv/upb-sync/config/deadline-rules.yaml'


# Plan host-folders (D580–D582): the opt-in binds ./.local/export/{data,logs,state} (D583). Docker creates a
# missing folder on the first start (create_host_path: true); initialize-storage prepares it like a fresh volume root.
HOST_FOLDERS={'/srv/upb-sync/'+n:'./.local/export/'+n for n in ('data','logs','state')}


def test_bind_opt_in_binds_the_host_folders_of_the_root_hf1():
    c=_load(OVERRIDE)
    assert set(c['services'])=={'sync','encode-videos','calendar-sync','validate-env','initialize-storage',
                                'syncthing-init','syncthing'}
    for rel in (OVERRIDE,VPN_OVERRIDE):
        for name,service in _load(rel)['services'].items():
            for mount in service['volumes']:
                assert mount['type']=='bind' and mount['bind']=={'create_host_path':True}, (rel,name)
                assert mount['source']==HOST_FOLDERS[mount['target']], (rel,name)
    service=c['services']['encode-videos']
    assert [m['target'] for m in service['volumes']]==['/srv/upb-sync/'+n for n in ('data','logs','state')]
    sources={m['target']:m['source'] for m in c['services']['sync']['volumes']}
    assert all(sources[m['target']]==m['source'] for m in service['volumes'])  # the same host paths (V3)


def test_initialize_storage_prepares_the_host_folders_only_in_the_opt_in_hf2():
    init=_project()['services']['initialize-storage']
    assert [(m['type'],m['source']) for m in init['volumes']]==[('volume',n) for n in ('data','logs','state')]
    override=_load(OVERRIDE)['services']
    assert override['initialize-storage']=={'volumes':override['sync']['volumes']}  # same binds, same order


def test_templates_only_replace_mounts_hf3():
    """No new capability, user, command or service setting: every block of both templates holds only its mounts."""
    for rel in (OVERRIDE,VPN_OVERRIDE):
        c=_load(rel)
        assert set(c)=={'services'}, rel
        assert all(set(service)=={'volumes'} for service in c['services'].values()), rel


def test_templates_name_both_ways_to_switch_them_on_hf4():
    """As a copy in the root or directly with COMPOSE_FILE; the VPN template at the end (D432, D510)."""
    head='\n'.join(line for line in (ROOT/OVERRIDE).read_text().splitlines() if line.startswith('#'))
    assert 'compose.override.yaml' in head and 'COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml' in head
    head='\n'.join(line for line in (ROOT/VPN_OVERRIDE).read_text().splitlines() if line.startswith('#'))
    assert ('COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml:services/vpn/compose.yaml:'
            'docs/examples/compose.vpn.override.yaml') in head


def test_encoding_service_without_net_and_secrets():
    """Plan Medien-zweistufig §9 (M16)."""
    c=_project()
    sync,service=c['services']['sync'],c['services']['encode-videos']
    assert service['image']=='upb-sync-encode-videos:local' and service['pull_policy']=='build'
    assert service['entrypoint']==['encode-videos'] and 'command' not in service
    assert service['restart']=='unless-stopped' and service['network_mode']=='none'
    assert service['read_only'] is True and service['cap_drop']==['ALL'] and 'cap_add' not in service
    assert service['security_opt']==['no-new-privileges:true'] and service['init'] is True
    assert service['user']==sync['user']
    assert service['environment']=={'VIDEO_PRESET':'${VIDEO_PRESET:-veryslow}',
                                    'VIDEO_THREADS':'${VIDEO_THREADS:-auto}'}
    assert not {'secrets','configs','env_file','ports'} & service.keys()
    assert service['depends_on']=={'validate-env':{'condition':'service_completed_successfully'},
                                   'initialize-storage':{'condition':'service_completed_successfully'}}
    assert all(m['type']=='volume' for m in service['volumes'])
    assert [(m['source'],m['target']) for m in service['volumes']]==[
        (n,'/srv/upb-sync/'+n) for n in ('data','logs','state')]


def test_contract_names_ec5():
    """Plan english-contracts EC5: the new names (the transition lock of D77 is gone, D157)."""
    c=_project()
    sync=c['services']['sync']
    env=sync['environment']
    assert env['SYNC_SOURCE']=='${SYNC_SOURCE:-}'
    assert env['SYNC_CREDENTIALS_FORMAT']=='env'
    assert 'secrets' not in sync and c['configs']=={'deadline_rules':{'file':'./config/deadline-rules.yaml'}}
    assert sync['configs']==[{'source':'deadline_rules','target':'/srv/upb-sync/config/deadline-rules.yaml'}]
    assert set(c['volumes'])=={'data','logs','state','syncthing'}  # DS4


def test_encoder_settings_only_for_the_encoding_service_od6():
    """Plan ops-diagnostics OD6: the sync never gets the encoder settings; the template names both with their default.
    VIDEO_MAX_MIB is gone (D159). validate-env checks every variable (plan calendar-sync §3b)."""
    c=_project()
    for name,service in c['services'].items():
        if name not in ('encode-videos','validate-env'):
            assert not any(k.startswith('VIDEO_') for k in (service.get('environment') or {})), name
    lines=(ROOT/'template.env').read_text().splitlines()
    assert '# VIDEO_PRESET=veryslow' in lines and '# VIDEO_THREADS=auto' in lines  # optional with default (D173)


OLD_ENV=('PANDA_SOURCE','PANDA_DRY_RUN','PANDA_VIDEO_MAX_MIB','PANDA_ROOT','PANDA_RUN_ID','PANDA_CREDENTIALS_FILE','PANDA_CREDENTIALS_FORMAT')  # rl8: old-env-name


def test_new_environment_names_only_rl12():
    """Plan repo-layout RL12 (D129, D133): Compose passes no old name on; the template names only the new ones."""
    c=_project()
    sync,service=c['services']['sync']['environment'],c['services']['encode-videos']['environment']
    assert sync['SYNC_SOURCE']=='${SYNC_SOURCE:-}'
    assert 'VIDEO_MAX_MIB' not in sync and 'VIDEO_MAX_MIB' not in service  # D159
    assert sync['SYNC_CREDENTIALS_FORMAT']=='env'
    for name,definition in c['services'].items():
        assert not set(OLD_ENV)&set(definition.get('environment') or {}), name
    template=(ROOT/'template.env').read_text()
    assert not any(n in template for n in OLD_ENV)
    assert '# SYNC_SOURCE=' in template.splitlines()  # optional with default (D173)


def test_panda_course_is_gone_d500():
    """D500 (plan readme-slim): no service gets PANDA_COURSE and the template no longer names it."""
    for name,definition in _project()['services'].items():
        assert 'PANDA_COURSE' not in (definition.get('environment') or {}), name
    assert 'PANDA_COURSE' not in (ROOT/'template.env').read_text()


def test_container_paths_only_below_srv_upb_sync_rl13():
    """Plan repo-layout §9.3 (D131): Compose files and the override template use /srv/upb-sync/… only."""
    for rel in ('compose.yaml',*SERVICE_FILES.values(),OVERRIDE):
        text=(ROOT/rel).read_text()
        assert '/srv/panda' not in text, rel  # rl8: old-mount-path
    for service,definition in [*_project()['services'].items(),*_load(OVERRIDE)['services'].items()]:
        if service=='validate-env':  # only logs/ for its console file (plan operator-config §6.2, OC16)
            assert [m['target'] for m in definition['volumes']]==['/srv/upb-sync/logs'] and 'configs' not in definition
            continue
        targets=[m['target'] for m in definition.get('volumes',[]) if m['source']!='syncthing']+[
            c['target'] for c in definition.get('configs',[])]
        assert targets and all(t.startswith('/srv/upb-sync/') for t in targets), service
        # D392: the one exception, the HOME and VOLUME of the Syncthing image, only for the volume syncthing
        assert all(m['target']=='/var/syncthing' for m in definition.get('volumes',[]) if m['source']=='syncthing'), service


# Plan calendar-sync §3a, §3b (CS18; D112, D114, D116): credentials as per-service environment, validate-env first.

DEFAULTS={'VIDEO_PRESET':'veryslow','VIDEO_THREADS':'auto',
          'SYNC_UID':'1000','SYNC_GID':'1000','SYNC_SEMESTERS':'1','SYNC_SCHEDULE':'0 3 * * *','SYNC_FACULTIES':'non-kw','SYNC_VIDEOS':'on',
          'CALENDAR_SESSIONS':'on','CALENDAR_DEADLINES':'both','CALENDAR_TASKS':'on','CALENDAR_REVIEW_TASKS':'on',
          'CALENDAR_REMINDER_DAYS':'1'}
CHECKED=('IMT_USER','IMT_PASS','SYNC_SOURCE','SYNC_SEMESTERS','SYNC_EXTRA_COURSES','SYNC_FACULTIES','SYNC_SCHEDULE','SYNC_VIDEOS','VIDEO_PRESET',
         'VIDEO_THREADS','SYNC_UID','SYNC_GID','DAV_SERVER','DAV_USER','DAV_PASSWORD','CALENDAR_SESSIONS','CALENDAR_DEADLINES','CALENDAR_TASKS','CALENDAR_REVIEW_TASKS','CALENDAR_REMINDER_DAYS',
         'SYNCTHING_DEVICES',
         'VPN_CERTIFICATE','VPN_CERTIFICATE_PASSWORD')


# DS4 (plan device-sync §3.2): fixed names of the Syncthing base image, only in syncthing-init, fed by these variables.
IMAGE_VARIABLES={'PUID':'SYNC_UID','PGID':'SYNC_GID'}


def _expression(name):
    return '${%s:-%s}'%(name,DEFAULTS.get(name,''))


def test_no_env_file_no_env_mount_no_secrets_cs18():
    c=_project()
    assert c['secrets']=={}
    for rel in {'compose.yaml',*SERVICE_FILES.values()}:
        assert 'secrets' not in _load(rel), rel
    for name,service in c['services'].items():
        assert not {'env_file','secrets'}&service.keys(), name
        for mount in service.get('volumes',[]):
            assert mount['type']=='volume' and '.env' not in str(mount['source']), name
        assert not any('.env' in str(x) for x in service.get('configs',[])), name


def test_every_expression_keeps_its_default_or_is_empty_cs18():
    c=_project()
    for name,service in c['services'].items():
        for variable,value in (service.get('environment') or {}).items():
            if variable=='SYNC_CREDENTIALS_FORMAT':
                assert value=='env'
                continue
            if name=='syncthing-init' and variable in IMAGE_VARIABLES:
                assert value==_expression(IMAGE_VARIABLES[variable]), (name,variable)
                continue
            assert value==_expression(variable), (name,variable)


def test_credentials_only_where_they_are_used_cs18():
    c=_project()
    env={n:set(s.get('environment') or {}) for n,s in c['services'].items()}
    assert {'IMT_USER','IMT_PASS'}<=env['sync'] and not any(v.startswith('DAV_') for v in env['sync'])
    for name in ('encode-videos','initialize-storage'):
        assert not any(v.startswith(('DAV_','IMT_')) for v in env[name]), name
    assert c['services']['sync']['environment']['SYNC_CREDENTIALS_FORMAT']=='env'


def test_validate_env_checks_every_variable_with_the_expression_of_its_user_cs18():
    c=_project()
    validate=c['services']['validate-env']
    assert validate['network_mode']=='none' and validate['read_only'] is True and validate['restart']=='no'
    assert validate['entrypoint']==['validate-env'] and validate['image']=='upb-sync-util:local'
    assert not {'secrets','configs','env_file','depends_on','command'}&validate.keys()
    # OC16 (plan operator-config §6.2): exactly the volume logs, the user of sync
    assert validate['volumes']==[{'type':'volume','source':'logs','target':'/srv/upb-sync/logs'}]
    assert validate['user']==c['services']['sync']['user']
    assert list(validate['environment'])==list(CHECKED)
    for name,service in c['services'].items():
        for variable,value in (service.get('environment') or {}).items():
            if name=='syncthing-init' and variable in IMAGE_VARIABLES:
                variable=IMAGE_VARIABLES[variable]
            if variable!='SYNC_CREDENTIALS_FORMAT':
                assert validate['environment'][variable]==value, (name,variable)


def test_every_service_waits_for_validate_env_cs18():
    c=_project()
    for name,service in c['services'].items():
        if name!='validate-env':
            assert service['depends_on']['validate-env']=={'condition':'service_completed_successfully'}, name


def test_calendar_service_cs15():
    """Plan calendar-sync §12 (CS15; D101, D102, D114): own image, restart, read-only, only logs and state, only DAV_*."""
    c=_project()
    sync,service=c['services']['sync'],c['services']['calendar-sync']
    assert service['image']=='upb-sync-calendar-sync:local' and service['pull_policy']=='build'
    assert service['entrypoint']==['calendar-sync'] and 'command' not in service
    assert service['restart']=='unless-stopped' and service['read_only'] is True and service['init'] is True
    assert service['cap_drop']==['ALL'] and 'cap_add' not in service and service['security_opt']==['no-new-privileges:true']
    assert service['user']==sync['user'] and 'network_mode' not in service  # default network; the policy is the limit
    assert service['environment']=={'DAV_SERVER':'${DAV_SERVER:-}','DAV_USER':'${DAV_USER:-}',
                                    'DAV_PASSWORD':'${DAV_PASSWORD:-}','CALENDAR_SESSIONS':'${CALENDAR_SESSIONS:-on}',
                                    'CALENDAR_DEADLINES':'${CALENDAR_DEADLINES:-both}','CALENDAR_TASKS':'${CALENDAR_TASKS:-on}',
                                    'CALENDAR_REVIEW_TASKS':'${CALENDAR_REVIEW_TASKS:-on}',
                                    'CALENDAR_REMINDER_DAYS':'${CALENDAR_REMINDER_DAYS:-1}'}
    assert not {'secrets','configs','env_file','ports','tmpfs'}&service.keys()
    assert [(m['type'],m['source'],m['target']) for m in service['volumes']]==[
        ('volume',n,'/srv/upb-sync/'+n) for n in ('logs','state')]
    assert service['depends_on']=={'validate-env':{'condition':'service_completed_successfully'},
                                   'initialize-storage':{'condition':'service_completed_successfully'}}
    assert not any(k.startswith('DAV_') for k in sync['environment'])


def test_calendar_switches_only_for_the_calendar_and_validate_env_eo():
    """Plan env-options §G (D586): every CALENDAR_* switch with the same expression for calendar-sync and validate-env
    only; no other service gets one."""
    for name,service in _project()['services'].items():
        env=service.get('environment') or {}
        if name in ('calendar-sync','validate-env'):
            for switch in ('CALENDAR_SESSIONS','CALENDAR_TASKS','CALENDAR_REVIEW_TASKS'):
                assert env[switch]=='${%s:-on}'%switch, (name,switch)
            assert env['CALENDAR_DEADLINES']=='${CALENDAR_DEADLINES:-both}', name
            assert env['CALENDAR_REMINDER_DAYS']=='${CALENDAR_REMINDER_DAYS:-1}', name
        else:
            assert not any(v.startswith('CALENDAR_') for v in env), name


def test_bind_override_binds_two_paths_for_the_calendar_cs15():
    c=_load(OVERRIDE)
    service=c['services']['calendar-sync']
    assert [m['target'] for m in service['volumes']]==['/srv/upb-sync/logs','/srv/upb-sync/state']
    sources={m['target']:m['source'] for m in c['services']['sync']['volumes']}
    assert all(m['type']=='bind' and m['bind']['create_host_path'] is True and sources[m['target']]==m['source']
               for m in service['volumes'])


def test_no_submissions_anywhere_ud9():
    """UD9 (D154): no service, volume or template mounts or names submissions."""
    c=_project()
    assert 'submissions' not in c['volumes']
    for name, service in c['services'].items():
        assert all('submissions' not in str(m.get('source', '')) + str(m.get('target', ''))
                   for m in service.get('volumes', [])), name
    sync=_load(OVERRIDE)['services']['sync']
    assert [m['target'] for m in sync['volumes']]==['/srv/upb-sync/'+n for n in ('data','logs','state')]


def test_without_the_old_selection_variables_ud14():
    """D157: no service passes the two old selection variables through."""
    for service in _project()['services'].values():
        assert not {'PANDA_QUELLE','PANDA_KURS'} & set(service.get('environment') or {})


def test_without_sync_dry_run_ud17():
    """D158: no service, template or validate-env knows SYNC_DRY_RUN."""
    from upb_sync_core.env_checks import CHECKS
    for service in _project()['services'].values():
        assert 'SYNC_DRY_RUN' not in (service.get('environment') or {})
    assert 'SYNC_DRY_RUN' not in (ROOT / 'template.env').read_text() and 'SYNC_DRY_RUN' not in CHECKS


def test_window_variables_only_for_sync_and_validate_env_oc16():
    """OC16 (plan operator-config §3.1): SYNC_SEMESTERS and SYNC_EXTRA_COURSES with the same expression, nowhere else."""
    c=_project()
    for name,service in c['services'].items():
        env=service.get('environment') or {}
        if name in ('sync','validate-env'):
            assert env['SYNC_SEMESTERS']=='${SYNC_SEMESTERS:-1}' and env['SYNC_EXTRA_COURSES']=='${SYNC_EXTRA_COURSES:-}', name
        else:
            assert not {'SYNC_SEMESTERS','SYNC_EXTRA_COURSES'}&set(env), name


def test_faculties_only_for_sync_and_validate_env_ct14():
    """CT14 (plan calendar-tweaks §5.2; D342): SYNC_FACULTIES with the same expression, nowhere else."""
    for name,service in _project()['services'].items():
        env=service.get('environment') or {}
        if name in ('sync','validate-env'):
            assert env['SYNC_FACULTIES']=='${SYNC_FACULTIES:-non-kw}', name
        else:
            assert 'SYNC_FACULTIES' not in env, name


def test_validate_env_console_file_oc16():
    """OC16 (plan operator-config §6.2): validate-env runs as SYNC_UID:SYNC_GID with logs/; the override binds it;
    initialize-storage keeps its user and volumes in the project; the util image sets SYNC_ROOT."""
    c=_project()
    validate,init=c['services']['validate-env'],c['services']['initialize-storage']
    assert validate['user']=='${SYNC_UID:-1000}:${SYNC_GID:-1000}' and validate['network_mode']=='none'
    assert validate['read_only'] is True and 'env_file' not in validate
    assert init['user']=='0:0' and [m['source'] for m in init['volumes']]==['data','logs','state']
    override=_load(OVERRIDE)['services']['validate-env']
    sync={m['target']:m['source'] for m in _load(OVERRIDE)['services']['sync']['volumes']}
    assert [(m['type'],m['target'],m['source']) for m in override['volumes']]==[
        ('bind','/srv/upb-sync/logs',sync['/srv/upb-sync/logs'])]
    assert override['volumes'][0]['bind']['create_host_path'] is True
    dockerfile=(ROOT/'services/util/Dockerfile').read_text()
    assert 'SYNC_ROOT=/srv/upb-sync' in dockerfile


def test_schedule_only_for_sync_and_validate_env_sch4():
    """SCH4, SCH13 (plan scheduler §3.2): SYNC_SCHEDULE with the same expression for sync and validate-env only."""
    c=_project()
    for name,service in c['services'].items():
        env=service.get('environment') or {}
        if name in ('sync','validate-env'):
            assert env['SYNC_SCHEDULE']=='${SYNC_SCHEDULE:-0 3 * * *}', name
        else:
            assert 'SYNC_SCHEDULE' not in env, name


def test_videos_only_for_sync_and_validate_env_eo():
    """Plan env-options §F (D590): SYNC_VIDEOS with the same expression for sync and validate-env only; the encoding
    service stays as it is."""
    for name,service in _project()['services'].items():
        env=service.get('environment') or {}
        if name in ('sync','validate-env'):
            assert env['SYNC_VIDEOS']=='${SYNC_VIDEOS:-on}', name
        else:
            assert 'SYNC_VIDEOS' not in env, name


def test_sync_runs_as_a_long_lived_scheduler_sch13():
    """SCH13 (plan scheduler §6): sync stays up with upb-sync-scheduler; rights and mounts as before; the other
    services are unchanged."""
    c=_project()
    sync=c['services']['sync']
    assert sync['restart']=='unless-stopped' and sync['entrypoint']==['upb-sync-scheduler'] and sync['init'] is True
    assert 'command' not in sync and sync['read_only'] is True and sync['cap_drop']==['ALL']
    assert sync['security_opt']==['no-new-privileges:true'] and sync['tmpfs']==['/tmp']
    assert 'network_mode' not in sync and 'env_file' not in sync
    assert c['services']['encode-videos']['entrypoint']==['encode-videos']
    assert c['services']['calendar-sync']['entrypoint']==['calendar-sync']
    for rel in ('compose.yaml','services/sync/compose.yaml'):
        head=(ROOT/rel).read_text().splitlines()[0]
        assert 'One-shot' not in head and 'SYNC_SCHEDULE' in head, rel


def test_no_gui_password_variable_anywhere_ds2():
    """DS2 (plan device-sync §5.2; D400): no Compose file names a GUI password; no service has env_file."""
    files=[ROOT/'compose.yaml',*sorted((ROOT/'services').glob('*/compose.yaml')),ROOT/OVERRIDE]
    for path in files:
        assert 'SYNCTHING_GUI_PASSWORD' not in path.read_text(), path
        for name,service in ((yaml.safe_load(path.read_text()) or {}).get('services') or {}).items():
            assert 'env_file' not in service, (path,name)


# DS4 (plan device-sync §3.2, §7, §10; D391, D392, D396, D398, D400, D426): the device sync, part of every
# `docker compose up -d`; with an empty SYNCTHING_DEVICES syncthing-init ends with exit 0 and syncthing waits idle
# (DS6, DS7).

def _syncthing():
    return _project()['services']['syncthing-init'],_project()['services']['syncthing']


def test_device_sync_services_without_a_profile_ds4():
    c=_load('services/syncthing/compose.yaml')
    assert set(c['services'])=={'syncthing-init','syncthing'}
    assert c['volumes']=={'data':None,'syncthing':None} and c['networks']=={'syncthing':None}
    for name,service in _project()['services'].items():
        assert 'profiles' not in service, name
        # nothing waits for the device sync, which may be switched off (D426)
        assert not {'syncthing','syncthing-init'}&set(service.get('depends_on') or {}) or name=='syncthing', name
    for service in _syncthing():
        assert service['image']=='upb-sync-syncthing:local' and service['pull_policy']=='build'
        assert service['build']=={'context':'../..','dockerfile':'services/syncthing/Dockerfile','target':'runtime'}
        assert service['init'] is True and service['read_only'] is True and service['cap_drop']==['ALL']
        assert service['security_opt']==['no-new-privileges:true'] and 'command' not in service
        assert not {'env_file','secrets','configs'}&service.keys()
        assert not any(v.startswith(('IMT_','DAV_')) for v in service['environment'])
        assert [m['target'] for m in service['volumes']]==['/srv/upb-sync/data','/var/syncthing']
        assert [(m['type'],m['source']) for m in service['volumes']]==[('volume','data'),('volume','syncthing')]


def test_syncthing_init_starts_as_root_only_for_the_image_entrypoint_ds4():
    init,_=_syncthing()
    assert init['entrypoint']==['/bin/entrypoint.sh','initialize_syncthing.sh']  # DSS-R1
    assert init['user']=='0:0' and init['network_mode']=='none' and init['restart']=='no'
    assert init['cap_add']==['CHOWN','SETUID','SETGID']
    assert init['environment']=={'PUID':'${SYNC_UID:-1000}','PGID':'${SYNC_GID:-1000}',
                                 'SYNCTHING_DEVICES':'${SYNCTHING_DEVICES:-}'}  # D426: empty → exit 0
    assert 'read_only' not in init['volumes'][0] and 'ports' not in init and 'tmpfs' not in init
    assert init['depends_on']=={'validate-env':{'condition':'service_completed_successfully'},
                                'initialize-storage':{'condition':'service_completed_successfully'}}


def test_syncthing_reads_data_only_ds4():
    _,service=_syncthing()
    assert service['entrypoint']==['start_syncthing.sh']  # DSS-R1
    # D426: like the other lasting services; with an empty SYNCTHING_DEVICES it waits idle and comes back idle
    assert service['user']=='${SYNC_UID:-1000}:${SYNC_GID:-1000}' and service['restart']=='unless-stopped'
    assert service['hostname']=='upb-sync' and 'cap_add' not in service and 'network_mode' not in service
    assert service['volumes'][0]['read_only'] is True and 'read_only' not in service['volumes'][1]
    assert service['environment']=={'SYNCTHING_DEVICES':'${SYNCTHING_DEVICES:-}'}
    assert service['tmpfs']==['/run/syncthing:uid=${SYNC_UID:-1000},gid=${SYNC_GID:-1000},mode=0700']  # D400
    assert service['ports']==[
        {'target':8384,'published':'8384','host_ip':'127.0.0.1','protocol':'tcp'},
        {'target':22000,'published':'22000','protocol':'tcp'},
        {'target':22000,'published':'22000','protocol':'udp'}]
    assert service['networks']==['syncthing']
    assert service['depends_on']=={'validate-env':{'condition':'service_completed_successfully'},
                                   'syncthing-init':{'condition':'service_completed_successfully'}}


def test_device_list_only_for_the_device_sync_and_validate_env_ds4():
    c=_project()
    assert c['services']['validate-env']['environment']['SYNCTHING_DEVICES']=='${SYNCTHING_DEVICES:-}'
    for name,service in c['services'].items():
        if name not in ('syncthing-init','syncthing','validate-env'):
            assert not any(v.startswith('SYNCTHING_') for v in service.get('environment') or {}), name
    for name in ('sync','encode-videos','calendar-sync','validate-env','initialize-storage'):
        service=c['services'][name]
        assert 'syncthing' not in str(service.get('networks','')) and 'ports' not in service, name
        assert all(m['source']!='syncthing' for m in service.get('volumes',[])), name


def test_override_binds_data_into_both_device_sync_services_ds4():
    c=_load(OVERRIDE)['services']
    data=[m for m in c['sync']['volumes'] if m['target']=='/srv/upb-sync/data'][0]
    for name,read_only in (('syncthing-init',None),('syncthing',True)):
        (mount,)=c[name]['volumes']
        assert mount['type']=='bind' and mount['source']==data['source'] and mount['target']==data['target']
        assert mount['bind']['create_host_path'] is True and mount.get('read_only')==read_only, name


def test_vpn_values_only_for_validate_env_in_the_project_vpn4():
    """VPN4 (plan vpn §3.3; D434): without the extra file only validate-env gets the two VPN values."""
    c=_project()
    env=c['services']['validate-env']['environment']
    assert env['VPN_CERTIFICATE']=='${VPN_CERTIFICATE:-}'
    assert env['VPN_CERTIFICATE_PASSWORD']=='${VPN_CERTIFICATE_PASSWORD:-}'
    for name,service in c['services'].items():
        if name!='validate-env':
            assert not any(v.startswith('VPN_') for v in service.get('environment') or {}), name


# VPN4 (plan vpn §3.3; D431–D434, D440): the extra file services/vpn/compose.yaml, switched on with COMPOSE_FILE.

VPN_FILE='services/vpn/compose.yaml'
VPN_OVERRIDE='docs/examples/compose.vpn.override.yaml'
VPN_ENV={'VPN_CERTIFICATE':'${VPN_CERTIFICATE:-}','VPN_CERTIFICATE_PASSWORD':'${VPN_CERTIFICATE_PASSWORD:-}'}


def _all_compose_files():
    return [ROOT/'compose.yaml',*sorted((ROOT/'services').glob('*/compose.yaml')),ROOT/OVERRIDE,ROOT/VPN_OVERRIDE]


def test_vpn_file_is_not_included_by_the_root_vpn4():
    assert VPN_FILE not in _load('compose.yaml')['include']
    assert 'vpn' not in _project()['services']
    c=_load(VPN_FILE)
    assert c['name']=='upb-sync' and set(c['services'])=={'vpn-init','vpn','sync'}
    assert not {'include','volumes','networks','secrets','configs'}&c.keys()


def test_vpn_file_only_moves_sync_into_the_namespace_of_vpn_vpn4():
    sync=_load(VPN_FILE)['services']['sync']
    assert sync=={'network_mode':'service:vpn',
                  'depends_on':{'vpn':{'condition':'service_started','restart':True}}}


def test_vpn_service_least_privilege_vpn4():
    vpn=_load(VPN_FILE)['services']['vpn']
    assert vpn['build']=={'context':'.','dockerfile':'services/vpn/Dockerfile','target':'runtime'}
    assert vpn['image']=='upb-sync-vpn:local' and vpn['pull_policy']=='build'
    assert vpn['init'] is True and vpn['restart']=='unless-stopped' and vpn['read_only'] is True
    assert vpn['cap_drop']==['ALL'] and vpn['cap_add']==['NET_ADMIN']
    assert vpn['devices']==['/dev/net/tun:/dev/net/tun']
    assert vpn['security_opt']==['no-new-privileges:true']
    assert vpn['tmpfs']==['/run/vpn:mode=0700']
    assert vpn['entrypoint']==['start_vpn.sh']
    assert vpn['command']==['--first-pause','900','--max-pause','21600','--give-up-after','259200',
                            'videos.uni-paderborn.de']
    assert vpn['depends_on']=={'validate-env':{'condition':'service_completed_successfully'},
                               'vpn-init':{'condition':'service_completed_successfully'}}
    assert vpn['environment']==VPN_ENV
    # D510: only logs/ for its own lines; writes into logs/vpn/ through the group SYNC_GID, no DAC_OVERRIDE.
    assert vpn['volumes']==[{'type':'volume','source':'logs','target':'/srv/upb-sync/logs'}]
    assert vpn['group_add']==['${SYNC_GID:-1000}']
    assert not {'ports','secrets','configs','env_file','privileged','network_mode','networks','user',
                'extra_hosts','dns','sysctls','healthcheck'}&vpn.keys()


def test_vpn_init_prepares_the_log_folder_as_the_service_user_d510():
    init=_load(VPN_FILE)['services']['vpn-init']
    assert init['build']=={'context':'.','dockerfile':'services/vpn/Dockerfile','target':'runtime'}
    assert init['image']=='upb-sync-vpn:local' and init['pull_policy']=='build'
    assert init['init'] is True and init['restart']=='no' and init['read_only'] is True
    assert init['cap_drop']==['ALL'] and 'cap_add' not in init and init['security_opt']==['no-new-privileges:true']
    assert init['network_mode']=='none' and init['user']=='${SYNC_UID:-1000}:${SYNC_GID:-1000}'
    assert init['entrypoint']==['prepare_vpn_logs.sh']
    assert init['depends_on']=={'validate-env':{'condition':'service_completed_successfully'},
                                'initialize-storage':{'condition':'service_completed_successfully'}}
    assert init['volumes']==[{'type':'volume','source':'logs','target':'/srv/upb-sync/logs'}]
    assert not {'environment','devices','ports','tmpfs','command'}&init.keys()


def test_vpn_override_binds_the_logs_like_the_main_override_d510():
    """Host folders: the extra override binds the same logs/ as compose.override.yaml into vpn-init and vpn."""
    logs=[m for m in _load(OVERRIDE)['services']['sync']['volumes'] if m['target']=='/srv/upb-sync/logs'][0]
    c=_load(VPN_OVERRIDE)
    assert set(c['services'])=={'vpn-init','vpn'} and set(c)=={'services'}
    for name in ('vpn-init','vpn'):
        (mount,)=c['services'][name]['volumes']
        assert mount==logs, name
    assert '/compose.vpn.override.yaml' in (ROOT/'.gitignore').read_text().splitlines()


def test_vpn_values_only_in_vpn_and_validate_env_vpn4():
    for path in _all_compose_files():
        for name,service in ((yaml.safe_load(path.read_text()) or {}).get('services') or {}).items():
            env=set(service.get('environment') or {})
            if (path.relative_to(ROOT).as_posix(),name) in ((VPN_FILE,'vpn'),('services/util/compose.yaml','validate-env')):
                assert {'VPN_CERTIFICATE','VPN_CERTIFICATE_PASSWORD'}<=env, (path,name)
            else:
                assert not any(v.startswith('VPN_') for v in env), (path,name)
            if name=='vpn':
                assert not any(v.startswith(('IMT_','DAV_','SYNC','SYNCTHING_')) for v in env), (path,name)


def test_no_other_service_in_the_namespace_of_vpn_vpn4():
    for path in _all_compose_files():
        for name,service in ((yaml.safe_load(path.read_text()) or {}).get('services') or {}).items():
            if service.get('network_mode','').startswith(('service:','container:')):
                assert (path.relative_to(ROOT).as_posix(),name,service['network_mode'])==(VPN_FILE,'sync','service:vpn')


def test_vpn_file_names_how_to_switch_it_on_vpn4():
    head=(ROOT/VPN_FILE).read_text().splitlines()[:4]
    assert any('COMPOSE_FILE=compose.yaml:services/vpn/compose.yaml' in entry for entry in head)
