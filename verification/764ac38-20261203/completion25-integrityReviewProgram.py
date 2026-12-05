"""Read-only examination of already produced original evidence; no subject execution."""
from __future__ import annotations
import ast
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re
import sys
import zipfile

BASE = Path('/tmp/resonance-installed475213-764ac38')
ORIG = Path('/tmp/resonance-completion25-764ac38/originals')
ARCHIVE = ORIG.parent / 'native475213.zip'
AUDIT = BASE / 'audit'
STAGED = Path('/tmp/resonance-workflow-transport-764ac38/staged')
SOURCES = Path('/tmp/resonance-shutdown-fix-764ac38/work')
HEAD = '1219121569a63db6ded6cef8d45a8ae95dc2383a'
TREE = 'b2431403848c4d13834400bce541cd1f7725d6c0'
APP = '016373a0dbb7270d5f2da8ba45112a91b4d784fa'
APP_TREE = 'a3f2de3c828f153484be9fb28efb37d6c1051203'
WF = 'e976487536f4d4f47e0e1011c59279af3bdde95d'
MANIFEST = '57bb7b758f45604091d0b84617da96ae2fbed9f69dd86e0c94f2e2d01d9a0e0d'
WHEEL = '24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46'
MODEL = '028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5'
RECIPE = '9b87f6a61af2d572090c4f58a5035e72f5c4b054aef8afbd7e39d8a216352efb'
checks = Counter()
refs = {}

def require(ok, label):
    if not ok:
        raise AssertionError(label)
    checks[label.split(':', 1)[0]] += 1

def identity(b):
    return {'bytes': len(b), 'sha256': hashlib.sha256(b).hexdigest(),
            'blob': hashlib.sha1(b'blob ' + str(len(b)).encode() + bytes([0]) + b).hexdigest()}

def matches(b, row):
    got = identity(b)
    return all(got[k] == row[k] for k in ('bytes', 'sha256'))

def no_duplicate(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError('Duplicate original JSON key')
        d[k] = v
    return d

def json_bytes(b):
    return json.loads(b, object_pairs_hook=no_duplicate,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))

def raw(name):
    return (ORIG / name).read_bytes()

def original(name):
    return json_bytes(raw(name))

