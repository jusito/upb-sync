from copy import deepcopy
from pathlib import Path
import pytest
import yaml
from panda_sync.deadlines.rule_file import load, check, RulesInvalid

FILE=Path(__file__).parents[2]/'config/fristen-regeln.yaml'

def test_maintained_file():
    r=load(FILE)
    assert r.checked.isoformat()=='2026-10-27'
    assert len(r.rules)>=8
    assert all('beleg' in u for x in r.rules for u in x.get('uhrzeiten',{}).values())

@pytest.mark.parametrize('error',['schluessel','uhrzeit','beleg','id','zyklus','bezug','datum','typ','uhrzeiten-schluessel'])
def test_strict_invalid(error):
    d=yaml.safe_load(FILE.read_text())
    r=d['regeln'][0]
    if error=='schluessel':r['unbekannt']=1
    elif error=='uhrzeit':del r['uhrzeiten']['WS']['ende']
    elif error=='beleg':del r['uhrzeiten']['WS']['beleg']
    elif error=='id':d['regeln'].append(deepcopy(r))
    elif error=='zyklus':r['beginn']={'bezug':r['id']+'.beginn'}
    elif error=='bezug':r['beginn']={'bezug':'gibts-nicht.beginn'}
    elif error=='datum':r['beginn']={'tag_monat':{'WS':'31.02.','SS':'15.02.'}}
    elif error=='typ':r['typ']='nichts'
    else:r['uhrzeiten']['Sommer']=r['uhrzeiten']['WS']
    with pytest.raises(RulesInvalid):check(d)

@pytest.mark.parametrize('text',['version: [', 'version: 2', 'version: 1\nversion: 1', '!!python/object:abc {}'])
def test_yaml_error(text,tmp_path):
    p=tmp_path/'regeln.yaml';p.write_text(text)
    with pytest.raises(RulesInvalid):load(p)
