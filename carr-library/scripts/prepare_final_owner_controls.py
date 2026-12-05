"""Prepare the finite three-path owner child only after public source S is fixed.

Input counts are recomputed from the exact original Windows COLLECTION_ONLY
artifact and its authenticated run/job provenance. This script never publishes or activates a producer.
"""
from __future__ import annotations
import argparse, ast, hashlib, importlib.util, json, re, subprocess, tomllib
from pathlib import Path

CONTROL = ('.github/scripts/run_canonical_focused_cohort.py',
           '.github/scripts/canonical_product_source_binding.ps1',
           '.github/workflows/resonance-owner-install.yml')
A1 = 'a1a673d165efe63bc2c8995de2f4bc0398bb985e'
BRANCH = 'resonance/final-owner-product-20261205'
ADDED = ('tests/storage/test_incremental_media_cancellation.py',)
PREFIXES = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')
PIN_PREFIXES = PREFIXES + ('carr-library/scripts/', 'carr-library/tests/', 'carr-library/packaging/')
PIN_SUFFIXES = ('.py', '.json', '.lock', '.toml', '.in', '.c', '.h', '.rc', '.cmd', '.sql', '.txt')

TRANSFORM = r'''

def transform_final_workflow(previous):
    """Finite extension of the unchanged 23-step source/installed owner route."""
    result = once(previous, '          fetch-depth: 10\n', '          fetch-depth: 0\n')
    # The original six-minute aggregate killed still-admitted owned modules.
    # Keep every command and the driver's 600-second per-module deadline.
    result = once(result,
        '      - name: Qualify SAPI voice identity against real prepared Windows audio\n        timeout-minutes: 6\n        run: |',
        '      - name: Qualify SAPI voice identity against real prepared Windows audio\n        timeout-minutes: 20\n        run: |')
    for mode in ('source', 'installed'):
        result = once(result, focused_step(mode, CONFIG['cohort_cases'],
            CONFIG['installed_python_files'], CONFIG['production_files']),
            focused_step(mode, FINAL_CONFIG['cohort_cases'],
                FINAL_CONFIG['installed_python_files'], FINAL_CONFIG['production_files']))
        suffix = "Tee-Object 'owner-install-results/" + mode + "-contracts.txt'"
        lines = [line for line in result.splitlines(True) if suffix in line]
        assert len(lines) == 1
        line = lines[0]
        assert FINAL_CONFIG['added_contract_modules'] == ['tests/storage/test_incremental_media_cancellation.py']
        assert all(module not in line.split() for module in FINAL_CONFIG['added_contract_modules'])
        extended = once(line, ' 2>&1 | Tee-Object ',
            ' ' + ' '.join(FINAL_CONFIG['added_contract_modules']) + ' 2>&1 | Tee-Object ')
        result = once(result, line, extended)
    branch_lines = [line for line in result.splitlines(True) if line.startswith('    branches: [')]
    assert len(branch_lines) == 1 and FINAL_CONFIG['producer_branch'] == 'resonance/final-owner-product-20261205'
    old = branch_lines[0]
    assert FINAL_CONFIG['producer_branch'] not in old and old.endswith(']\n')
    result = once(result, old, old[:-2] + ", '" + FINAL_CONFIG['producer_branch'] + "']\n")
    assert [line for line in previous.splitlines() if line.startswith('      - ')] == [
        line for line in result.splitlines() if line.startswith('      - ')]
    return result


def inverse_final_workflow(current):
    result = current
    branch_lines = [line for line in result.splitlines(True) if line.startswith('    branches: [')]
    assert len(branch_lines) == 1
    old = branch_lines[0]
    suffix = ", '" + FINAL_CONFIG['producer_branch'] + "']\n"
    assert old.endswith(suffix)
    result = once(result, old, old[:-len(suffix)] + ']\n')
    for mode in ('installed', 'source'):
        suffix = "Tee-Object 'owner-install-results/" + mode + "-contracts.txt'"
        lines = [line for line in result.splitlines(True) if suffix in line]
        assert len(lines) == 1
        line = lines[0]
        extension = ' ' + ' '.join(FINAL_CONFIG['added_contract_modules']) + ' 2>&1 | Tee-Object '
        result = once(result, line, once(line, extension, ' 2>&1 | Tee-Object '))
        result = once(result, focused_step(mode, FINAL_CONFIG['cohort_cases'],
            FINAL_CONFIG['installed_python_files'], FINAL_CONFIG['production_files']),
            focused_step(mode, CONFIG['cohort_cases'], CONFIG['installed_python_files'], CONFIG['production_files']))
    result = once(result,
        '      - name: Qualify SAPI voice identity against real prepared Windows audio\n        timeout-minutes: 20\n        run: |',
        '      - name: Qualify SAPI voice identity against real prepared Windows audio\n        timeout-minutes: 6\n        run: |')
    return once(result, '          fetch-depth: 0\n', '          fetch-depth: 10\n')

'''

