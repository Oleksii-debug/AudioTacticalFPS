from pathlib import Path, PurePosixPath
import ast, base64, hashlib, json, re, stat, zipfile

ROOT = Path('/tmp/resonance-completion25-764ac38')
ORIGINAL = ROOT / 'originals'
APP = '016373a0dbb7270d5f2da8ba45112a91b4d784fa'
APP_TREE = 'a3f2de3c828f153484be9fb28efb37d6c1051203'
HEAD = '1219121569a63db6ded6cef8d45a8ae95dc2383a'
TREE = 'b2431403848c4d13834400bce541cd1f7725d6c0'
WORKFLOW = 'e976487536f4d4f47e0e1011c59279af3bdde95d'

def identity(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
            'git_blob_computed': hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()}

def data(name):
    return json.loads((ORIGINAL / name).read_bytes())

def api(name):
    return json.loads((ROOT / 'terminal-api' / (name + '.json')).read_bytes())

run, jobs, artifacts, commit, workflow = [api(n) for n in ('run', 'jobs', 'artifact', 'commit', 'workflow')]
assert run['id'] == 47521320880 and run['run_attempt'] == 1
assert run['status'] == 'completed' and run['conclusion'] == 'success' and run['head_sha'] == HEAD
assert jobs['total_count'] == len(jobs['jobs']) == 1
job = jobs['jobs'][0]
assert job['id'] == 145678115744 and job['run_id'] == run['id'] and job['head_sha'] == HEAD
assert job['status'] == 'completed' and job['conclusion'] == 'success'
steps = {row['number']: row for row in job['steps']}
assert all(row['status'] == 'completed' and row['conclusion'] == 'success' for row in steps.values())
assert artifacts['total_count'] == len(artifacts['artifacts']) == 1
artifact = artifacts['artifacts'][0]
assert artifact['id'] == 15937271388 and artifact['size_in_bytes'] == 40868593
assert artifact['name'] == 'madlad7-v2-installed-owner-evidence-47521320880'
assert artifact['digest'] == 'sha256:3ce2864ff35b326ee7c5c99116f702c07fa07122f257c1756de07323a13223bb'
assert artifact['expired'] is False and artifact['workflow_run']['head_sha'] == HEAD
assert commit['sha'] == HEAD and commit['commit']['tree']['sha'] == TREE
assert workflow['sha'] == WORKFLOW and workflow['encoding'] == 'base64'
workflow_base64 = workflow['content'].replace('\r\n', '').replace('\n', '')
workflow_raw = base64.b64decode(workflow_base64, validate=True)
assert base64.b64encode(workflow_raw).decode('ascii') == workflow_base64
assert identity(workflow_raw)['git_blob_computed'] == WORKFLOW

archive_raw = (ROOT / 'native475213.zip').read_bytes()
archive = identity(archive_raw)
assert archive['bytes'] == artifact['size_in_bytes'] and 'sha256:' + archive['sha256'] == artifact['digest']
members = json.loads((ROOT / 'original-members.json').read_bytes())
member_map = {row['path']: row for row in members}
assert len(members) == len(member_map) == 310
inventory = data('evidence-inventory.json')
assert inventory['schema'] == 'resonance-madlad7-v2-installed-owner-evidence-inventory/1'
assert inventory['complete_original_bytes'] is True and inventory['model_payload_included'] is False
assert inventory['count'] == len(inventory['files']) == 309 and inventory['bytes'] == 60083636
assert set(inventory['files']) | {'evidence-inventory.json'} == set(member_map)
with zipfile.ZipFile(ROOT / 'native475213.zip') as z:
    infos = z.infolist()
    assert len(infos) == 310 and sum(row.file_size for row in infos) == 60133231
    assert z.testzip() is None and len({row.filename.casefold() for row in infos}) == len(infos)
    for row in infos:
        name = row.filename
        path = PurePosixPath(name)
        assert name == path.as_posix() and not path.is_absolute() and '\\' not in name and ':' not in name
        assert all(part not in ('', '.', '..') for part in path.parts)
        assert not row.is_dir() and not row.flag_bits & 1 and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG)
        raw = z.read(row)
        assert raw == (ORIGINAL / name).read_bytes()
        observed = identity(raw)
        assert observed['bytes'] == member_map[name]['bytes'] and observed['sha256'] == member_map[name]['sha256']
        assert observed['git_blob_computed'] == member_map[name]['git_blob']
        assert f'{row.CRC:08x}' == member_map[name]['crc32']
        if name in inventory['files']:
            assert {k: observed[k] for k in ('bytes', 'sha256')} == inventory['files'][name]

