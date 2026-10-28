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
    assert set(c['services'])=={'sync'}
    for mount in c['services']['sync']['volumes']:
        assert mount['type']=='bind' and mount['bind']['create_host_path'] is False
