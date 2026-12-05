from pathlib import Path, PurePosixPath
import hashlib, json, re, stat, zipfile

ROOT = Path('/tmp/resonance-completion21-764ac38')
ORIGINAL = ROOT / 'originals'
APP = '016373a0dbb7270d5f2da8ba45112a91b4d784fa'
APP_TREE = 'a3f2de3c828f153484be9fb28efb37d6c1051203'
HEAD = 'b4739fdcd8dbf9311ecd45de8bcb4427ca7f024a'
TREE = '0554e42807b432125185ab337a46adf94eb4a3ca'
WORKFLOW = 'e41abd2c20d8c6dc46bb76bfad9b575fa715dadb'

def identity(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
            'git_blob_computed': hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()}

def data(path):
    return json.loads((ORIGINAL / path).read_bytes())

def path_ok(name):
    p = PurePosixPath(name)
    assert name and not name.startswith('/') and '\\' not in name and ':' not in name
    assert name == p.as_posix() and all(x not in ('', '.', '..') for x in p.parts)

run = json.loads((ROOT / 'run.json').read_bytes())
jobs = json.loads((ROOT / 'jobs.json').read_bytes())
artifacts = json.loads((ROOT / 'artifacts.json').read_bytes())
commit = json.loads((ROOT / 'commit.json').read_bytes())
assert run['id'] == 47510920427 and run['run_attempt'] == 1
assert run['status'] == 'completed' and run['conclusion'] == 'failure' and run['head_sha'] == HEAD
assert jobs['total_count'] == 1 and len(jobs['jobs']) == 1
job = jobs['jobs'][0]
assert job['id'] == 145645757421 and job['run_id'] == run['id']
assert job['status'] == 'completed' and job['conclusion'] == 'failure' and job['head_sha'] == HEAD
steps = {x['number']: x for x in job['steps']}
assert steps[15]['conclusion'] == 'failure'
for n in (4, 10, 11, 12, 13, 14, 16, 17, 18, 19, 20):
    assert steps[n]['conclusion'] == 'success', (n, steps[n])
assert artifacts['total_count'] == 1 and len(artifacts['artifacts']) == 1
artifact = artifacts['artifacts'][0]
assert artifact['id'] == 15931274040 and artifact['size_in_bytes'] == 39703957
assert artifact['name'] == 'madlad7-v2-installed-owner-evidence-47510920427'
assert artifact['digest'] == 'sha256:bec12be648e5fb99ca0838acd6e16e80ac39caf236dfac707a4a4d59ab191bbb'
assert artifact['expired'] is False and artifact['workflow_run']['head_sha'] == HEAD
assert commit['sha'] == HEAD and commit['commit']['tree']['sha'] == TREE

archive_bytes = (ROOT / 'native475109.zip').read_bytes()
archive_identity = identity(archive_bytes)
assert archive_identity['bytes'] == artifact['size_in_bytes']
assert 'sha256:' + archive_identity['sha256'] == artifact['digest']
rows = json.loads((ROOT / 'original-members.json').read_bytes())
row_map = {x['path']: x for x in rows}
assert len(rows) == len(row_map) == 309
inventory = data('evidence-inventory.json')
assert inventory['schema'] == 'resonance-madlad7-v2-installed-owner-evidence-inventory/1'
assert inventory['complete_original_bytes'] is True and inventory['model_payload_included'] is False
assert inventory['count'] == len(inventory['files']) == 308
assert inventory['bytes'] == 51191780
assert set(inventory['files']) | {'evidence-inventory.json'} == set(row_map)
with zipfile.ZipFile(ROOT / 'native475109.zip') as z:
    infos = z.infolist()
    assert len(infos) == 309 and z.testzip() is None
    assert len({x.filename for x in infos}) == len({x.filename.casefold() for x in infos}) == 309
    assert sum(x.file_size for x in infos) == 51241185
    for info in infos:
        name = info.filename
        path_ok(name)
        mode = info.external_attr >> 16
        assert not info.is_dir() and not info.flag_bits & 1
        assert not stat.S_ISLNK(mode) and stat.S_IFMT(mode) in (0, stat.S_IFREG)
        assert info.file_size <= inventory['maximum_member_bytes']
        raw = z.read(info)
        assert raw == (ORIGINAL / name).read_bytes()
        ident = identity(raw)
        old = row_map[name]
        assert ident['bytes'] == old['bytes'] and ident['sha256'] == old['sha256']
        assert ident['git_blob_computed'] == old['git_blob']
        assert f'{info.CRC:08x}' == old['crc32']
        if name in inventory['files']:
            assert {k:ident[k] for k in ('bytes','sha256')} == inventory['files'][name]