admission, source, after = [data('source/' + name) for name in ('source-admission.json', 'source-contracts.json', 'source-after.json')]
assert admission['schema'] == 'resonance-madlad7-v2-installed-owner-source-admission/2'
assert source['schema'] == 'resonance-madlad7-v2-installed-owner-source-contracts/1'
assert after['schema'] == 'resonance-madlad7-v2-installed-owner-source-after/2'
assert admission['status'] == source['status'] == after['status'] == 'PASS'
assert admission['qualification_basis'] == 'FRESH_COMPLETE_CURRENT_SOURCE_CONTRACTS'
assert admission['fresh_contracts'] == source['tests'] == source['expected_tests'] == 154
assert admission['historical_contracts'] == 102 and admission['reused_current_contracts'] == 0
assert all(row['used_for_current_qualification'] is False for row in admission['historical_gates'])
assert source['historical_source_gates'] == 'RETAINED_ONLY_NOT_CURRENT_SOURCE_AUTHORITY'
assert admission['sources'] == source['source_before'] == source['source_after'] == after['source_before'] == after['source_after']
sources = admission['sources']
assert len(sources) == 56
helper_path = Path('/tmp/resonance-workflow-transport-764ac38/staged/installed_owner_artifact.py')
helper_raw = helper_path.read_bytes()
assert identity(helper_raw)['git_blob_computed'] == 'b19dde8b4611126449350df3c661abc5a5f941cd'
helper_ast = ast.parse(helper_raw)
fixed = ast.literal_eval(next(n.value for n in helper_ast.body if isinstance(n, ast.Assign)
    and any(isinstance(t, ast.Name) and t.id == 'FIXED_SOURCE_BLOBS' for t in n.targets)))
authorities = {'carr-library/scripts/qualification/madlad7_v2/acceptance/' + label + '.json':
    'source/' + label + '-original.json' for label in ('source40', 'source62', 'diagnostic-semantic')}
workflow_path = '.github/workflows/resonance-madlad7-v2-installed-owner.yml'
assert set(sources) == set(fixed) | set(authorities) | {workflow_path}
assert all(sources[path]['blob'] == blob for path, blob in fixed.items())
assert sources[workflow_path]['blob'] == WORKFLOW
for path, original in authorities.items():
    observed = identity((ORIGINAL / original).read_bytes())
    assert sources[path] == {'blob': observed['git_blob_computed'], 'bytes': observed['bytes'], 'sha256': observed['sha256']}
for obj in (admission, source):
    assert obj['application_commit'] == APP and obj['application_tree'] == APP_TREE
    assert obj['qualification_commit'] == HEAD and obj['source_worktree_unchanged'] is True
assert after['checkouts']['application'] == {'commit': APP, 'tree': APP_TREE}
assert after['checkouts']['qualification'] == {'commit': HEAD, 'tree': TREE}
assert after['historical_gate_receipts_reexecuted'] is False and after['model_or_output_repair'] is False
assert after['current_source_basis'] == 'source-contracts.json'
expected = [('worker',18), ('runtime',22), ('setup',31), ('probe',8), ('builder',23),
    ('session',15), ('witness',7), ('controller',10), ('exports',14), ('bundle_profiles',6)]
assert [(row['module'], row['report']['tests']) for row in source['results']] == expected
children = []
for result, (name, count) in zip(source['results'], expected):
    child = data('source/source-contracts-' + name + '.json')
    assert child == result['report'] and result['returncode'] == 0 and result['status'] == 'PASS'
    assert child['status'] == 'PASS' and child['tests'] == count and result['expected_tests'] == count
    assert all(child[key] == 0 for key in ('errors','failures','skipped','expected_failures','unexpected_successes'))
    logs = {}
    for stream in ('stdout','stderr'):
        raw = (ORIGINAL / ('source/source-contracts-' + name + '.' + stream + '.log')).read_bytes()
        observed = identity(raw)
        assert {k: observed[k] for k in ('bytes','sha256')} == result['logs'][stream]
        logs[stream] = observed
    children.append({'module': name, 'tests': count, 'report': child, 'logs': logs})

installed = data('core/current/installed-before.json')
assert installed == data('core/current/installed-after.json')
assert installed['bundle_profile'] == 'QUALIFIED_FULL_SETUP55' and len(installed['core_versions']) == 55
assert installed['commit'] == APP and installed['tree'] == APP_TREE and installed['qualification_commit'] == HEAD
assert installed['manifest_sha256'] == '57bb7b758f45604091d0b84617da96ae2fbed9f69dd86e0c94f2e2d01d9a0e0d'
assert installed['wheel_sha256'] == '24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46'
assert installed['installed_python_files'] == 475
driver = data('core/current/driver-before.json')
phases = {}
for phase in ('prepare','verify','cleanup'):
    assert data('core/current/driver-after-' + phase + '.json') == driver
    phases[phase] = data('core/current/' + phase + '-result.json')

