from copy import deepcopy
from pathlib import Path
import pytest
import yaml
from panda_sync.fristen.regeldatei import lade, pruefe, RegelnUngueltig

DATEI=Path(__file__).parents[2]/'config/fristen-regeln.yaml'

def test_gepflegte_datei():
    r=lade(DATEI)
    assert r.geprueft.isoformat()=='2026-10-27'
    assert len(r.regeln)>=8
    assert all('beleg' in u for x in r.regeln for u in x.get('uhrzeiten',{}).values())

@pytest.mark.parametrize('fehler',['schluessel','uhrzeit','beleg','id','zyklus','bezug','datum','typ','uhrzeiten-schluessel'])
def test_strikt_ungueltig(fehler):
    d=yaml.safe_load(DATEI.read_text())
    r=d['regeln'][0]
    if fehler=='schluessel':r['unbekannt']=1
    elif fehler=='uhrzeit':del r['uhrzeiten']['WS']['ende']
    elif fehler=='beleg':del r['uhrzeiten']['WS']['beleg']
    elif fehler=='id':d['regeln'].append(deepcopy(r))
    elif fehler=='zyklus':r['beginn']={'bezug':r['id']+'.beginn'}
    elif fehler=='bezug':r['beginn']={'bezug':'gibts-nicht.beginn'}
    elif fehler=='datum':r['beginn']={'tag_monat':{'WS':'31.02.','SS':'15.02.'}}
    elif fehler=='typ':r['typ']='nichts'
    else:r['uhrzeiten']['Sommer']=r['uhrzeiten']['WS']
    with pytest.raises(RegelnUngueltig):pruefe(d)

@pytest.mark.parametrize('text',['version: [', 'version: 2', 'version: 1\nversion: 1', '!!python/object:abc {}'])
def test_yaml_fehler(text,tmp_path):
    p=tmp_path/'regeln.yaml';p.write_text(text)
    with pytest.raises(RegelnUngueltig):lade(p)