def compact(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')

def sha_text(v):
    return hashlib.sha256(v.encode('utf-8')).hexdigest()

def constant_map(path):
    result = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                result[node.targets[0].id] = ast.literal_eval(node.value)
            except (ValueError, TypeError):
                pass
    return result

authority = json_bytes((BASE / 'inputs/authority.json').read_bytes())
require(authority['actual'] == {'qualifier': HEAD, 'tree': TREE,
    'run_id': 47521320880, 'job_id': 145678115744, 'attempt': 1}, 'authority:exact run')
require(authority['artifact'] == {'id': 15937271388,
    'name': 'madlad7-v2-installed-owner-evidence-47521320880', 'bytes': 40868593,
    'sha256': '3ce2864ff35b326ee7c5c99116f702c07fa07122f257c1756de07323a13223bb'}, 'authority:artifact')
require(matches(ARCHIVE.read_bytes(), authority['artifact']), 'originals:whole archive')
for path in sorted(ORIG.rglob('*')):
    if path.is_file():
        refs[path.relative_to(ORIG).as_posix()] = identity(path.read_bytes())
require(len(refs) == 310 and sum(x['bytes'] for x in refs.values()) == 60133231, 'originals:complete310')
inventory = original('evidence-inventory.json')
require(set(inventory['files']) == set(refs) - {'evidence-inventory.json'}, 'originals:inventory exact names')
require(inventory['count'] == 309 and inventory['bytes'] == 60083636, 'originals:inventory totals')
for name, row in inventory['files'].items():
    require(all(refs[name][k] == row[k] for k in ('bytes', 'sha256')), 'originals:whole member identity')
require(inventory['complete_original_bytes'] is True and inventory['model_payload_included'] is False,
        'originals:scope')

run = json_bytes((BASE / 'inputs/api/run.json').read_bytes())
jobs = json_bytes((BASE / 'inputs/api/jobs.json').read_bytes())
job = jobs['jobs'][0]
require(run['id'] == 47521320880 and run['head_sha'] == HEAD and run['run_attempt'] == 1
        and run['status'] == 'completed' and run['conclusion'] == 'success', 'authority:terminal run')
require(jobs['total_count'] == 1 and job['id'] == 145678115744 and job['run_id'] == run['id']
        and job['head_sha'] == HEAD and job['status'] == 'completed' and job['conclusion'] == 'success',
        'authority:terminal job')
require(all(x['status'] == 'completed' and x['conclusion'] == 'success' for x in job['steps']),
        'authority:all actual steps successful')

helper_constants = constant_map(STAGED / 'installed_owner_artifact.py')
source = original('source/source-contracts.json')
admit = original('source/source-admission.json')
source_after = original('source/source-after.json')
require(source['status'] == admit['status'] == source_after['status'] == 'PASS', 'source:statuses')
require(source['qualification_commit'] == admit['qualification_commit'] == HEAD, 'source:current head')
require(source['application_commit'] == APP and source['application_tree'] == APP_TREE, 'source:application')
sources = source['source_before']
require(len(sources) == 56 and sources == source['source_after'] == admit['sources']
        == source_after['source_before'] == source_after['source_after'], 'source:complete before after')
require(sources['.github/workflows/resonance-madlad7-v2-installed-owner.yml']['blob'] == WF,
        'source:current self workflow')
for name, blob in helper_constants['FIXED_SOURCE_BLOBS'].items():
    require(sources[name]['blob'] == blob, 'source:current fixed source')
require(source['tests'] == source['expected_tests'] == admit['fresh_contracts'] == 154
        and admit['reused_current_contracts'] == 0 and admit['historical_contracts'] == 102,
        'source:154 fresh no reused authority')
require(source['error_type'] is None and source['source_worktree_unchanged'] is True
        and source['historical_source_gates'] == 'RETAINED_ONLY_NOT_CURRENT_SOURCE_AUTHORITY'
        and all(x['used_for_current_qualification'] is False for x in admit['historical_gates']),
        'source:historical explicit boundary')
require(source['python'].startswith('3.11.9 ') and '3.11.9' in source['executable'], 'source:actual host3119')
source_rows = []
for row, expected in zip(source['results'], helper_constants['FRESH_CASES'], strict=True):
    module, path, cls, count = expected
    require((row['module'], row['path'], row['class_name'], row['expected_tests']) == tuple(expected),
            'source:exact ordered class')
    child_name = f'source/source-contracts-{module}.json'
    child = original(child_name)
    require(child == row['report'] and child['status'] == row['status'] == 'PASS'
            and child['tests'] == count and row['returncode'] == 0 and row['error_type'] is None,
            'source:whole child result')
    require(all(child[x] == 0 and type(child[x]) is int for x in
        ('errors', 'expected_failures', 'failures', 'skipped', 'unexpected_successes')), 'source:zero categories')
    for stream in ('stdout', 'stderr'):
        require(matches(raw(f'source/source-contracts-{module}.{stream}.log'), row['logs'][stream]),
                'source:whole log hash')
    text = raw(f'source/source-contracts-{module}.stderr.log').decode('utf-8')
    methods = re.findall(r'^(test_\w+) \([^\n]+\) \.\.\. ok$', '\n'.join(text.splitlines()), re.M)
    require(len(methods) == count and len(set(methods)) == count and text.rstrip().endswith('OK'),
            'source:complete named methods')
    source_rows.append({**row, 'observed_method_names': methods,
        'test_source': sources[path], 'original_child': refs[child_name]})

q = original('native/qualification.json')
require(q['status'] == 'PASS' and q['qualification_commit'] == HEAD
        and q['application_commit'] == APP and q['application_tree'] == APP_TREE, 'qualification:actual identity')
require(q['execution'] == 'INSTALLED_APPLICATION_AND_DELIVERED_OWNER_CLI'
        and q['gui_or_nvda'] == 'NOT_RUN_BY_THIS_ROUTE'
        and q['linguistic_quality'] == 'NOT_REVIEWED'
        and q['default_promotion'] == 'NOT_QUALIFIED', 'qualification:truthful scope')
require(q['source_before'] == q['source_after'] and q['kit_before'] == q['kit_after']
        and q['acquisition_inputs_before'] == q['acquisition_inputs_after']
        and q['complete_source_after_audit'] is True and q['complete_model_after_audit'] is True,
        'qualification:whole before after maps')
for name, row in q['source_before']['tooling'].items():
    require(row == sources[name], 'qualification:tooling matches current source gate')
for name, row in q['evidence'].items():
    require(matches(raw('native/' + name), row), 'qualification:all230 evidence rows')

state = original('core/current/current-core-state.json')
before = original('core/current/installed-before.json')
after = original('core/current/installed-after.json')
require(before == after == state['installed_identity'] == q['installed_before'] == q['installed_after'],
        'core:all complete installed identities equal')
require(before['bundle_profile'] == 'QUALIFIED_FULL_SETUP55' and before['commit'] == APP
        and before['tree'] == APP_TREE and before['wheel_sha256'] == WHEEL
        and before['manifest_sha256'] == MANIFEST and before['python'].startswith('3.11.18 '),
        'core:exact full Setup55 identity')
require(state['manifest'] == {'bytes': 552748, 'sha256': MANIFEST}, 'core:manifest full identity')
sbom_path = SOURCES / 'carr-library/packaging/windows-semantic-sbom.cdx.json'
require(identity(sbom_path.read_bytes()) == sources['carr-library/packaging/windows-semantic-sbom.cdx.json'],
        'core:exact committed semantic sbom')
sbom = json_bytes(sbom_path.read_bytes())
versions = {re.sub(r'[-_.]+', '-', x['name']).lower(): x['version'] for x in sbom['components']}
require(len(versions) == 55 and versions == before['core_versions'] and versions['numpy'] == '2.3.5',
        'core:complete55 versions')
require(before['installed_python_files'] == 475 and before['installed_wheel_members'] == 563
        and before['wheel_archive_members'] == 564, 'core:installed wheel and source counts')
require(raw('core/current/source-wheel-before.json') == raw('core/current/source-wheel-after.json')
        and refs['core/current/source-wheel-before.json']['sha256'] == before['source_proof_sha256'],
        'core:whole source wheel proof unchanged')
proof = original('core/current/source-wheel-before.json')
require(proof['status'] == 'PASS' and proof['payload_files'] == 547 and proof['required_runtime_files'] == 475
        and proof['source_commit'] == APP and proof['source_tree'] == APP_TREE
        and proof['wheel_sha256'] == WHEEL and proof['manifest_sha256'] == MANIFEST, 'core:whole source wheel identity')
cleanup = original('core/current/cleanup-result.json')
verify = original('core/current/verify-result.json')
require(verify['status'] == cleanup['status'] == 'PASS' and cleanup['error_type'] is None
        and cleanup['result']['actual_uninstall'] is True
        and cleanup['result']['current_program_files_absent'] is True
        and cleanup['result']['registration_absent'] is True, 'core:post verify and owned uninstall')

kit = original('kit-build.json')
kit_name = 'delivered-kit/Resonance-MADLAD7-V2-Owner-Kit.zip'
require(kit == q['kit_before'] and kit['status'] == 'KIT_READY_FOR_INSTALLED_QUALIFICATION'
        and matches(raw(kit_name), kit['archive']),
        'kit:complete original archive')
kit_members = {}
with zipfile.ZipFile(ORIG / kit_name) as z:
    require(len(z.infolist()) == len(set(z.namelist())) == 45, 'kit:exact45 members')
    for info in z.infolist():
        data = z.read(info)
        require(matches(data, kit['archive']['members'][info.filename]), 'kit:complete bytes and CRC')
        kit_members[info.filename] = identity(data)
    for name, blob in helper_constants['KIT_FIXED_GIT'].items():
        require(kit_members[name]['blob'] == blob, 'kit:fixed source identity')
    lock = json_bytes(z.read('tools/madlad7-v2-setup/source-lock.json'))
require(kit['archive']['members'] == kit['extracted']['files'], 'kit:reextracted45 exact')
require(kit['model_payload_included'] is False and q['startup_model_copy_bytes'] == 0,
        'kit:persistent payload not copied into kit or Start')

ra = original('native/run/worker-evidence/runtime-context/runtime-admission.json')
rz = original('native/run/worker-evidence/runtime-context/runtime-after.json')
sink = original('native/run/worker-evidence/madlad7-v2-native-diagnostics.json')
live = original('native/run/native-live-after.json')
live0 = original('native/run/native-live-before.json')
prep = original('native/preparation/preparation.json')
session = q['session_observations'][0]
require(len(q['session_observations']) == 1 and ra == sink['runtime_admission'] == live['runtime_admission'],
        'runtime:one unchanged admission')
require(ra['admission'] == 'PASS' and ra['python']['bundle_profile'] == before['bundle_profile']
        and ra['python']['bundle_manifest_sha256'] == MANIFEST and ra['python']['version_info'] == [3,11,18],
        'runtime:current direct base identity')
process = ra['actual_runtime_process']
require(process['mode'] == 'DIRECT_CORE_BASE_ISOLATED_NO_SITE'
        and process['executable'] == process['base_executable'] == before['base_executable']
        and process['isolated'] is True and process['no_site'] is True
        and process['dont_write_bytecode'] is True and process['prefix'] == process['base_prefix'],
        'runtime:actual isolated no-site base process')
require(ra['input_files'] == rz['files'] and len(rz['files']) == ra['held_input_handles'] == 1150,
        'runtime:complete held1150 before after')
require({**prep['files'], 'manifest.json': prep['manifest']} == rz['files'], 'runtime:prepared manifest and all payload files')
require(sum(x['bytes'] for x in rz['files'].values()) == 8475180034, 'runtime:whole held bytes')
require(rz['files']['model/model.bin'] == {'bytes':8312279065,'sha256':MODEL}
        and len([x for x in rz['files'] if x.startswith('site/')]) == 1140, 'runtime:model and site exact')
require(ra['imported'] == rz['imported'] and ra['imported']['versions'] ==
        {'ctranslate2':'4.9.1','numpy':'2.4.6','pyyaml':'6.0.4','sentencepiece':'0.2.3'},
        'runtime:isolated four-wheel versions unchanged')
require(all(path in rz['files'] and path.startswith('site/') for path in ra['imported']['imported_modules'].values()),
        'runtime:all111 imports belong to audited site')
require(ra['native_modules_before'] == rz['native_modules_after'] and q['native_modules_before'] == q['native_modules_after'],
        'runtime:whole native inventories unchanged')
sealed = ra['python']['sealed_runtime_files']
sealed_casefold = {name.casefold(): value for name, value in sealed.items()}
payload_casefold = {name.casefold(): value for name, value in rz['files'].items()}
require(len(sealed_casefold) == len(sealed) and len(payload_casefold) == len(rz['files']),
        'runtime:unambiguous Windows provider names')
scope_counts = Counter()
for row in ra['native_modules_before']:
    scope_counts[row['scope']] += 1
    path = PureWindowsPath(row['path'])
    if row['scope'] == 'SEALED_INSTALLED_CORE':
        rel = path.relative_to(PureWindowsPath(ra['python']['bundle_root'])).as_posix()
        require(sealed_casefold[rel.casefold()] == {k:row[k] for k in ('bytes','sha256')}, 'runtime:sealed CORE native provider')
    elif row['scope'] == 'AUDITED_TARGET_SITE':
        rel = path.relative_to(PureWindowsPath(session['persistent_payload'])).as_posix()
        require(payload_casefold[rel.casefold()] == {k:row[k] for k in ('bytes','sha256')}, 'runtime:audited site native provider')
    else:
        require(row['scope'] == 'WINDOWS_SYSTEM32' and str(path.parent).lower() == r'c:\windows\system32',
                'runtime:only actual System32 remaining images')
require(scope_counts == {'SEALED_INSTALLED_CORE':20, 'WINDOWS_SYSTEM32':30, 'AUDITED_TARGET_SITE':11},
        'runtime:all61 image scopes')
require(rz['status'] == 'PASS_INPUTS_AND_NATIVE_IDLE' and rz['session_returned'] is True
        and rz['session_error_type'] is None and rz['held_input_after_audit'] is True
        and rz['model_unloaded'] is True and rz['native_pending_before_unload'] == {'active':0,'queued':0},
        'runtime:normal complete after audit')
require(sink['forced_process_exit'] is False and sink['terminal_error_type'] is None
        and sink['normal_runtime_after_audit'] is True and sink['normal_source_after_audit'] is True
        and sink['trace'] == live['trace'] and live0['trace']['records'] == [], 'runtime:final sink and live trace')
shutdown = session['shutdown']
require(shutdown['idle_wait_limit_seconds'] == 300 and 0 <= shutdown['idle_wait_seconds'] <= 300
        and shutdown['graceful_child_exit'] is True and shutdown['exit_code_before_family_stop'] == 0
        and shutdown['forced_family_stop_required'] is False and shutdown['stdin_lease_closed'] is True
        and shutdown['owned_family_stopped'] is True and shutdown['output_readers_settled'] is True,
        'lifetime:normal300 exact completed')
settlement = session['parent_job_settlement']
require(settlement['native_pid'] == q['owned_server']['pid'] == q['stock_owned_launch']['pid'] == 2928
        and settlement['stock_owner_returncode'] == q['start_cli_exit'] == 0
        and all(settlement[k] is True for k in ('captured_member_handles_empty','exact_native_handle_signaled',
            'job_handle_closed','native_is_owned_worker','stock_family_quiescent')),
        'lifetime:same original PID handle Job and readers settled')
require(q['stock_owned_launch']['creation_time_private_job'] is True and q['stock_owned_launch']['launch_count'] == 1
        and q['endpoint_released'] is True and q['owned_family_stopped'] is True, 'lifetime:one birth-owned process')
require(session['normal_shutdown']['status'] == 'PASS_NORMAL_UNLOAD_AND_PARENT_SETTLEMENT'
        and session['normal_shutdown']['parent_job_settlement'] == settlement, 'lifetime:complete normal receipt')
for name, row in session['original_worker_evidence']['files'].items():
    require(matches(raw('native/run/worker-evidence/' + name), row), 'lifetime:original final evidence identities')
require(session['firewall_before']['status'] == session['firewall_after']['status']
        == session['firewall_cleanup']['status'] == 'PASS' and session['firewall_cleanup']['errors'] == []
        and session['firewall_before']['rules'] == session['firewall_after']['rules'], 'lifetime:firewall unchanged and removed')
require(all(x['connected'] is False for x in session['controller_egress']), 'lifetime:actual negative egress')
require(q['occupied_endpoint'] == 'REFUSED_WITH_EXISTING_OWNER_ALIVE'
        and q['same_owned_health_after_second_start'] == sink['health'] == shutdown['health'], 'lifetime:exclusive bind same owner')

# Independently recompute numerical decisions from the recorded native observations.
# This invokes no production module or native/model API.
trace = sink['trace']
rows = trace['records']
require(trace['total_records'] == trace['retained_records'] == len(rows) == 9791
        and trace['dropped_records'] == 0, 'native:complete trace')
require([x['sequence'] for x in rows] == list(range(1,len(rows)+1)), 'native:all consecutive event sequences')
canonical = [compact(x) for x in rows]
require(sum(map(len,canonical)) == trace['retained_bytes'] == 7593665, 'native:all canonical event bytes')
groups = defaultdict(list)
phases = Counter()
for row in rows:
    event = row['event']; body = event.get('backend_event', event)
    groups[event['request']].append((row,body))
    phases[body['phase']] += 1
    if body['phase'] == 'encode_returned':
        require(sha_text(body['source']) == body['source_sha256'], 'native:every encoded text hash')
    if body['phase'] == 'decode_returned':
        require(sha_text(body['text']) == body['text_sha256'], 'native:every decoded text hash')
require(set(groups) == set(range(1,94)), 'native:exact93 request groups')
geometry = json_bytes((STAGED/'frozen-request-geometry.json').read_bytes())
require(identity((STAGED/'frozen-request-geometry.json').read_bytes()) ==
        sources['carr-library/scripts/qualification/madlad7_v2/frozen-request-geometry.json'], 'native:fixed geometry bytes')
native_audit = json_bytes((AUDIT/'native-replay.json').read_bytes())
exports_audit = json_bytes((AUDIT/'export-reconstruction.json').read_bytes())
runtime_audit = json_bytes((AUDIT/'runtime-ownership.json').read_bytes())
recovery_audit = json_bytes((AUDIT/'recovery-provenance.json').read_bytes())
all_audit_units = iter(native_audit['unit_review'])
histogram = Counter(); token_count=0; unit_count=0; score_count=0; reconstructed={}
score_kwargs={'asynchronous':False,'batch_type':'examples','max_batch_size':1,'max_input_length':0,'offset':0}
outer_rows=[]
for request, expected in enumerate(geometry['all_expected_ordered_requests'],1):
    wire = expected['index']; events=groups[request]
    by_phase=defaultdict(list)
    for row,body in events: by_phase[body['phase']].append((row,body))
    begin=events[0][1]; end=events[-1][1]
    require(begin['phase']=='request_begin' and end['phase']=='request_returned'
            and begin['deadline_seconds']==570 and begin['request']==end['request']==request, 'native:request boundaries')
    req=original(f'native/run/matrix/wire/request-{wire}.json')
    resp=original(f'native/run/matrix/wire/response-{wire}.json')
    require(req=={'format':'text','q':expected['q'],'source':expected['source'],'target':expected['target']}
            and req=={k:begin[k] for k in req} and sha_text(req['q'])==begin['source_sha256']==expected['source_sha256'],
            'native:exact original request geometry')
    selections=by_phase['candidate_selection']; outputs=[]; cursor=0
    require(len(selections)==len(by_phase['translate_batch_begin'])==len(by_phase['translate_batch_returned'])
            ==end['generation_calls'], 'native:all generation cardinalities')
    for segment,(selection_row,selection) in enumerate(selections,1):
        unit_count+=1
        grow,g=by_phase['translate_batch_returned'][segment-1]
        gbrow,gb=by_phase['translate_batch_begin'][segment-1]
        require(g['segment']==gb['segment']==segment and len(g['hypotheses'])==len(g['scores'])==1
                and len(g['hypotheses'][0])==len(g['scores'][0])==4, 'native:four untouched candidates')
        require(gb['sources']==[selection['source_tokens']] and gb['kwargs']=={
            'beam_size':4,'max_decoding_length':selection['max_decoding_length'],'max_input_length':0,
            'num_hypotheses':4,'return_end_token':True,'return_scores':True}, 'native:fixed generation arguments')
        require(selection['recipe']==q['recipe']['id'] and selection['source_language']==req['source']
                and selection['target_language']==req['target'], 'native:fixed direction and recipe')
        dec=[(r,b) for r,b in by_phase['decode_returned'] if grow['sequence']<r['sequence']<selection_row['sequence']]
        score_b=[(r,b) for r,b in by_phase['score_batch_begin'] if b['segment']==segment]
        score_r=[(r,b) for r,b in by_phase['score_batch_returned'] if b['segment']==segment]
        require(len(dec)==4 and len(score_b)==len(score_r)==8 and len(selection['candidates'])==4,
                'native:all decode and scoring cardinalities')
        for index,candidate in enumerate(selection['candidates']):
            require(candidate['index']==index and candidate['hypothesis']==g['hypotheses'][0][index]
                    and candidate['native_beam_score']==g['scores'][0][index]
                    and candidate['hypothesis'][-1]=='</s>' and '</s>' not in candidate['hypothesis'][:-1]
                    and len(candidate['hypothesis'])-1<selection['max_decoding_length'], 'native:original hypothesis and EOS')
            require(candidate['text']==dec[index][1]['text']
                    and candidate['hypothesis'][:-1]==dec[index][1]['pieces'], 'native:original candidate text')
            for j,direction in enumerate(('forward','reverse')):
                at=2*index+j; rb,b=score_b[at]; rr,r=score_r[at]; score=candidate[direction]
                expected_source=selection['source_tokens'] if direction=='forward' else candidate['reverse_source_tokens']
                expected_target=candidate['hypothesis'][:-1] if direction=='forward' else selection['reverse_target_tokens']
                require(b['kwargs']==score_kwargs and b['sources']==[expected_source]
                        and b['targets']==[expected_target] and b['score_call']==r['score_call']==(segment-1)*8+at+1
                        and rb['sequence']<rr['sequence']<selection_row['sequence'], 'native:exact forward reverse scorer inputs')
                require(len(r['results'])==1 and r['results'][0]=={'tokens':score['tokens'],'log_probs':score['log_probs']}
                        and score['tokens']==expected_target+['</s>'], 'native:exact original scores and one EOS')
                probabilities=score['log_probs']
                require(len(probabilities)==len(score['tokens']) and all(type(x) in (int,float)
                        and math.isfinite(x) and x<=0 for x in probabilities), 'native:finite all per-token scores')
                require(math.fsum(probabilities)/len(probabilities)==score['mean_log_probability'],
                        'native:independent fsum normalized mean')
                token_count+=len(probabilities);score_count+=1
            require(candidate['selection_score']==.5*candidate['forward']['mean_log_probability']
                    +.5*candidate['reverse']['mean_log_probability'], 'native:equal dual selection score')
        selected=max(range(4),key=lambda i:(selection['candidates'][i]['selection_score'],-i))
        require(selection['selected_index']==selected, 'native:ranking first-index tie break')
        histogram[selected]+=1
        start=req['q'].find(selection['source'],cursor)
        require(start>=cursor and not req['q'][cursor:start].strip(), 'native:lossless source segment and literal gaps')
        outputs.extend([req['q'][cursor:start],selection['candidates'][selected]['text']]);cursor=start+len(selection['source'])
        reviewed=next(all_audit_units)
        require(reviewed['outer_index']==wire and reviewed['segment']==segment and reviewed['selected_index']==selected
                and reviewed['source']==selection['source'] and reviewed['source_sha256']==sha_text(selection['source']),
                'crossreview:all328 unit identities')
        for key,row in (('generation',grow),('selection',selection_row)):
            ref=reviewed[key];encoded=canonical[row['sequence']-1]
            require(ref['sequence']==row['sequence'] and ref['canonical_record_bytes']==len(encoded)
                    and ref['canonical_record_sha256']==hashlib.sha256(encoded).hexdigest(), 'crossreview:all656 full event refs')
    require(not req['q'][cursor:].strip(), 'native:complete source coverage')
    outputs.append(req['q'][cursor:]); rebuilt=''.join(outputs)
    require(rebuilt==end['translatedText']==resp['translatedText']==native_audit['reconstructed_outputs'][str(wire)]
            and sha_text(rebuilt)==end['derivative_sha256'], 'native:all93 exact response reconstruction')
    require(end['score_calls']==8*len(selections)==len(by_phase['score_batch_begin'])==len(by_phase['score_batch_returned']),
            'native:all request scoring counts')
    reconstructed[wire]=rebuilt
    outer=native_audit['all_outers'][request-1];binding=q['native_wire_binding']['all_bindings'][request-1]
    require(outer['outer_index']==binding['wire_index']==wire and outer['native_request']==request
            and outer['http_elapsed_seconds']==binding['http_elapsed_seconds']<=600
            and outer['native_processing_seconds']==binding['native_processing_seconds']<=570
            and outer['inference_units']==len(selections) and outer['score_calls']==8*len(selections)
            and outer['event_range']==[events[0][0]['sequence'],events[-1][0]['sequence']], 'crossreview:all93 outer records')
    outer_rows.append({k:outer[k] for k in ('outer_index','native_request','direction','source_sha256','derivative_sha256',
        'event_range','inference_units','score_calls','http_elapsed_seconds','native_processing_seconds')})
require(next(all_audit_units,None) is None and unit_count==328 and score_count==2624 and token_count==43607,
        'native:complete328 2624 43607')
require(dict(phases)==native_audit['phases'] and [histogram[x] for x in range(4)]==native_audit['selection_histogram'],
        'crossreview:complete phase and selection counters')

# Reassemble every original document part from the unchanged geometry and actual wire outputs.
remote_by_key={(x['source'],x['target'],x['document'],x['section'],x['part']):x['index']
               for x in geometry['all_expected_ordered_requests']}
sections=defaultdict(lambda: {'source':[],'derivative':[],'kind':None})
for part,reviewed in zip(geometry['all_source_parts'],exports_audit['full_part_audit'],strict=True):
    if part['section'] is None:
        require(part == {'source':part['source'],'target':part['target'],'document':1,
                    'section':None,'remote':False,'q':'\n\n'}
                and reviewed['source_sha256'] == reviewed['derivative_sha256'] == sha_text('\n\n'),
                'documents:two exact inter-document literals')
        continue
    key=(part['source'],part['target'],part['document'],part['section'],part['part'])
    target=reconstructed[remote_by_key[key]] if part['remote'] else part['q']
    require(reviewed['source_sha256']==sha_text(part['q'])==part['source_sha256']
            and reviewed['derivative_sha256']==sha_text(target) and reviewed['remote']==part['remote'],
            'documents:all464 complete source and derivative parts')
    sec=sections[key[:-1]];sec['source'].append(part['q']);sec['derivative'].append(target);sec['kind']=part['kind']
documents={};section_pairs=set()
for direction in ('en-uk','uk-en'):
    src,tgt=direction.split('-');docrows=[]
    for doc in (0,1):
        items=[(key,value) for key,value in sections.items() if key[:3]==(src,tgt,doc)]
        items.sort(key=lambda x:x[0][3]); built=[]
        for key,value in items:
            so=''.join(value['source']);out=''.join(value['derivative']);section_pairs.add((direction,so,out))
            built.append({'kind':value['kind'],'text':so,'translated':out})
        require(built==exports_audit['reconstructed_documents'][direction]['documents'][doc]['sections'],
                'documents:complete sections equal independent reconstruction')
        docrows.append({'source':''.join(x['text'] for x in built),'derivative':''.join(x['translated'] for x in built)})
    for role,key in (('original','source'),('translated','derivative')):
        text='\n\n'.join(x[key] for x in docrows)
        require(text.encode()==raw(f'native/run/matrix/{direction}/{role}.txt')
                and text==exports_audit['reconstructed_documents'][direction][key], 'documents:whole note and long exact')
    documents[direction]=[{k:{'characters':len(v),'bytes':len(v.encode()),'sha256':sha_text(v)} for k,v in x.items()} for x in docrows]
all64=original('native/run/all64-review.json')
require(len(all64['rows'])==64 and all64['linguistic_quality']=='NOT_REVIEWED', 'documents:64 formal scope')
require({(x['direction'],x['id']) for x in all64['rows']}==
        {(d,f'Q{i:03}') for d in ('en-uk','uk-en') for i in range(1,33)}, 'documents:all64 identifiers')
for row in all64['rows']:
    note_sections=exports_audit['reconstructed_documents'][row['direction']]['documents'][0]['sections']
    marker_indices=[i for i,x in enumerate(note_sections) if x['text']=='RES09-'+row['id']+'\n']
    require(len(marker_indices)==1 and note_sections[marker_indices[0]+1] ==
            {'kind':'literal','text':'```\n','translated':'```\n'}, 'documents:exact formal marker boundary')
    at=marker_indices[0]+2; formal_source=''; formal_derivative=''
    while len(formal_source)<len(row['source']):
        section=note_sections[at];formal_source+=section['text'];formal_derivative+=section['translated'];at+=1
    require(formal_source==row['source'] and formal_derivative==row['derivative']
            and sha_text(row['source'])==row['source_sha256'] and sha_text(row['derivative'])==row['derivative_sha256'],
            'documents:every64 original row bound to complete section span')
require(len(q['exports'])==len(exports_audit['exports'])==14, 'exports:complete14')
require({x['path'] for x in q['exports']} == {x['path'] for x in exports_audit['exports']}
        and len({x['path'] for x in q['exports']}) == 14, 'exports:exact unique path set')
for reviewed in exports_audit['exports']:
    emitted=next(x for x in q['exports'] if x['path']==reviewed['path'])
    name='native/run/matrix/'+reviewed['path']
    require(matches(raw(name),reviewed) and emitted['bytes']==reviewed['bytes']
            and emitted['sha256']==reviewed['sha256'] and emitted['role']==reviewed['role'], 'exports:whole14 files')

log='\n'.join(raw('native/run/owned-server.log').decode('utf-8').splitlines())
startup=[{'phase':p,'elapsed_ms':int(t)} for p,t in re.findall(r'^MADLAD7_V2_STARTUP phase=(\w+) elapsed_ms=(\d+)$',log,re.M)]
after_phases=[{'phase':p,'monotonic_ms':int(t)} for p,t in re.findall(r'^MADLAD7_V2_AFTER phase=(\w+) monotonic_ms=(\d+)$',log,re.M)]
require([x['phase'] for x in after_phases]==['native_idle','model_unload','imports_and_images','held_inputs',
    'inventory','sealed_images','report','complete'], 'timing:all8 actual after phases')
require(all(b['monotonic_ms']>=a['monotonic_ms'] for a,b in zip(after_phases,after_phases[1:])),
        'timing:monotonic phase markers')
sp={x['phase']:x['elapsed_ms'] for x in startup}
require(sp['ready']<=300000 and sp['stopped']>=sp['runtime_after_audit']>=sp['stopping'], 'timing:startup and normal completion')
intervals=[{'from':a['phase'],'to':b['phase'],'seconds':(b['monotonic_ms']-a['monotonic_ms'])/1000}
           for a,b in zip(after_phases,after_phases[1:])]

audit_refs={}
invocation=json_bytes((AUDIT/'integrity-invocation.json').read_bytes())
require(invocation['status']=='PASS' and invocation['source_before']==invocation['source_after']
        and invocation['source_contracts_or_model_or_native_invoked'] is False, 'crossreview:data-only invocation')
for name in ('recovery-provenance.json','native-replay.json','export-reconstruction.json','runtime-ownership.json'):
    b=(AUDIT/name).read_bytes();v=json_bytes(b);audit_refs[name]=identity(b)
    require(matches(b,invocation['complete_outputs'][name]), 'crossreview:full audit output identity')
    if name!='recovery-provenance.json':require(v['status']=='PASS','crossreview:full audit status')
require(recovery_audit['authority']==authority and recovery_audit['all_original_text_files']==309
        and len(recovery_audit['all_original_files'])==310, 'crossreview:complete recovery authority')
for name,row in recovery_audit['all_original_files'].items():
    require(all(refs[name][k]==row[k] for k in ('bytes','sha256')), 'crossreview:all310 recovery identities')
require(runtime_audit['actual_python']==ra['python'] and runtime_audit['actual_runtime_process']==process
        and runtime_audit['normal_shutdown']==session['normal_shutdown']
        and runtime_audit['parent_job_settlement']==settlement, 'crossreview:whole current runtime and settlement')

report={
 'schema':'resonance-madlad7-v2-current-installed-integrity-review/1',
 'status':'TECHNICAL_INTEGRITY_PASS',
 'reviewer':'runtime_completion',
 'created_utc':datetime.now(timezone.utc).isoformat(),
 'scope':'Complete current original-evidence integrity and lifecycle review, with independent data recomputation and whole cross-review of the four retained analytical outputs. This is not an independent production-code authorship review, a model rerun, a GUI/NVDA claim, linguistic acceptance or private publication.',
 'actual':authority,
 'review_execution':{'python':sys.version,'platform':sys.platform,'data_only':True,'production_source_executed':False,
   'tests_executed':False,'native_or_model_invoked':False,'new_network_downloads':False,
   'review_program':identity(Path(__file__).read_bytes())},
 'originals':{'archive':{'local_path':str(ARCHIVE),**identity(ARCHIVE.read_bytes())},
   'member_count':len(refs),'original_bytes':sum(x['bytes'] for x in refs.values()),
   'all_member_files_rehashed':True,'all_original_inventory_rows_exact':True,'raw_files_rewritten':False,
   'complete_original_refs':refs},
 'source_contracts':{'status':'PASS','current_tests':154,'classes':source_rows,'fixed_source_pins':55,
   'self_workflow_plus_pins':56,'complete_source_before_after_equal':True,'source_identities':sources,
   'historical40_and62_current_credit':0,'historical_scope':source['historical_source_gates'],
   'actual_host_python':source['python'],'originals':[refs['source/'+x] for x in
     ('source-admission.json','source-contracts.json','source-after.json')]},
 'installed_application':{'status':'PASS','profile':'QUALIFIED_FULL_SETUP55','complete_identity':before,
   'complete55_versions':versions,'full_manifest':state['manifest'],'stock_source_wheel_proof':proof,
   'original_and_current_driver_separate':True,
   'full_bundle_scope':'Exact retained full Setup manifest/profile accepted by the current strict installed checker. This local review reads its original receipts and exact version closure; it does not claim to rehash the removed Windows installation or to contain the original full Setup binary/manifest bytes.',
   'post_verify':verify,'owned_uninstall':cleanup},
 'delivered_kit':{'status':'PASS','original':refs[kit_name],'member_count':45,'all45_whole_bytes_crc_and_receipt_identities_checked':True,
   'members':kit_members,'model_payload_in_kit':False,'exact_original_archive_preserved':True},
 'owner_runtime':{'status':'PASS','actual_python':{k:v for k,v in ra['python'].items() if k!='sealed_runtime_files'},
   'actual_process':process,'held_files':1150,'held_bytes':8475180034,'site_files':1140,
   'before_preparation_and_after_file_identity_maps_equal':True,'imported_modules':111,
   'isolated_versions':ra['imported']['versions'],'full_Setup_numpy':versions['numpy'],
   'native_images':61,'native_scope_counts':dict(scope_counts),'complete_inventories_equal':True,
   'model':ra['model'],'recipe':q['recipe'],'recipe_sha256':RECIPE,
   'native_pending_before_unload':rz['native_pending_before_unload'],'model_unloaded':True,
   'complete_held_after_audit':True,'original_final_sink':refs['native/run/worker-evidence/madlad7-v2-native-diagnostics.json'],
   'original_after':refs['native/run/worker-evidence/runtime-context/runtime-after.json'],
   'original_admission':refs['native/run/worker-evidence/runtime-context/runtime-admission.json'],
   'scope_note':'The model/site files are original runtime-observed whole-file identities; the 8.475 GB payload itself is deliberately absent from the qualification archive. Before/after lists and native-provider rows were compared completely, not treated as copies of payload bytes.'},
 'normal_lifecycle':{'status':'PASS','stock_owned_launch':q['stock_owned_launch'],'shutdown':shutdown,
   'normal_after':session['normal_shutdown'],'parent_job_settlement':settlement,
   'source_after_normal':sink['normal_source_after_audit'],'runtime_after_normal':sink['normal_runtime_after_audit'],
   'forced_exit':False,'endpoint_released':q['endpoint_released'],'firewall_cleanup':session['firewall_cleanup'],
   'occupied_endpoint':q['occupied_endpoint'],'same_owner_after_rejected_second_start':True,
   'claim_limit':'The observed graceful wait was 24.891 seconds under the accepted-ready 300-second limit. It does not demonstrate that this particular run needed over 30 seconds, and it does not identify the unobserved exact subphase of the earlier failed run.'},
 'native_data':{'status':'PASS','complete_trace_records':len(rows),'canonical_record_bytes':trace['retained_bytes'],
   'zero_drops':True,'phases':dict(phases),'requests':93,'wire_records':94,'generation_calls':unit_count,
   'untouched_candidates':unit_count*4,'score_calls':score_count,'per_token_log_probabilities':token_count,
   'all_exact_normalized_means_recomputed':score_count,'all_selection_decisions_recomputed':unit_count,
   'selection_histogram':[histogram[x] for x in range(4)],
   'arithmetic':'Python math.fsum over every original per-token vector, divided by the exact token count including one EOS; equal half weights and first-index tie break. No model or tokenizer invoked.',
   'all93_responses_reconstructed_from_selected_original_strings_and_literal_whitespace':True,
   'all656_generation_selection_record_refs_rehashed':True,'all328_original_candidate_and_score_boundaries_checked':True,
   'outer_request_summary':outer_rows,'maximum_http_seconds':max(x['http_elapsed_seconds'] for x in outer_rows),
   'maximum_processing_seconds':max(x['native_processing_seconds'] for x in outer_rows),
   'maximum_units':max(x['inference_units'] for x in outer_rows),'worker_limit_seconds':570,'application_limit_seconds':600},
 'documents_and_exports':{'status':'PASS','parts':464,'remote_parts':93,'literal_parts':371,
   'sections':len(sections),'literal_sections':sum(x['kind']=='literal' for x in sections.values()),
   'formal_rows':64,'notes':2,'longs':2,'complete_reconstructed_documents':documents,
   'exports':exports_audit['exports'],'complete_export_bytes':sum(x['bytes'] for x in exports_audit['exports']),
   'linguistic_quality':'SEPARATE_REVIEW_REQUIRED'},
 'timing':{'job_started_at':job['started_at'],'job_completed_at':job['completed_at'],
   'actual_steps':job['steps'],'qualification_seconds':q['seconds'],'startup_markers':startup,
   'after_markers':after_phases,'marker_intervals':intervals,'first_after_to_complete_seconds':
     (after_phases[-1]['monotonic_ms']-after_phases[0]['monotonic_ms'])/1000,
   'stopping_to_stopped_seconds':(sp['stopped']-sp['stopping'])/1000,
   'marker_scope':'Intervals are between emitted best-effort phase boundaries, including intervening work and overhead. No finer unobserved operation duration is inferred.'},
 'memory':{'actual_after_load':ra['memory_after_load'],'actual_after_unload':rz['process_memory'],
   'global_after_unload':rz['memory_after'],'capacity_before':ra['capacity_before'],
   'process_peak_includes_capacity_probe':rz['process_peak_includes_capacity_probe'],
   'limit':'The observed peak process commit includes the explicit allocation/free capacity probe. It is not an inference-only memory peak, actual page I/O, or a guarantee for another machine.'},
 'complete_analytical_crossreview':{'status':'PASS','invocation':identity((AUDIT/'integrity-invocation.json').read_bytes()),
   'full_outputs':audit_refs,'all_four_complete_JSON_outputs_read':True,
   'native_and_document_values_recomputed_from_originals':True,'runtime_recovery_rows_compared_to_full_originals':True,
   'whole_original_journal_is_not_this_review':True},
 'historical_failures':{'relabelled':False,'run47510920427':'Historical technical FAILURE remains unchanged; its forced shutdown and missing final sink/after receipt are not replaced with this run.',
   'other_prior_source_bootstrap_and_build_failures':'Remain historical. No old receipt is relabelled as current execution.'},
 'claims_not_made':['linguistic acceptance','GUI or NVDA execution by this route','default promotion',
   'private publication','reference-only review equals original raw journal','direct local hashing of absent 8.475 GB Windows payload'],
 'check_groups':dict(checks),
}
out=BASE/'reviews/integrity-review.json';out.parent.mkdir(parents=True,exist_ok=True)
data=(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
require(len(data)<=8*1024*1024,'review:complete role below8MiB')
out.write_bytes(data)
require(out.read_bytes()==data,'review:exact local readback')
print(json.dumps({'status':report['status'],'path':str(out),**identity(data),'groups':dict(checks)},ensure_ascii=False))