admission = data('source/source-admission.json')
source = data('source/source-contracts.json')
after = data('source/source-after.json')
assert admission['schema'] == 'resonance-madlad7-v2-installed-owner-source-admission/2'
assert source['schema'] == 'resonance-madlad7-v2-installed-owner-source-contracts/1'
assert after['schema'] == 'resonance-madlad7-v2-installed-owner-source-after/2'
assert admission['status'] == source['status'] == after['status'] == 'PASS'
assert admission['qualification_basis'] == 'FRESH_COMPLETE_CURRENT_SOURCE_CONTRACTS'
assert admission['fresh_contracts'] == source['tests'] == source['expected_tests'] == 154
assert admission['historical_contracts'] == 102 and admission['reused_current_contracts'] == 0
assert all(x['used_for_current_qualification'] is False for x in admission['historical_gates'])
assert source['historical_source_gates'] == 'RETAINED_ONLY_NOT_CURRENT_SOURCE_AUTHORITY'
assert source['source_before'] == source['source_after'] == admission['sources']
assert after['source_before'] == after['source_after'] == source['source_before']
assert len(source['source_before']) == 56
assert source['source_before']['.github/workflows/resonance-madlad7-v2-installed-owner.yml']['blob'] == WORKFLOW
for obj in (admission, source):
    assert obj['application_commit'] == APP and obj['application_tree'] == APP_TREE
    assert obj['qualification_commit'] == HEAD and obj['source_worktree_unchanged'] is True
assert after['checkouts']['application'] == {'commit': APP, 'tree': APP_TREE}
assert after['checkouts']['qualification'] == {'commit': HEAD, 'tree': TREE}
assert after['historical_gate_receipts_reexecuted'] is False and after['model_or_output_repair'] is False
assert after['current_source_basis'] == 'source-contracts.json'
expected = [('worker',18),('runtime',22),('setup',31),('probe',8),('builder',23),('session',15),('witness',7),('controller',10),('exports',14),('bundle_profiles',6)]
assert [(x['module'], x['report']['tests']) for x in source['results']] == expected
children = []
for result, (name, count) in zip(source['results'], expected):
    child = data('source/source-contracts-' + name + '.json')
    assert child == result['report'] and result['returncode'] == 0 and result['status'] == 'PASS'
    assert child['status'] == 'PASS' and child['tests'] == count and result['expected_tests'] == count
    for key in ('errors','failures','skipped','expected_failures','unexpected_successes'):
        assert child[key] == 0
    logs = {}
    for stream in ('stdout','stderr'):
        raw = (ORIGINAL / ('source/source-contracts-' + name + '.' + stream + '.log')).read_bytes()
        ident = identity(raw)
        assert {k:ident[k] for k in ('bytes','sha256')} == result['logs'][stream]
        logs[stream] = ident
    children.append({'module':name,'tests':count,'report':child,'logs':logs})

before = data('core/current/installed-before.json')
installed_after = data('core/current/installed-after.json')
assert before == installed_after
assert before['bundle_profile'] == 'QUALIFIED_FULL_SETUP55' and len(before['core_versions']) == 55
assert before['commit'] == APP and before['tree'] == APP_TREE and before['qualification_commit'] == HEAD
assert before['manifest_sha256'] == '57bb7b758f45604091d0b84617da96ae2fbed9f69dd86e0c94f2e2d01d9a0e0d'
assert before['wheel_sha256'] == '24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46'
assert before['installed_python_files'] == 475
phases = {}
for phase in ('prepare','verify','cleanup'):
    obj = data('core/current/' + phase + '-result.json')
    assert obj['status'] == 'PASS' and obj['error_type'] is None
    phases[phase] = obj
cleanup = phases['cleanup']['result']
assert cleanup['actual_uninstall'] is True and cleanup['current_program_files_absent'] is True
assert cleanup['registration_absent'] is True and cleanup['source_data_model_payload_deleted'] is False
driver = data('core/current/driver-before.json')
for suffix in ('prepare','verify','cleanup'):
    assert data('core/current/driver-after-' + suffix + '.json') == driver
assert driver['commit'] == '6556e370c7b179161148c03ee74c375ccdf99be5'