FINAL_PROOF = r'''
# Historical a1 is still proved above against its own source and workflow.
# The actual producer is an independently bound single control child of final S.
historical_successor_correction_delta = source_correction_delta
historical_owner_workflow = owner_actual
historical_owner_tree = actual
historical_noncontrol_digest = unchanged_digest
final_source = FINAL_CONFIG['source_commit']
assert re.fullmatch('[0-9a-f]{40}', final_source)
assert git('rev-parse', 'HEAD') == current == os.environ['GITHUB_SHA']
assert git('show', '-s', '--format=%P', 'HEAD').split() == [final_source]
assert git('rev-parse', final_source + '^{tree}') == FINAL_CONFIG['source_tree']
assert git('rev-parse', final_source + ':carr-library') == FINAL_CONFIG['product_tree']
assert git('show', '-s', '--format=%P', final_source).split() == FINAL_CONFIG['source_parents']
assert historical_current == FINAL_CONFIG['previous_owner']['commit']
assert git('rev-parse', historical_current + '^{tree}') == FINAL_CONFIG['previous_owner']['tree']
for revision in FINAL_CONFIG['reviewed_graph']:
    assert git('rev-parse', revision['commit'] + '^{tree}') == revision['tree']
    assert git('show', '-s', '--format=%P', revision['commit']).split() == revision['parents']
for donor in FINAL_CONFIG['admitted_donors']:
    assert re.fullmatch('[0-9a-f]{40}', donor)
    assert not git('merge-base', '--is-ancestor', donor, final_source)
actual, original = tree('HEAD'), tree(final_source)
assert len(actual) == len(original) == FINAL_CONFIG['source_file_count']
assert set(actual) == set(original)
assert {path for path in actual if actual[path] != original[path]} == set(CONTROL_PATHS)
source_correction_delta = {name: {'before': historical_owner_tree.get(name), 'after': original.get(name)}
    for name in sorted(set(historical_owner_tree) | set(original))
    if historical_owner_tree.get(name) != original.get(name)}
assert source_correction_delta == FINAL_CONFIG['source_correction_delta']
unchanged = [[path, actual[path]] for path in sorted(actual) if path not in CONTROL_PATHS]
assert unchanged == [[path, original[path]] for path in sorted(original) if path not in CONTROL_PATHS]
unchanged_digest = hashlib.sha256(json.dumps(unchanged, ensure_ascii=True,
    separators=(',', ':')).encode('ascii')).hexdigest()
assert unchanged_digest == FINAL_CONFIG['noncontrol_source_map_sha256']
observed = FINAL_CONFIG['windows_collection']
assert observed['status'] == 'COLLECTION_ONLY' and observed['platform'] == 'win32'
assert observed['implementation'] == 'cpython' and observed['python_version'][:2] == [3, 11]
assert git('rev-parse', observed['source_commit'] + '^{tree}') == observed['source_tree']
assert not git('merge-base', '--is-ancestor', observed['source_commit'], final_source)
assert all(original['carr-library/' + path] == expected
           for path, expected in observed['source_module_blobs'].items())
# Revalidate the retained raw artifact, exact record populations, authenticated
# provenance and source totals. A free-form summary cannot supply admission.
import importlib.util
validator_pin = FINAL_CONFIG['collection_validator']
assert validator_pin['path'] == 'carr-library/scripts/final_source_collection_binding.py'
validator_path = root / validator_pin['path']
assert blob(source_bytes(validator_path)) == validator_pin['blob'] == original[validator_pin['path']]
validator_spec = importlib.util.spec_from_file_location('_bound_final_collection', validator_path)
validator = importlib.util.module_from_spec(validator_spec)
validator_spec.loader.exec_module(validator)
validated_collection = validator.bind_source_inventory(root, final_source,
    root / observed['source_receipts']['report']['path'],
    root / observed['source_receipts']['provenance']['path'])
assert validated_collection['windows_collection'] == observed
assert {k:v for k,v in validated_collection.items() if k != 'windows_collection'} == FINAL_CONFIG['collection_summary']
owner_original = subprocess.check_output(['git', 'show', final_source + ':' + WORKFLOW_PATH], cwd=root).decode('utf-8')
owner_actual = source_bytes(root / WORKFLOW_PATH).decode('utf-8')
assert owner_actual == transform_final_workflow(owner_original)
assert inverse_final_workflow(owner_actual) == owner_original
assert sum(line.startswith('      - ') for line in owner_actual.splitlines()) == 23
assert len(owner_actual.encode('utf-8')) < 500000

'''


