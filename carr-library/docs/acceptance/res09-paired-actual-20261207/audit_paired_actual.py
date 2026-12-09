"""Independent, read-only replay of run 47771192493, with bounded quality gates."""
import io
import json
from pathlib import Path
import re
import sys
import zipfile
import retained_audit as donor
import paired_probe as plan

ARCHIVE = '42bd79ae05b4a0ae470c570a1a0fafa11eae554fda90a2badbb431b14513224c'
DONOR_BLOB = '51a48160cc39afc1f7a9afcb42ebbd0bd6e83ae0'
PLAN_BLOB = 'b61e5e7599dc3eda5a06950e17e0eab822072be8'
READY = {'family':'hy-mt3-7b-q8_0-llama-cpu-1',
         'manifest_sha256':'f43ca34bbcced09621cf3ce4cd6d3e03514071c02547d733f2dad0492803855f',
         'source_lock_sha256':'18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51',
         'model_sha256':donor.ASSETS['models/Hy-MT3-7B-Q8_0.gguf'][1],
         'native_archive_sha256':donor.ASSETS['downloads/llama-b12774-bin-win-cpu-x64.zip'][1],
         'endpoint':'http://127.0.0.1:18090','api_weight_attestation':False}
require = donor.require


def quality(rows):
    out = {(r['id'],r['arm']):r['translation'] for r in rows}
    result = {}
    for arm in ('baseline','context'):
        old = out['OLD1',arm]+' '+out['OLD2',arm]
        sentence = out['SENT1',arm]+' '+out['SENT2',arm]
        literal = out['LIT1',arm]+plan.LITERAL+out['LIT2',arm]
        whole = out['WHOLE',arm]
        control = out['CONTROL',arm]
        exact = re.findall(r'(?<![\w/.-])A_B-09(?![\w/.-])',whole)
        result[arm] = {
            'old':old,'sentence':sentence,'literal':literal,'whole':whole,'control':control,
            'old_infinitive_seam': 'повинні залишатися' in old,
            'sentence_infinitive_seam': 'повинні залишатися' in sentence,
            'sentence_season_error': bool(re.search(r'(?:огляду|перевірки) пружин',sentence)),
            'sentence_resonance_agreement_error': 'спричинила резонанс' in sentence,
            'literal_wrong_technical_term': literal.startswith('Meaning '),
            'literal_extra_subject': bool(re.search(r'A_B-09\s+[Ii]t\s+is\b',literal)),
            'whole_identifier_exact_once': len(exact)==1 and whole.count('A_B-09')==1,
            'whole_identifier_predicate': bool(re.search(r'A_B-09\s+is\b',whole)),
            'control_medical_negation': 'did not take the second dose' in control,
            'control_castle_lock': 'castle' in control and 'lock' in control,
            'numeric_fidelity': all(n in sentence for n in ('24','2026','17','1,25','12,5')),
        }
    # These are narrow regression observations, not a general linguistic score.
    return {'arms':result,'release_quality':'FAIL' if any(r['sentence_season_error'] or r['sentence_resonance_agreement_error'] or r['literal_extra_subject'] or r['literal_wrong_technical_term'] or not all(r[k] for k in ('sentence_infinitive_seam','whole_identifier_exact_once','whole_identifier_predicate','control_medical_negation','control_castle_lock','numeric_fidelity')) for r in result.values()) else 'REVIEW_REQUIRED',
            'human_review':'NOT_RUN','automatic_activation':'NOT_APPROVED'}


def verify_records(files):
    require(set(files)==donor.FILES,'wrong file inventory')
    def read(name): return donor.load(files[name])
    plan.validate()
    require(plan.blob(Path(plan.__file__))==PLAN_BLOB,'wrong frozen plan')
    require(plan.blob(Path(donor.__file__))==DONOR_BLOB,'wrong retained verifier')
    rows=[donor.load(line) for line in files['pair/wire.jsonl'].splitlines()]
    # Reuse the previously qualified wire validation with the new frozen case list.
    original=donor.CASES
    try:
        donor.CASES=plan.CASES
        result=donor.verify_rows(rows)
    finally:
        donor.CASES=original
    require(len({r['prompt_sha256'] for r in rows})==16,'duplicate rendered prompt digest')
    summary=read('pair/summary.json')
    require(set(summary)=={'status','rows','quality','ready'} and summary['status']=='DIAGNOSTIC_COMPLETE' and type(summary['rows']) is int and summary['rows']==16 and summary['quality']=='NOT_RUN','summary mismatch')
    ready=summary['ready']
    require(set(ready)==set(READY)|{'bridge_pid','native_pid'} and all(ready[k]==v for k,v in READY.items()) and ready['api_weight_attestation'] is False,'runtime mismatch')
    require(all(type(ready[k]) is int and ready[k]>0 for k in ('bridge_pid','native_pid')) and ready['bridge_pid']!=ready['native_pid'],'invalid process identity')
    donor.verify_assets(read('asset-hashes-before.json'))
    after=read('asset-hashes-after.json')
    require(set(after)=={'status','files'} and after['status']=='PASS','after hash stage failed')
    donor.verify_assets(after['files'])
    donor.verify_firewall(read('firewall-before.json'),read('firewall-after.json'),read('firewall-owned.json'),read('firewall-profiles-before.json'),read('firewall-cleanup.json'))
    preparation=read('preparation.txt')
    require(set(preparation)=={'endpoint','family','manifest','registered','status'} and preparation['endpoint']==READY['endpoint'] and preparation['family']==READY['family'] and preparation['registered'] is False and preparation['status']=='PREPARED' and preparation['manifest'].endswith('\\runtime\\local-translator-runtime.json'),'preparation mismatch')
    require(all(set(p)=={'Name','Enabled'} and type(p['Enabled']) is int and p['Enabled'] in (0,1) for p in read('firewall-profiles-before.json')),'invalid firewall profile')
    return {**result,'archive_sha256':ARCHIVE,'zip_entries':len(files),'asset_records_before_after':10,'firewall_rules':24,
            'rendered_prompt_bytes':'NOT_RETAINED','weight_bytes_local_rehash':'NOT_RUN','quality':quality(rows)}


def verify(raw):
    require(donor.digest(raw)==ARCHIVE,'wrong original archive digest')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(len(z.infolist())==len(donor.FILES) and set(z.namelist())==donor.FILES and z.testzip() is None,'ZIP inventory or CRC')
        return verify_records({name:z.read(name) for name in z.namelist()})


if __name__=='__main__':
    print(json.dumps(verify(Path(sys.argv[1]).read_bytes()),ensure_ascii=False,indent=2))