kit = data('kit-build.json')
assert kit['status'] == 'KIT_READY_FOR_INSTALLED_QUALIFICATION'
assert kit['source_before'] == kit['source_after'] and kit['original_inputs_unchanged'] is True
assert kit['model_payload_included'] is False and kit['qualification_commit'] == HEAD
assert kit['archive']['member_count'] == len(kit['archive']['members']) == 45
kit_path = ORIGINAL / 'delivered-kit/Resonance-MADLAD7-V2-Owner-Kit.zip'
kit_id = identity(kit_path.read_bytes())
assert {k:kit_id[k] for k in ('bytes','sha256')} == {k:kit['archive'][k] for k in ('bytes','sha256')}
with zipfile.ZipFile(kit_path) as z:
    assert len(z.infolist()) == 45 and z.testzip() is None
    assert set(z.namelist()) == set(kit['archive']['members'])
    assert len({x.casefold() for x in z.namelist()}) == 45
    for info in z.infolist():
        path_ok(info.filename)
        assert not info.is_dir() and not info.flag_bits & 1
        raw = z.read(info)
        assert {k:identity(raw)[k] for k in ('bytes','sha256')} == kit['archive']['members'][info.filename]

native = data('native/qualification.json')
assert native['status'] == 'FAIL' and native['start_cli_exit'] == 1
assert native['error'] == 'AssertionError: The delivered Start CLI did not complete its actual owned lifetime.'
assert native['translation_posts'] == 93 and native['quality_rows'] == 64
assert native['export_payloads'] == 12 and native['provenance_manifests'] == 2
assert native['application_commit'] == APP and native['qualification_commit'] == HEAD
sink = ORIGINAL / 'native/run/worker-evidence/madlad7-v2-native-diagnostics.json'
assert sink.read_bytes() == b''
context_files = sorted(x.relative_to(ORIGINAL).as_posix() for x in (ORIGINAL / 'native/run/worker-evidence/runtime-context').rglob('*') if x.is_file())
assert context_files == ['native/run/worker-evidence/runtime-context/capacity-before.json','native/run/worker-evidence/runtime-context/runtime-admission.json']
optional = data('native/run/optional-native-diagnostics.json')
assert optional['status'] == 'NOT_COMPLETED' and optional['complete'] is False
firewall = data('native/run/firewall-2-Cleanup-stdout.log')
assert firewall['status'] == 'PASS' and firewall['errors'] == []
raw_log = (ROOT / 'job.log').read_bytes()
raw_identity = identity(raw_log)
assert raw_identity['bytes'] == 2400880 and raw_identity['sha256'] == '12be0f09d039a1f6f2c64d45f408bb3d11b7ffee7e177ccf824c9bf6afd286cb'
assert b'2026-12-05T12:07:59.9996809Z' in raw_log
assert b'The delivered Start CLI did not complete its actual owned lifetime.' in raw_log

report = {
  'schema':'resonance-madlad7-v2-failed-native-original-recovery-audit/1',
  'status':'PASS_ORIGINAL_BYTE_PRESERVATION_CHECKS',
  'actual_run_conclusion':'failure','native_qualification_status':'FAIL','acceptance':'NOT_GRANTED',
  'repository':'Oleksii-debug/AudioTacticalFPS','run':47510920427,'job':145645757421,'attempt':1,
  'head':HEAD,'tree':TREE,'workflow_blob':WORKFLOW,'artifact':artifact,'archive':archive_identity,
  'original_members':309,'original_bytes':51241185,'inventory_members':308,'inventory_bytes':51191780,
  'whole_zip_crc_path_and_local_bytes':'PASS','all_inventory_member_sizes_sha256':'PASS',
  'terminal_job_steps':job['steps'],'complete_terminal_job_log':raw_identity,
  'fresh_source_contracts':{'total':154,'reused_current_contracts':0,'historical_retained_only':102,
      'source_rows':56,'before_after_all_equal':True,'children':children},
  'current_installed_identity':before,'current_installed_before_after_equal':True,
  'historical_driver_before_after_all_phases_equal':True,'current_core_phases':phases,
  'delivered_kit':{'identity':kit_id,'members':45,'all_crc_sha_and_receipt_equal':True,'model_payload_included':False},
  'native_failure':{'error':native['error'],'start_cli_exit':1,'translation_posts_reported':93,'quality_rows_reported':64,
      'export_payloads_reported':12,'provenance_manifests_reported':2,'empty_original_sink':identity(b''),
      'retained_runtime_context_files':context_files,'optional_diagnostics':optional,'firewall_cleanup':firewall,
      'lifetime_cause_analysis':'SEPARATE_ROOT_RUNTIME_REVIEW','linguistic_review':'SEPARATE_NOT_ACCEPTANCE'},
  'scope':{'new_source_or_native_execution':False,'model_rerun':False,'success_materializer_used':False,
      'original_bytes_modified':False,'failure_relabelled_as_success':False,'repo_refs_changed':False},
  'original_file_rows':rows,
}
(ROOT / 'original-recovery-audit.json').write_bytes((json.dumps(report,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
print(json.dumps({'status':report['status'],'original_members':309,'fresh_tests':154,'actual_native':'FAIL','audit':identity((ROOT/'original-recovery-audit.json').read_bytes())}))