native = data('native/qualification.json')
assert native['status'] == 'PASS' and native['application_commit'] == APP and native['application_tree'] == APP_TREE
assert native['qualification_commit'] == HEAD and native['translation_posts'] == 93 and native['quality_rows'] == 64
assert native['export_payloads'] == 12 and native['provenance_manifests'] == 2
assert native['source_before'] == native['source_after'] and native['installed_before'] == native['installed_after']
assert native['kit_before'] == native['kit_after'] and native['acquisition_inputs_before'] == native['acquisition_inputs_after']
assert native['start_cli_exit'] == 0 and native['owned_family_stopped'] is True and native['endpoint_released'] is True
assert native['complete_model_after_audit'] is True and native['complete_source_after_audit'] is True
assert native['startup_model_copy_bytes'] == 0 and native['linguistic_quality'] == 'NOT_REVIEWED'
assert native['default_promotion'] == 'NOT_QUALIFIED' and native['gui_or_nvda'] == 'NOT_RUN_BY_THIS_ROUTE'
runtime_after = data('native/run/worker-evidence/runtime-context/runtime-after.json')
sink = data('native/run/worker-evidence/madlad7-v2-native-diagnostics.json')
assert runtime_after['status'] == 'PASS_INPUTS_AND_NATIVE_IDLE'
assert runtime_after['held_input_after_audit'] is True and runtime_after['model_unloaded'] is True
assert runtime_after['session_returned'] is True and runtime_after['session_error_type'] is None
assert sink['normal_runtime_after_audit'] is True and sink['normal_source_after_audit'] is True
assert sink['forced_process_exit'] is False and sink['terminal_error_type'] is None
kit = ORIGINAL / 'delivered-kit/Resonance-MADLAD7-V2-Owner-Kit.zip'
with zipfile.ZipFile(kit) as z:
    assert len(z.infolist()) == 45 and z.testzip() is None
    kit_members = {row.filename: identity(z.read(row)) for row in z.infolist()}
raw_log = (ROOT / 'job.log').read_bytes()
assert identity(raw_log)['sha256'] == '82076a9c5a6a4232b03233540fe151ae11d18a60a2bc08d9d9df38a3b5434898'

report = {'schema': 'resonance-native-original-byte-and-receipt-audit/1',
    'status': 'PASS_ORIGINAL_BYTE_ADMISSION_NO_LINGUISTIC_ACCEPTANCE',
    'run': run['id'], 'job': job['id'], 'attempt': run['run_attempt'], 'actual_conclusion': 'success',
    'head': HEAD, 'tree': TREE, 'workflow': WORKFLOW, 'all_terminal_steps': list(steps.values()),
    'archive': archive, 'all_original_members': members, 'member_count': len(members),
    'member_bytes': sum(row['bytes'] for row in members), 'inventory': identity((ORIGINAL / 'evidence-inventory.json').read_bytes()),
    'all_crc_paths_inventory_and_extracted_bytes_equal': True, 'source_count': len(sources), 'source_before_after': sources,
    'fresh_contracts': 154, 'historical_current_credit': 0, 'complete_children': children,
    'installed_before_after': installed, 'original_driver_before_after': driver, 'current_core_phases': phases,
    'native_observed_status': native['status'], 'native_report': identity((ORIGINAL / 'native/qualification.json').read_bytes()),
    'normal_runtime_after': identity((ORIGINAL / 'native/run/worker-evidence/runtime-context/runtime-after.json').read_bytes()),
    'normal_settled_diagnostics': identity((ORIGINAL / 'native/run/worker-evidence/madlad7-v2-native-diagnostics.json').read_bytes()),
    'kit': identity(kit.read_bytes()), 'kit_members': kit_members, 'full_terminal_log': identity(raw_log),
    'scope': {'model_or_native_or_source_test_execution': False, 'success_materializer_invoked': False,
        'semantic_review': 'SEPARATE_INDEPENDENT_REVIEW', 'acceptance_or_publication': False,
        'computed_git_ids_are_not_claimed_created': True}}
out = ROOT / 'original-recovery-audit.json'
out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'report': str(out), **identity(out.read_bytes()), 'original_members': len(members),
    'fresh_contracts': 154, 'source_count': len(sources), 'native_status': native['status']}))
