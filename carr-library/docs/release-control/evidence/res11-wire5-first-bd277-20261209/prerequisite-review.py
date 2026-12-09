import ast,hashlib,json,posixpath,re,subprocess,zipfile
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path('/workspace/scratch/b385f3b6c0c0')
REPO=ROOT/'resonance'
OUT=ROOT/'wire5-bd277-gates'
LOCAL='be45e28cebcb461ddd245598cad5c5b1078f936d'
PUBLIC='bd277d25982bb1f6baf7d83052ab16211fc20368'
TREE='f64e0c5fd7d26cb7353634df83be5c76e169a20d'
CAMPAIGN='a179c0ce289c7af03dd4bd752fc7ba39a8a0ef7fa7168b9c62b9ead3a19b1345'
def git(*args):return subprocess.check_output(['git',*args],cwd=REPO)
_reader=subprocess.Popen(['git','cat-file','--batch'],cwd=REPO,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
def raw(path):
 _reader.stdin.write((LOCAL+':'+path+'\n').encode());_reader.stdin.flush()
 fields=_reader.stdout.readline().split();assert len(fields)==3 and fields[1]==b'blob',(path,fields)
 data=_reader.stdout.read(int(fields[2]));assert _reader.stdout.read(1)==b'\n';return data
def sha(b):return hashlib.sha256(b).hexdigest()
assert git('rev-parse',LOCAL+'^{tree}').decode().strip()==TREE
product=git('rev-parse',LOCAL+':carr-library').decode().strip()
receipt=dict(schema='carr-independent-first-wire5-prerequisite-review/1',reviewer='/root',reviewed_at=datetime.now(timezone.utc).isoformat(),source_commit=PUBLIC,reviewed_local_equal_tree=LOCAL,full_tree=TREE,run_id=48432969555,source_job_id=148764205397,native_job_id=148764205933,scope='Required source and actual Windows-native entrypoint prerequisites only. No actual-model quality, NVDA, physical keyboard or final package claim.',artifacts=[])
for name,identity,expected in [('source',16349126166,'8e1457170404c580fd869f6b9f81fdcc6edd5fa2298c979e51844fb02da5646e'),('native',16348176299,'0aca0a4305121b2612a942df2c0871633c73d8cf468050299e41ee7abe27bfed')]:
 data=(OUT/(name+'.zip')).read_bytes();assert sha(data)==expected
 with zipfile.ZipFile(OUT/(name+'.zip')) as z:
  assert z.testzip() is None
  assert z.read('source-commit.txt').decode('utf-8-sig').strip()==PUBLIC
  assert z.read('product-tree.txt').decode('utf-8-sig').strip()==product
  receipt['artifacts'].append(dict(kind=name,artifact_id=identity,bytes=len(data),sha256=expected,members=len(z.infolist()),crc='PASS',source_and_product_identity='PASS'))
  if name=='source':
   before=json.loads(z.read('source-before.json'));after=json.loads(z.read('source-after.json'));integrity=json.loads(z.read('source-integrity.json'));pre=json.loads(z.read('preflight.json'))
   assert before==after and len(before)==1872
   for path,digest in before.items():
    p=posixpath.normpath('carr-library/'+path)
    assert sha(raw(p))==digest,p
   assert integrity['status']=='PASS' and not integrity['errors'] and not integrity['changed'] and integrity['files']==len(before)
   log=z.read('source-tests.txt');assert sha(log)==integrity['source_tests_sha256']
   counts=re.findall(r'^PASS: (.+?): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+)',log.decode(),re.M)
   assert len(counts)==22 and sum(int(c[1]) for c in counts)==765 and all(c[2:]==('0','0','0') for c in counts)
   assert 'Required suites complete: 22; passed=22; failed=0' in log.decode()
   assert pre['status']=='FROZEN_BEFORE_INFERENCE' and pre['source_commit']==PUBLIC and pre['campaign_sha256']==CAMPAIGN and pre['frozen_src_tree']=='68c295841c2117736b6ea622c5084ca2c64ed119' and pre['model_execution']=='NOT_STARTED'
   assert sha(z.read('campaign.json'))==CAMPAIGN
   receipt['source']=dict(status='PASS',full_modules=22,tests=765,failed=0,skipped=0,all_before_after_and_exact_tree_file_hashes=len(before),primary_log_sha256=sha(log),manifest_sha256=CAMPAIGN,pre_inference_freeze='PASS',modules=[dict(path=c[0],passed=int(c[1])) for c in counts])
  else:
   validator_path='carr-library/tests/ui/native_federated_provider_smoke.py'
   validator=raw(validator_path);nodes=ast.parse(validator.decode()).body
   env={};exec(compile(ast.Module(body=[n for n in nodes if isinstance(n,ast.FunctionDef) and n.name in ('require','validate_rows')],type_ignores=[]),validator_path,'exec'),env)
   locales=[]
   for language in ('en','uk'):
    report=json.loads(z.read('native-'+language+'.json'))
    assert report['status']==report['windows_native']=='PASS' and not report['errors'] and report['language']==language
    assert report['probe_sha256']==sha(raw('carr-library/tests/ui/native_local_research_smoke.py'))
    assert report['provider_observer_sha256']==sha(raw('carr-library/tests/ui/probe_literature_matrix_providers.py'))
    assert report['provider_validator_sha256']==sha(validator)
    for module,digest in report['source_sha256'].items():assert sha(raw('carr-library/src/'+module.replace('.','/')+'.py'))==digest
    assert len(report['checks'])==113 and len(report['native_menus'])==4 and len(report['native_providers'])==11 and len(report['button_key_activations'])==11
    assert all(x['observed'] for x in report['button_key_activations']) and not report['native_menu_cleanup']
    for observation in report['native_providers']:
     assert observation['status']=='PASS';env['validate_rows'](observation['targets'],observation['rows'])
    for menu in report['native_menus']:
     assert menu['opened'] and menu['closed'] and menu['selected']==menu['target'] and menu['native_target']==(menu['target'] & 0xffff)
     observations=menu['native_observations'];assert any(x['in_menu'] for x in observations)
     assert all(x['calling_thread']==x['thread'] for x in observations)
     assert all(x['owner_hwnd']==x['foreground_hwnd'] for x in observations[:-1])
     assert not observations[-1]['in_menu'] and observations[-1]['foreground_hwnd']==observations[-1]['active_hwnd']>0
     if menu['epoch']>1:
      state={2:'question-consent-cancel',3:'question-save',4:'question-stop'}[menu['epoch']]
      question=next(x for x in report['native_providers'] if x['state']==state)
      assert observations[-1]['focus_hwnd']==question['targets'][0]['hwnd']
     assert any(menu['native_target'] in x['highlighted'] for x in observations)
    assert report['model_transport']=='SYNTHETIC_NO_NETWORK' and report['actual_model']=='NOT_RUN_BY_THIS_PROBE' and report['physical_keyboard']==report['nvda']=='NOT_RUN'
    locales.append(dict(language=language,status='PASS',checks=len(report['checks']),keyboard_events=len(report['keyboard_events']),observed_button_activations=len(report['button_key_activations']),native_menu_epochs=len(report['native_menus']),independently_rechecked_uia_msaa_states=len(report['native_providers']),native_scenario_seconds=report['native_scenario_seconds'],report_sha256=sha(z.read('native-'+language+'.json'))))
   receipt['native']=dict(status='PASS',source_probe_validator_observer_hashes='EXACT',locales=locales,actual_model='NOT_RUN_BY_THIS_PROBE',physical_keyboard='NOT_RUN',nvda='NOT_RUN',application_installed=json.loads(z.read('source-runtime.json'))['application_installed'])
receipt['verdict']='PREREQUISITES_PASS_ACTUAL90_AND_INDEPENDENT_QUALITY_PENDING'
(OUT/'review.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'verdict':receipt['verdict'],'review_sha256':sha((OUT/'review.json').read_bytes()),'source_files':len(before),'source_tests':765,'native':receipt['native']['locales']},ensure_ascii=False))
