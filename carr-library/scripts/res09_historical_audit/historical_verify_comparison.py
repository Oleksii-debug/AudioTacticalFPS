import copy
import json
import os
from pathlib import Path
import zipfile
import pytest
from verify_comparison import audit, bind_cases, compare, PINS

DATA = Path(os.environ.get('RES09_EVIDENCE_DIR', str(Path(__file__).parent.parent)))

@pytest.fixture(scope='module')
def pairs():
    return [audit(DATA / ('res09-'+name+'-evidence.zip'), PINS[name]) for name in ('argos','hplt')]

@pytest.fixture
def evidence():
    with zipfile.ZipFile(DATA/'res09-hplt-evidence.zip') as z:
        docs=json.loads(z.read('probe/en-uk/structured-translation.json'))['documents']
        cases=json.loads(z.read('probe/quality-review-en-uk.json'))['cases']
    rows=docs[0]['sections']
    start=next(i for i,row in enumerate(rows) if row['text']=='RES09-Q001\n')
    return docs,cases,rows,start

@pytest.mark.parametrize('name',['argos','hplt'])
def test_original_archive(name):
    assert audit(DATA/('res09-'+name+'-evidence.zip'), PINS[name])['commit']

def test_wrong_pin():
    with pytest.raises(ValueError,match='archive pin mismatch'):
        audit(DATA/'res09-hplt-evidence.zip', PINS['argos'])

def test_exact_pair(pairs):
    result=compare(*pairs)
    assert result['en-uk']['paired_cases']==result['uk-en']['paired_cases']==32
    assert sum(x['hplt_exact_pass'] for x in result.values())==2
    assert sum(x['argos_exact_pass'] for x in result.values())==1

@pytest.mark.parametrize('field,value',[('source','changed'),('reference','changed'),('source_sha256','0'*64),('checklist','changed'),('id','Q099')])
def test_incomparable_pair(pairs,field,value):
    a,b=copy.deepcopy(pairs)
    b['directions']['uk-en']['cases'][0][field]=value
    with pytest.raises(ValueError,match='incomparable|inventory'):
        compare(a,b)

@pytest.mark.parametrize('mode', ['wrong-output','wrong-source','wrong-id','wrong-hash','wrong-exact','reordered','missing-case','changed-frame','changed-prose','duplicate-document'])
def test_forged_review(evidence,mode):
    docs,cases,rows,start=evidence
    if mode=='wrong-output': cases[0]['derivative']='changed'
    elif mode=='wrong-source': cases[0]['source']='changed'
    elif mode=='wrong-id': cases[0]['id']='Q099'
    elif mode=='wrong-hash': cases[0]['derivative_sha256']='0'*64
    elif mode=='wrong-exact': cases[23]['exact_tokens']['A_B-09']=True
    elif mode=='reordered': cases[0],cases[1]=cases[1],cases[0]
    elif mode=='missing-case': cases.pop()
    elif mode=='changed-frame': rows[start-1]['translated']='```\n'
    elif mode=='changed-prose': rows[start+2]['translated']='changed'
    elif mode=='duplicate-document': docs.append(copy.deepcopy(docs[0]))
    with pytest.raises(ValueError):
        bind_cases(docs,cases)