def once(raw, old, new):
    assert raw.count(old) == 1, (old[:120], raw.count(old))
    return raw.replace(old, new)


def git(root, *args):
    return subprocess.check_output(['git', *args], cwd=root).decode('utf-8').strip()


def source_tree(root, ref):
    result = {}
    for line in subprocess.check_output(['git', 'ls-tree', '-r', '-z', ref], cwd=root).split(b'\0'):
        if line:
            info, path = line.split(b'\t', 1); mode, kind, blob = info.decode().split()
            assert mode == '100644' and kind == 'blob'
            result[path.decode()] = blob
    return result


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def replace_assignment(raw, name, value):
    replacement = name + ' = ' + repr(value)
    raw, n = re.subn(r'^' + re.escape(name) + r' = .*$', lambda m:replacement, raw, flags=re.M)
    assert n == 1, name
    return raw


def prepare(root, source, report_path, provenance_path, donors):
    assert re.fullmatch('[0-9a-f]{40}', source)
    assert git(root, 'rev-parse', 'HEAD') == source, 'Use a worktree on the exact public S.'
    assert not git(root, 'status', '--porcelain', '--untracked-files=no')
    tree = source_tree(root, source); prior = source_tree(root, A1)
    assert all(tree[p] == prior[p] for p in CONTROL[:2]), 'Inherited binder and focused code must exactly equal a1.'
    validator_path = 'carr-library/scripts/final_source_collection_binding.py'
    validator = load(root / validator_path, '_final_collection_binding')
    counts = validator.bind_source_inventory(root, source, report_path, provenance_path)
    original_binder = (root / CONTROL[1]).read_text()
    prefix = original_binder.split("$binding = @'\n", 1)[1].split('project = pathlib.Path.cwd()', 1)[0]
    env = {}; exec(compile(prefix, '<historical-control-recipes>', 'exec'), env)
    focused_path = root / CONTROL[0]; focused = load(focused_path, '_focused_for_rebinding')
    assert focused.PRODUCT == env['SUCCESSOR']['source_commit']
    observed = counts['windows_collection']
    assert observed['status'] == 'COLLECTION_ONLY' and observed['platform'] == 'win32'
    assert observed['implementation'] == 'cpython' and observed['python_version'][:2] == [3, 11]
    assert observed['source_tree'] == git(root, 'rev-parse', observed['source_commit'] + '^{tree}')
    assert not git(root, 'merge-base', '--is-ancestor', observed['source_commit'], source)
    for path, value in observed['source_module_blobs'].items():
        assert tree['carr-library/' + path] == value, path
    assert set(counts['focused_module_counts']) == set(focused.MODULES)
    assert set(counts['focused_known_counts']) == set(focused.KNOWN_COUNTS)
    assert counts['focused_total'] == sum(counts['focused_module_counts'].values())
    production = {p:b for p,b in tree.items() if p.startswith(PREFIXES)}
    pins = {p:b for p,b in tree.items() if p in CONTROL or p in ('carr-library/pyproject.toml','carr-library/MANIFEST.in') or p.startswith(PIN_PREFIXES) and p.endswith(PIN_SUFFIXES)}
    wheel = load(root/'carr-library/packaging/source_wheel.py', '_final_source_wheel_inventory')
    package = tomllib.loads((root/'carr-library/pyproject.toml').read_text())
    payload, runtime = wheel._inventory(package, wheel._tree(root, source))
    installed_python = set()
    for name, relative in [('carr_library','src/carr_library'),('bootstrap','bootstrap')]:
        package_root = root/'carr-library'/relative
        for declared in package['tool']['setuptools']['packages']:
            if declared == name or declared.startswith(name + '.'):
                installed_python.update(p.relative_to(root).as_posix() for p in package_root.joinpath(*declared.split('.')[1:]).glob('*.py'))
    noncontrol = [[p,tree[p]] for p in sorted(tree) if p not in CONTROL]
    refs = list(dict.fromkeys([source, observed['source_commit'], *donors]))
    configuration = {'source_commit':source,'source_tree':git(root,'rev-parse',source+'^{tree}'),
        'product_tree':git(root,'rev-parse',source+':carr-library'),
        'source_parents':git(root,'show','-s','--format=%P',source).split(),
        'previous_owner':{'commit':A1,'tree':git(root,'rev-parse',A1+'^{tree}')},
        'reviewed_graph':[{'commit':r,'tree':git(root,'rev-parse',r+'^{tree}'),'parents':git(root,'show','-s','--format=%P',r).split()} for r in refs],
        'admitted_donors':list(donors),
        'source_correction_delta':{p:{'before':prior.get(p),'after':tree.get(p)} for p in sorted(set(tree)|set(prior)) if tree.get(p)!=prior.get(p)},
        'source_file_count':len(tree),'noncontrol_source_map_sha256':hashlib.sha256(json.dumps(noncontrol,ensure_ascii=True,separators=(',',':')).encode('ascii')).hexdigest(),
        'production_files':len(production),'production_python_files':sum(p.endswith('.py') for p in production),
        'installed_python_files':len(installed_python),'wheel_payload_files':len(payload),'wheel_runtime_files':len(runtime),
        'source_pin_count':len(pins),'cohort_cases':counts['focused_total'],
        'producer_branch':BRANCH,'added_contract_modules':list(ADDED),'windows_collection':observed,
        'aggregate_timeout_correction':{'step':'Qualify SAPI voice identity against real prepared Windows audio',
            'before_minutes':6,'after_minutes':20,'source_run':47508211384,'source_job':145637243114,
            'selectors_and_options':'UNCHANGED','owned_module_deadline_seconds':600,'worker_count':2},
        'collection_validator':{'path':validator_path,'blob':tree[validator_path]},
        'collection_summary':{k:v for k,v in counts.items() if k != 'windows_collection'}}
    assert counts['bulk_installed_python_files'] == len(installed_python)
    for donor in donors:assert not git(root,'merge-base','--is-ancestor',donor,source)
    env['FINAL_CONFIG']=configuration;exec(compile(TRANSFORM,'<final-workflow-recipe>','exec'),env)
    original_workflow=(root/CONTROL[2]).read_text(); workflow=env['transform_final_workflow'](original_workflow)
    assert env['inverse_final_workflow'](workflow)==original_workflow
    binder=original_binder
    declaration='FINAL_CONFIG = json.loads('+repr(json.dumps(configuration,ensure_ascii=True,separators=(',',':')))+')\n'
    binder=once(binder,'\n"""Finite insertion/inverse recipe', '\n'+declaration+'\n"""Finite insertion/inverse recipe')
    binder=once(binder,'project = pathlib.Path.cwd()',TRANSFORM+'project = pathlib.Path.cwd()')
    binder=once(binder,"current = os.environ['GITHUB_SHA']\n", "current = os.environ['GITHUB_SHA']\nhistorical_current = '"+A1+"'\n")
    binder=once(binder,"assert git('rev-parse', 'HEAD^') == successor", "assert git('rev-parse', historical_current + '^') == successor")
    binder=once(binder,"assert git('show', '-s', '--format=%P', 'HEAD').split() == [successor]", "assert git('show', '-s', '--format=%P', historical_current).split() == [successor]")
    binder=once(binder,"actual, original = tree('HEAD'), tree(successor)","actual, original = tree(historical_current), tree(successor)")
    binder=once(binder,"owner_actual = source_bytes(root / WORKFLOW_PATH).decode('utf-8')", "owner_actual = subprocess.check_output(['git', 'show', historical_current + ':' + WORKFLOW_PATH], cwd=root).decode('utf-8')")
    binder=once(binder,"prefixes = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')",FINAL_PROOF+"prefixes = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')")
    # Only current, post-history inventory assertions and receipt fields use S.
    head,tail=binder.split("prefixes = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')",1)
    for key in ('production_files','production_python_files','installed_python_files','source_pin_count','cohort_cases'):
        tail=tail.replace("CONFIG['"+key+"']", "FINAL_CONFIG['"+key+"']")
    tail=tail.replace("'composed_parent': successor, 'composed_tree': SUCCESSOR['source_tree']", "'composed_parent': final_source, 'composed_tree': FINAL_CONFIG['source_tree']")
    tail=tail.replace("'source_parents': SUCCESSOR['source_parents'], 'product_tree': SUCCESSOR['product_tree']", "'source_parents': FINAL_CONFIG['source_parents'], 'product_tree': FINAL_CONFIG['product_tree']")
    tail=tail.replace("'current_source_chain': SUCCESSOR['source_chain']", "'current_source_chain': FINAL_CONFIG['reviewed_graph']")
    tail=tail.replace("'retained_owner_steps': 23, 'added_contract_modules': CONFIG['added_contract_modules']", "'retained_owner_steps': 23, 'added_contract_modules': CONFIG['added_contract_modules'] + FINAL_CONFIG['added_contract_modules']")
    tail=tail.replace("'historical_execution': 'NOT_TRANSFERRED'", "'historical_current_owner': FINAL_CONFIG['previous_owner'],\n    'historical_successor_correction_delta': historical_successor_correction_delta,\n    'historical_noncontrol_source_map_sha256': historical_noncontrol_digest,\n    'windows_collection': FINAL_CONFIG['windows_collection'],\n    'final_workflow_inverse': 'EXACT',\n    'historical_execution': 'NOT_TRANSFERRED'")
    binder=head+"prefixes = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')"+tail
    source_focused=focused_path.read_text();new=source_focused
    values={'PRODUCT':source,'PRODUCT_TREE':configuration['source_tree'],
        'MODULES':{p:tree['carr-library/'+p] for p in focused.MODULES},
        'KNOWN_COUNTS':counts['focused_known_counts'],
        'EXPECTED_PRODUCTION_FILES':len(production),'EXPECTED_PRODUCTION_PYTHON_FILES':configuration['production_python_files'],
        'EXPECTED_INSTALLED_PYTHON_FILES':len(installed_python),'EXPECTED_COHORT_CASES':counts['focused_total'],
        'RETAINED_AUDIO_NODE_SHA256':counts['seven_audio']['node_sha256'],
        'FINAL_REGRESSION_NODE_SHA256':counts['final_regression']['node_sha256']}
    for key,value in values.items():new=replace_assignment(new,key,value)
    new=once(new,"assert actual_proof['payload_files'] == 561", "assert actual_proof['payload_files'] == "+str(len(payload)))
    new=once(new,"assert actual_proof['required_runtime_files'] == EXPECTED_INSTALLED_PYTHON_FILES", "assert actual_proof['required_runtime_files'] == "+str(len(runtime)))
    for old,value in [('1006',counts['seven_audio']['count']),('124',counts['final_regression']['count'])]:
        if old=='1006':
            new=once(new,'assert len(retained_audio_nodes) == '+old,'assert len(retained_audio_nodes) == '+str(value))
            new=once(new,"report['retained_audio_cases'] = "+old,"report['retained_audio_cases'] = "+str(value))
        else:
            new=once(new,'assert len(final_nodes) == '+old,'assert len(final_nodes) == '+str(value))
            new=once(new,"report['final_regression_cases'] = "+old,"report['final_regression_cases'] = "+str(value))
    compile(new,CONTROL[0],'exec')
    embedded=binder.split("$binding = @'\n",1)[1].rsplit("\n'@",1)[0];compile(embedded,CONTROL[1]+'::python','exec')
    for path,raw in ((CONTROL[0],new),(CONTROL[1],binder),(CONTROL[2],workflow)):(root/path).write_text(raw)
    assert set(git(root,'diff','--name-only').splitlines())==set(CONTROL)
    return configuration


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--source',required=True);p.add_argument('--report',type=Path,required=True);p.add_argument('--provenance',type=Path,required=True);p.add_argument('--donors',type=Path,required=True);p.add_argument('--receipt',type=Path,required=True);a=p.parse_args()
    value=prepare(a.root.resolve(),a.source,a.report,a.provenance,json.loads(a.donors.read_text()))
    a.receipt.write_text(json.dumps(value,ensure_ascii=True,indent=2)+'\n')
    print(json.dumps({k:value[k] for k in ('source_commit','source_tree','source_parents','source_file_count','production_files','source_pin_count','cohort_cases')}))

if __name__=='__main__':main()
