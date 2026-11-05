from copy import deepcopy
import pytest
import yaml
from helpers.paths import DEADLINE_RULES
from upb_sync.deadlines.rule_file import load, check, RulesInvalid

FILE=DEADLINE_RULES

def test_maintained_file():
    r=load(FILE)
    assert r.checked.isoformat()=='2026-10-27'
    assert len(r.rules)>=8
    assert all('evidence' in u for x in r.rules for u in x.get('times',{}).values())

@pytest.mark.parametrize('error',['schluessel','uhrzeit','evidence','id','zyklus','reference','date','type','uhrzeiten-schluessel'])
def test_strict_invalid(error):
    d=yaml.safe_load(FILE.read_text())
    r=d['rules'][0]
    if error=='schluessel':r['unknown']=1
    elif error=='uhrzeit':del r['times']['WS']['end']
    elif error=='evidence':del r['times']['WS']['evidence']
    elif error=='id':d['rules'].append(deepcopy(r))
    elif error=='zyklus':r['begin']={'reference':r['id']+'.begin'}
    elif error=='reference':r['begin']={'reference':'gibts-nicht.beginn'}
    elif error=='date':r['begin']={'day_month':{'WS':'31.02.','SS':'15.02.'}}
    elif error=='type':r['type']='nichts'
    else:r['times']['Sommer']=r['times']['WS']
    with pytest.raises(RulesInvalid):check(d)

@pytest.mark.parametrize('text',['version: [', 'version: 2', 'version: 1\nversion: 1', '!!python/object:abc {}'])
def test_yaml_error(text,tmp_path):
    p=tmp_path/'regeln.yaml';p.write_text(text)
    with pytest.raises(RulesInvalid):load(p)


def test_checkout_file_is_version_2_and_version_1_is_invalid(tmp_path):
    """RD11 (plan readability §3.7): no reading path for the old keys."""
    d=yaml.safe_load(FILE.read_text(encoding='utf-8'))
    assert d['version']==2 and set(d)=={'version','checked','rules'}
    assert {r['topic'] for r in d['rules']}=={'course-registration','course-deregistration','exam-registration',
                                              'exam-deregistration'}
    old=deepcopy(d);old['version']=1
    with pytest.raises(RulesInvalid):check(old)
    legacy={'version':1,'geprueft':'2026-10-27','regeln':d['rules']}
    with pytest.raises(RulesInvalid):check(legacy)
