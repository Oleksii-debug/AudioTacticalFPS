"""Offline structural controls, never actual installed qualification evidence."""
from __future__ import annotations
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path('/tmp/resonance-fullsetup-root-764ac38')
FIX = Path('/tmp/resonance-fullsetup-fix-764ac38/work')
ORIGINAL = Path('/tmp/resonance-completion18-764ac38/original48/source')
OUTPUT = Path('/tmp/resonance-helper-consumer-controls-764ac38')
SUBJECT = ROOT / 'installed_owner_artifact.py'
EXPECTED_SUBJECT = ('dc425f074e2464ae39052fd379eef575619d5b4f', 78136,
                    'd6b709e2d5ce5b7398a85015a4673ffd4bbef586af0f246175b09e7a132119b4')


def identity(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def source_identity(raw):
    return {'blob': hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest(),
            **identity(raw)}


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2)+'\n').encode('ascii')


def main():
    started = time.monotonic()
    raw = SUBJECT.read_bytes()
    before = source_identity(raw)
    assert (before['blob'], before['bytes'], before['sha256']) == EXPECTED_SUBJECT
    spec = importlib.util.spec_from_file_location('_offline_source_core_consumer', SUBJECT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    inputs = {str(SUBJECT): before}
    def read(path):
        raw = path.read_bytes()
        inputs[str(path)] = source_identity(raw)
        return raw
    binding = json.loads(read(ROOT/'caller-helper-binding.json'))
    cases = json.loads(read(ROOT/'fresh-cases.json'))
    assert len(cases) == 10 and sum(x[3] for x in cases) == 154
    assert tuple(tuple(x) for x in cases) == module.FRESH_CASES
    assert module.FRESH_CONTRACT_COUNT == 154
    assert binding['helper_fixed_pins'] == module.FIXED_SOURCE_BLOBS
    old_admission = json.loads(read(ORIGINAL/'source-admission.json'))
    old46 = json.loads(read(ORIGINAL/'source46.json'))
    sources = {}
    reused_metadata, current_metadata = 0, 0
    for path, expected in binding['helper_fixed_pins'].items():
        old = old_admission['sources'].get(path)
        if old is not None and old['blob'] == expected:
            sources[path] = copy.deepcopy(old)
            reused_metadata += 1
        else:
            sources[path] = source_identity(read(FIX/path))
            assert sources[path]['blob'] == expected
            current_metadata += 1
    caller = source_identity(read(Path(binding['caller']['local_path'])))
    assert caller == {key: binding['caller'][key] for key in ('blob', 'bytes', 'sha256')}
    sources[module.WORKFLOW] = caller
    # Deliberately nonactual commit/tree placeholders. No API or execution authority
    # is manufactured; only these two pure consumers are called in this program.
    authority = {'fixture_only': True, 'actual': {'qualifier': '0'*40, 'tree': '1'*40},
                 'producer': {'workflow_blob': caller['blob']}}
    original_raw = {}
    for label in ('source40', 'source62', 'diagnostic-semantic'):
        name = label+'-original.json'
        original_raw['source/'+name] = read(ORIGINAL/name)
        sources['carr-library/scripts/qualification/madlad7_v2/acceptance/'+label+'.json'] = source_identity(original_raw['source/'+name])
    assert len(sources) == 56
    historical = []
    for label, run, job, commit, count in (
        ('source40', 47428182980, 145374104680, '3544871d40ee187c59c2582c854717d9894d2acb', 40),
        ('source62', 47434144247, 145394850934, '6ad11fbe943766044959add6443220902250f748', 62),
    ):
        historical.append({'label':label, 'run':run, 'job':job, 'commit':commit, 'tests':count,
            'original':sources['carr-library/scripts/qualification/madlad7_v2/acceptance/'+label+'.json'],
            'used_for_current_qualification':False})
    sbom_raw = read(FIX/'carr-library/packaging/windows-semantic-sbom.cdx.json')
    assert source_identity(sbom_raw)['blob'] == 'a48f8fc90f7b2a42cac79c7ac88b9f59a7a91415'
    versions = {x['name']:x['version'] for x in json.loads(sbom_raw)['components']}
    assert len(versions) == 55 and versions['numpy'] == '2.3.5'
    assert versions == module.FULL_SETUP_DEPENDENCIES
    results = []
    with tempfile.TemporaryDirectory(prefix='explicit-synthetic-consumer-fixture-', dir=OUTPUT) as temporary:
        evidence = Path(temporary)
        files, receipts = {}, {}
        for name, content in original_raw.items():
            path = evidence/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
            files[name] = identity(content)
            receipts[name] = json.loads(content)
        module_results = []
        for name, path, class_name, count in cases:
            outcome = dict(status='PASS', tests=count, failures=0, errors=0, skipped=0,
                           expected_failures=0, unexpected_successes=0)
            receipts['source/source-contracts-'+name+'.json'] = copy.deepcopy(outcome)
            logs = {}
            for stream in ('stdout','stderr'):
                # These are explicitly labelled finite bytes, never imitation CI logs.
                content = ('SYNTHETIC OFFLINE CONSUMER FIXTURE '+name+' '+stream+'\n').encode('ascii')
                log_path='source/source-contracts-'+name+'.'+stream+'.log'
                (evidence/log_path).write_bytes(content)
                files[log_path] = identity(content)
                logs[stream] = identity(content)
            module_results.append({'module':name, 'path':path, 'class_name':class_name,
                'expected_tests':count, 'returncode':0, 'status':'PASS', 'error_type':None,
                'report':copy.deepcopy(outcome), 'logs':logs})
        admission = dict(schema='resonance-madlad7-v2-installed-owner-source-admission/2',
            status='PASS', qualification_commit=authority['actual']['qualifier'],
            application_commit=module.APP, application_tree=module.TREE,
            qualification_basis='FRESH_COMPLETE_CURRENT_SOURCE_CONTRACTS',
            historical_contracts=102, reused_current_contracts=0, fresh_contracts=154,
            source_worktree_unchanged=True, sources=copy.deepcopy(sources),
            historical_gates=copy.deepcopy(historical), fixture_only=True)
        fresh = dict(schema='resonance-madlad7-v2-installed-owner-source-contracts/1',
            status='PASS', tests=154, expected_tests=154,
            qualification_commit=authority['actual']['qualifier'],
            application_commit=module.APP, application_tree=module.TREE,
            source_before=copy.deepcopy(sources), source_after=copy.deepcopy(sources),
            error_type=None, source_worktree_unchanged=True,
            historical_source_gates='RETAINED_ONLY_NOT_CURRENT_SOURCE_AUTHORITY',
            results=module_results, fixture_only=True)
        after = dict(schema='resonance-madlad7-v2-installed-owner-source-after/2',status='PASS',
            source_before=copy.deepcopy(sources),source_after=copy.deepcopy(sources),
            checkouts={'qualification':copy.deepcopy(authority['actual']),
                       'application':{'commit':module.APP,'tree':module.TREE}},
            historical_gate_receipts_reexecuted=False,current_source_basis='source-contracts.json',
            model_or_output_repair=False,fixture_only=True)
        after['checkouts']['qualification']={'commit':authority['actual']['qualifier'],'tree':authority['actual']['tree']}
        receipts['source/source-admission.json']=admission
        receipts['source/source-contracts.json']=fresh
        receipts['source/source-after.json']=after
        installed = dict(bundle_profile='QUALIFIED_FULL_SETUP55',core_versions=copy.deepcopy(versions),
            manifest_sha256='57bb7b758f45604091d0b84617da96ae2fbed9f69dd86e0c94f2e2d01d9a0e0d',
            commit=module.APP,tree=module.TREE,
            wheel_sha256='24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46',
            installed_python_files=475,installed_wheel_members=563,wheel_archive_members=564,
            fixture_only=True)
        state = dict(schema='resonance-current-setup-installed-owner-core/1',status='READY',
            application_commit=module.APP,application_tree=module.TREE,
            owner_qualification_commit=authority['actual']['qualifier'],
            driver_scope='PROCESS_LAUNCH_AND_CLEANUP_ONLY_NOT_CURRENT_APP',
            installed_identity=installed,fixture_only=True)
        receipts['core/current/current-core-state.json']=state
        for name,phase in (('prepare','Prepare'),('verify','Verify'),('cleanup','Cleanup')):
            receipts['core/current/'+name+'-result.json']=dict(schema=state['schema'],phase=phase,
                status='PASS',error_type=None,current_app=module.APP,result={},fixture_only=True)
        receipts['core/current/verify-result.json']['result']=dict(status='PASS',phase='Verify',
            source_before_after_equal=True,current={'installed_identity':copy.deepcopy(installed)})
        receipts['core/current/cleanup-result.json']['result']=dict(status='PASS',phase='Cleanup',
            current_program_files_absent=True,registration_absent=True,source_data_model_payload_deleted=False)
        original = {'authority':authority,'files':files,'receipts':receipts}
        def check(label, kind, mutate=None, expected=None):
            value=copy.deepcopy(original);undo=None
            try:
                if mutate is not None:undo=mutate(value)
                if kind=='source':
                    module.source_receipts(value['authority'],value['files'],value['receipts'],evidence,deadline=time.monotonic()+30)
                else:
                    module.core_receipts(value['authority'],value['receipts'])
            except Exception as error:
                outcome={'name':label,'function':kind+'_receipts','expected':'REFUSED' if expected else 'ACCEPTED',
                         'observed':'REFUSED','exception':type(error).__name__,'message':str(error),
                         'pass':expected is not None and expected in str(error)}
            else:
                outcome={'name':label,'function':kind+'_receipts','expected':'REFUSED' if expected else 'ACCEPTED',
                         'observed':'ACCEPTED','pass':expected is None}
            finally:
                if callable(undo):undo()
            results.append(outcome)
        def fresh_row(v):return v['receipts']['source/source-contracts.json']
        def admission_row(v):return v['receipts']['source/source-admission.json']
        def after_row(v):return v['receipts']['source/source-after.json']
        def identity_rows(v):
            return (v['receipts']['core/current/current-core-state.json']['installed_identity'],
                    v['receipts']['core/current/verify-result.json']['result']['current']['installed_identity'])
        check('ten current suites and exact genuine historical originals','source')
        check('exact fullSetup55 current identity and settled cleanup','core')
        check('stale genuine source46 aggregate cannot replace fresh154','source',
              lambda v:v['receipts'].__setitem__('source/source-contracts.json',copy.deepcopy(old46)),
              'fresh source result is incomplete')
        def stale_subject(v):
            path='carr-library/scripts/qualification/madlad7_v2/madlad7_owner_runtime.py'
            for m in (admission_row(v)['sources'],fresh_row(v)['source_before'],fresh_row(v)['source_after'],
                      after_row(v)['source_before'],after_row(v)['source_after']):
                m[path]=copy.deepcopy(old_admission['sources'][path])
        check('coherently resealed stale subject source pin','source',stale_subject,'source pin differs')
        check('historical102 credited as current','source',lambda v:admission_row(v).__setitem__('reused_current_contracts',102),
              'source admission differs')
        check('historical gate marked current','source',lambda v:admission_row(v)['historical_gates'][0].__setitem__('used_for_current_qualification',True),
              'must not supply current qualification credit')
        check('historical run identity replaced','source',lambda v:admission_row(v)['historical_gates'][0].__setitem__('run',1),
              'must not supply current qualification credit')
        check('missing current suite','source',lambda v:fresh_row(v)['results'].pop(),
              'module inventory is missing')
        def reorder(v):
            items=fresh_row(v)['results'];items[0],items[1]=items[1],items[0]
        check('reordered current suites','source',reorder,'module failed or changed identity')
        check('duplicated suite instead of profile controls','source',lambda v:fresh_row(v)['results'].__setitem__(-1,copy.deepcopy(fresh_row(v)['results'][0])),
              'module failed or changed identity')
        check('current suite names another test path','source',lambda v:fresh_row(v)['results'][0].__setitem__('path',cases[1][1]),
              'executed another test source')
        for field in ('failures','errors','skipped','expected_failures','unexpected_successes'):
            check('nonzero module '+field,'source',lambda v,field=field:fresh_row(v)['results'][-1]['report'].__setitem__(field,1),
                  'zero-skip source result differs')
            check('nonzero independent child '+field,'source',lambda v,field=field:v['receipts']['source/source-contracts-bundle_profiles.json'].__setitem__(field,1),
                  'zero-skip source result differs')
        check('boolean child returncode','source',lambda v:fresh_row(v)['results'][0].__setitem__('returncode',False),
              'module failed or changed identity')
        check('nonzero child returncode','source',lambda v:fresh_row(v)['results'][0].__setitem__('returncode',1),
              'module failed or changed identity')
        check('altered whole stderr identity','source',lambda v:v['files']['source/source-contracts-worker.stderr.log'].__setitem__('sha256','0'*64),
              'original fresh contract log differs')
        check('altered whole stdout byte count','source',lambda v:fresh_row(v)['results'][0]['logs']['stdout'].__setitem__('bytes',0),
              'original fresh contract log differs')
        check('fresh before-after mismatch','source',lambda v:fresh_row(v)['source_after'][module.WORKFLOW].__setitem__('sha256','0'*64),
              'fresh source result is incomplete')
        check('final source after mismatch','source',lambda v:after_row(v)['source_after'][module.WORKFLOW].__setitem__('sha256','0'*64),
              'current source after-audit differs')
        check('old148 count without new6 controls','source',lambda v:fresh_row(v).update(tests=148,expected_tests=148),
              'fresh source result is incomplete')
        check('fresh aggregate foreign qualifier','source',lambda v:fresh_row(v).__setitem__('qualification_commit','2'*40),
              'fresh source result is incomplete')
        def altered_history(v):
            p=evidence/'source/source40-original.json';old=p.read_bytes();p.write_bytes(old+b' ')
            return lambda:p.write_bytes(old)
        check('actual historical original byte tampering','source',altered_history,'retained file size changed')
        def identity_change(field,value):
            def mutate(v):
                for item in identity_rows(v):item[field]=copy.deepcopy(value)
            return mutate
        check('CORE18 label cannot stand in for full Setup','core',identity_change('bundle_profile','PREPARED_CORE18'),
              'exact55 installed dependencies are required')
        wrong=copy.deepcopy(versions);wrong['numpy']='2.4.6'
        check('wrong NumPy version despite coherent before-after','core',identity_change('core_versions',wrong),
              'exact55 installed dependencies are required')
        wrong=copy.deepcopy(versions);wrong.pop('numpy')
        check('missing full-profile dependency','core',identity_change('core_versions',wrong),
              'exact55 installed dependencies are required')
        check('foreign full Setup manifest','core',identity_change('manifest_sha256','0'*64),
              'exact55 installed dependencies are required')
        check('foreign application wheel','core',identity_change('wheel_sha256','0'*64),
              'exact55 installed dependencies are required')
        check('foreign application tree','core',identity_change('tree','2'*40),
              'exact55 installed dependencies are required')
        check('verify identity differs from original state','core',lambda v:v['receipts']['core/current/verify-result.json']['result']['current']['installed_identity'].__setitem__('fixture_only',False),
              'owned uninstall is incomplete')
        check('cleanup registration remains','core',lambda v:v['receipts']['core/current/cleanup-result.json']['result'].__setitem__('registration_absent',False),
              'owned uninstall is incomplete')
        check('cleanup claims model payload deletion','core',lambda v:v['receipts']['core/current/cleanup-result.json']['result'].__setitem__('source_data_model_payload_deleted',True),
              'owned uninstall is incomplete')
    for path,expected in inputs.items():
        assert source_identity(Path(path).read_bytes())==expected, 'An input source or genuine original changed.'
    report={'schema':'resonance-offline-source154-consumer-controls/1',
        'status':'PASS' if all(x['pass'] for x in results) else 'FAIL',
        'scope':'Explicit synthetic aggregate/current-identity fixtures only; genuine historical40/62/diagnostic raw originals and measured source identities. No actual installed acceptance, native/model call, API request, workflow, ref, or mandatory test-count change.',
        'python':sys.version,'subject':before,'inputs':inputs,
        'fixture':{'qualifier':'0'*40,'tree':'1'*40,'never_actual_authority':True,
                   'current_suite_count':10,'current_contract_count':154,'source_rows':56,
                   'genuine_unchanged_metadata_rows':reused_metadata,'fresh_local_source_rows':current_metadata,
                   'full_profile_versions_source':'a48f8fc90f7b2a42cac79c7ac88b9f59a7a91415'},
        'positive_controls':sum(x['expected']=='ACCEPTED' for x in results),
        'negative_controls':sum(x['expected']=='REFUSED' for x in results),
        'results':results,'input_bytes_unchanged':True,'seconds':time.monotonic()-started,
        'mandatory_windows154':'SEPARATE_NOT_EXECUTED_BY_THIS_PROGRAM',
        'fixture_harness_initial_attempt':{'status':'INTERRUPTED_BY_HARNESS_BUG',
            'error_type':'TypeError','message':"'dict' object is not callable",
            'cause':'A list.pop mutation returned its removed dictionary and the harness mistook it for a cleanup callback.',
            'correction':'Only callable mutation return values are invoked as cleanup callbacks; no helper/source/gate changed.',
            'original_script':source_identity((OUTPUT/'consumer_controls_attempt1.py').read_bytes())}}
    report_path=OUTPUT/'consumer-controls-report.json';report_path.write_bytes(encoded(report))
    print(json.dumps({'status':report['status'],'positive':report['positive_controls'],
        'negative':report['negative_controls'],'report':str(report_path),'identity':source_identity(report_path.read_bytes())},sort_keys=True))
    for row in results:
        if not row['pass']:print(json.dumps(row,sort_keys=True))
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
