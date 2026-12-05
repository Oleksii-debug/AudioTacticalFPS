"""Bind an original Windows collection artifact to unchanged final source inputs.

This verifies collection only. It never grants execution or installation PASS.
The owner control child must call bind_source_inventory after source totals and
both original collection/provenance receipts have been committed in source S.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess
import stat
import tomllib
from zipfile import ZipFile

LIMIT = 16 * 1024 * 1024
A1 = 'a1a673d165efe63bc2c8995de2f4bc0398bb985e'
FOCUSED = '.github/scripts/run_canonical_focused_cohort.py'
BULK = 'carr-library/scripts/installed_bulk_qualification.py'
TOOLS = ('.github/scripts/collect_final_source_inventory.py',
         '.github/workflows/resonance-source-inventory.yml', FOCUSED, BULK,
         'carr-library/scripts/ci_check.py', 'carr-library/pyproject.toml')
PRODUCTION = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')
CONFIG_NAMES = {'pyproject.toml', 'pytest.ini', '.pytest.ini', 'tox.ini', 'setup.cfg', 'conftest.py'}
COUNT_NAMES = {'EXPECTED_PYTHON_FILES', 'EXPECTED_CASES', 'EXPECTED_TOTAL'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(value):
    return json.dumps(value, ensure_ascii=True, separators=(',', ':')).encode('ascii')


def digest_nodes(nodes):
    return hashlib.sha256(encoded(sorted(nodes))).hexdigest()


def git(root, *args):
    result = subprocess.run(['git', *args], cwd=root, check=True, capture_output=True, timeout=60)
    require(len(result.stdout) <= 64 * 1024 * 1024, 'Oversized Git identity response.')
    return result.stdout


def text_git(root, *args):
    return git(root, *args).decode('utf-8').strip()


def tree(root, commit):
    require(type(commit) is str and re.fullmatch('[0-9a-f]{40}', commit), 'Exact source commit required.')
    rows = {}
    for row in git(root, 'ls-tree', '-r', '-z', commit).split(b'\0'):
        if row:
            header, name = row.split(b'\t', 1)
            mode, kind, value = header.decode('ascii').split()
            require(mode == '100644' and kind == 'blob', 'Ordinary source blobs required.')
            name = name.decode('utf-8')
            require(name not in rows, 'Duplicate source path.')
            rows[name] = value
    return rows


def source_blob(root, rows, path):
    require(path in rows, 'Missing source input: ' + path)
    raw = git(root, 'cat-file', 'blob', rows[path])
    require(len(raw) <= LIMIT, 'Oversized source input: ' + path)
    return raw


def value(node):
    if isinstance(node, ast.Call) and len(node.args) == 1 and not node.keywords:
        if isinstance(node.func, ast.Name) and node.func.id == 'frozenset':
            return frozenset(value(node.args[0]))
        if isinstance(node.func, ast.Name) and node.func.id == 'tuple':
            return tuple(value(node.args[0]))
        if (isinstance(node.func, ast.Attribute) and node.func.attr == 'loads'
                and isinstance(node.func.value, ast.Name) and node.func.value.id == 'json'):
            return json.loads(ast.literal_eval(node.args[0]))
    return ast.literal_eval(node)


def constants(raw, names):
    result = {}
    for node in ast.parse(raw).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            key = node.targets[0].id
            if key in names:
                require(key not in result, 'Repeated source constant: ' + key)
                result[key] = value(node.value)
    require(set(result) == set(names), 'Missing exact source constants.')
    return result


def without_counts(raw):
    module = ast.parse(raw)
    removed = []
    body = []
    for node in module.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id in COUNT_NAMES):
            removed.append(node.targets[0].id)
        else:
            body.append(node)
    require(set(removed) == COUNT_NAMES and len(removed) == 3, 'Exact bulk count metadata required.')
    module.body = body
    return ast.dump(module, include_attributes=False)


def matches(node, selector):
    return node == selector or node.startswith(selector + '::') or node.startswith(selector + '[')


def json_bytes(raw):
    require(len(raw) <= LIMIT, 'Oversized collection receipt.')
    def pairs(items):
        result = {}
        for key, item in items:
            require(key not in result, 'Duplicate collection receipt field.')
            result[key] = item
        return result
    def nonfinite(value):
        raise ValueError('Nonfinite collection receipt value: ' + value)
    def finite_float(value):
        number = float(value)
        require(math.isfinite(number), 'Nonfinite collection receipt value: ' + value)
        return number
    return raw, json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite, parse_float=finite_float)


def read_json(path):
    with Path(path).open('rb') as stream:
        return json_bytes(stream.read(LIMIT + 1))


def read_report(path):
    path = Path(path)
    if path.suffix != '.zip':
        raw, value = read_json(path)
        return raw, value, None
    with path.open('rb') as stream:
        archive_raw = stream.read(LIMIT + 1)
    require(len(archive_raw) <= LIMIT, 'Oversized original collection artifact.')
    expected = {'final-source-inventory.json'}
    expected.update('focused-' + str(i).zfill(3) + '-' + kind + '.json'
                    for i in range(69) for kind in ('plan', 'collection'))
    expected.update('bulk-' + worker + '-' + kind + '.json'
                    for worker in ('A', 'B') for kind in ('plan', 'collection'))
    with ZipFile(io.BytesIO(archive_raw)) as archive:
        infos = archive.infolist()
        require(len(infos) == len(expected) == 143 and {info.filename for info in infos} == expected,
                'The original complete 143-member collection artifact is required.')
        require(all(info.orig_filename == info.filename and not info.is_dir() and not info.flag_bits & 1
                    and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                    and 0 <= info.file_size <= LIMIT for info in infos)
                and sum(info.file_size for info in infos) <= 64 * 1024 * 1024,
                'Invalid or oversized collection archive member inventory.')
        raw = archive.read('final-source-inventory.json')
    raw, value = json_bytes(raw)
    return raw, value, {'sha256':hashlib.sha256(archive_raw).hexdigest(),
                        'bytes':len(archive_raw), 'member':'final-source-inventory.json', 'members':143}


def observe_report(root, source, report_path, provenance_path):
    """Derive values from actual node records; source count metadata may still be old."""
    root = Path(root).resolve(strict=True)
    raw, report, archive = read_report(report_path)
    provenance_raw, provenance = read_json(provenance_path)
    require(report.get('schema') == 'resonance.final-source-collection/1'
            and report.get('status') == 'COLLECTION_ONLY' and report.get('mode') == 'source'
            and report.get('errors') == [] and report.get('execution_qualified') is False
            and report.get('model_execution') == report.get('installed_acceptance') == 'NOT_RUN',
            'Only an unambiguous original collection-only receipt is admissible.')
    require(report.get('sys_platform') == 'win32' and report.get('implementation') == 'cpython'
            and report.get('pointer_bits') == 64 and type(report.get('python_version')) is list
            and len(report['python_version']) == 3 and all(type(n) is int for n in report['python_version'])
            and report['python_version'][:2] == [3, 11], 'Native Windows x64 CPython 3.11 required.')
    require(report.get('workers') == 2 and report.get('child_deadline_seconds') == 600
            and report.get('child_log_limit_bytes') == LIMIT, 'Original collection ownership bounds changed.')
    observed = report.get('source_commit'); old = tree(root, observed); final = tree(root, source)
    require(report.get('source_tree') == text_git(root, 'rev-parse', observed + '^{tree}')
            and report.get('source') == {'commit': observed, 'tree': report['source_tree'],
                'product_tree': text_git(root, 'rev-parse', observed + ':carr-library')},
            'The observed source graph differs from Git.')
    require(not git(root, 'merge-base', '--is-ancestor', observed, source), 'Final source must retain observed R.')
    require(provenance.get('schema') == 'resonance.windows-source-collection-provenance/1'
            and provenance.get('repository') == 'Oleksii-debug/AudioTacticalFPS'
            and provenance.get('workflow_path') == '.github/workflows/resonance-source-inventory.yml'
            and provenance.get('head_sha') == observed and provenance.get('conclusion') == 'success'
            and provenance.get('job_conclusion') == 'success', 'Exact successful GitHub run/job provenance required.')
    for key in ('run_id', 'run_attempt', 'job_id', 'artifact_id'):
        require(type(provenance.get(key)) is int and provenance[key] > 0, 'Missing positive provenance ' + key)
    require(provenance.get('artifact_name') == 'resonance-source-collection-' + observed + '-' + str(provenance['run_attempt'])
            and provenance.get('raw_file_sha256') == hashlib.sha256(raw).hexdigest()
            and provenance.get('raw_file_bytes') == len(raw), 'Original artifact identity differs from retained bytes.')
    if archive is not None:
        require(provenance.get('artifact_sha256') == archive['sha256']
                and provenance.get('artifact_bytes') == archive['bytes'],
                'Original ZIP artifact bytes differ from authenticated provenance.')
    focused_raw = source_blob(root, old, FOCUSED)
    require(old[FOCUSED] == final[FOCUSED] == tree(root, A1)[FOCUSED], 'The reviewed historical focused controller changed.')
    focus = constants(focused_raw, {'MODULES', 'KNOWN_COUNTS', 'SEVEN_MODULES',
        'FINAL_REGRESSION_MODULES', 'EXPECTED_SKIPS', 'DRIVER_BLOB'})
    modules = list(focus['MODULES']); known = list(focus['KNOWN_COUNTS'])
    require(len(modules) == len(set(modules)) == 69 and len(known) == 36
            and set(known) <= set(modules) and len(focus['SEVEN_MODULES']) == 7
            and len(focus['FINAL_REGRESSION_MODULES']) == 4 and len(focus['EXPECTED_SKIPS']) == 6,
            'The exact focused selection changed.')
    require(old['carr-library/scripts/ci_check.py'] == focus['DRIVER_BLOB'], 'Original owned test driver changed.')
    bulk_raw = source_blob(root, old, BULK)
    bulk_names = {'BASE_SELECTORS', 'CONTENTS_SUITES', 'FINAL_ADDITIONAL_SUITES', 'WORKER_B',
                  'ORIGINAL_OPTIONS', 'EXPANDED_SELECTION_SHA256', 'FINAL_SELECTION_SHA256'} | COUNT_NAMES
    bulk = constants(bulk_raw, bulk_names)
    original = [*bulk['BASE_SELECTORS'], *bulk['CONTENTS_SUITES']]
    require(len(original) == 242 and len(set(original)) == 240
            and hashlib.sha256(('\n'.join(original) + '\n').encode()).hexdigest()
                == bulk['EXPANDED_SELECTION_SHA256'] == 'a240c779d4db3f3b6d6c66090d94f25338f181a17e0ee5b40214819c2de2073d'
            and bulk['FINAL_ADDITIONAL_SUITES'] == ('tests/storage/test_incremental_media_cancellation.py',),
            'The entire historical bulk prefix and one finite extension are required.')
    selectors = [*original, *bulk['FINAL_ADDITIONAL_SUITES']]
    require(hashlib.sha256(('\n'.join(selectors) + '\n').encode()).hexdigest()
            == bulk['FINAL_SELECTION_SHA256'] == 'b6779ab1d2173454132dbf67f5176cdf043369d8a3c5d9aef21ea93a9d49d506',
            'Final bulk occurrence order changed.')
    partitions = {name: [[i, selector] for i, selector in enumerate(selectors)
        if ('B' if selector in bulk['WORKER_B'] else 'A') == name] for name in ('A', 'B')}
    require(len(partitions['A']) == 237 and len(partitions['B']) == 6
            and [s for _,s in partitions['B']] == list(bulk['WORKER_B']), 'Original B6 partition changed.')
    junit = [arg for arg in bulk['ORIGINAL_OPTIONS'] if arg.startswith('--junitxml=')]
    require(len(junit) == 1, 'Original bulk options differ.')
    bulk_options = [arg for arg in bulk['ORIGINAL_OPTIONS'] if arg not in junit]
    selected = list(dict.fromkeys([*modules, *(s.split('::', 1)[0] for s in selectors)]))
    module_blobs = {p:old['carr-library/'+p] for p in selected}
    require(report.get('source_module_blobs') == module_blobs, 'The complete selected module map is required.')
    input_paths = set(TOOLS) | {'carr-library/'+p for p in selected} | {
        p for p in old if p.startswith(PRODUCTION) or Path(p).name in CONFIG_NAMES}
    final_input_paths = set(TOOLS) | {'carr-library/'+p for p in selected} | {
        p for p in final if p.startswith(PRODUCTION) or Path(p).name in CONFIG_NAMES}
    require(final_input_paths == input_paths,
            'Production or collection configuration inputs were added or removed after observation.')
    input_blobs = {p:old[p] for p in sorted(input_paths)}
    require(report.get('source_input_blobs') == input_blobs
            and type(report.get('files')) is dict and set(report['files']) == input_paths,
            'Complete production, configuration, selected modules and tool input maps are required.')
    for path in sorted(input_paths):
        data = source_blob(root, old, path)
        require(report['files'][path] == {'blob':old[path], 'sha256':hashlib.sha256(data).hexdigest(),
                                         'size_bytes':len(data)}, 'Observed file manifest differs from Git: '+path)
        if path != BULK:
            require(final.get(path) == old[path], 'A collected source input changed after observation: '+path)
    new_bulk = source_blob(root, final, BULK)
    require(without_counts(bulk_raw) == without_counts(new_bulk), 'Only exact bulk count metadata may change after collection.')
    records = report.get('records')
    require(type(records) is list and len(records) == 71, 'Exactly 71 original collection plans required.')
    expected = {}
    for i,module in enumerate(modules):
        expected['focused-'+str(i).zfill(3)] = ([[i,module]],
            ['-o','addopts=','-o','xfail_strict=true','--collect-only',module], {module:module_blobs[module]})
    for name in ('A','B'):
        chosen = [s for _,s in partitions[name]]
        expected['bulk-'+name] = (partitions[name], [*bulk_options,'--collect-only',*chosen],
                                 {s.split('::',1)[0]:module_blobs[s.split('::',1)[0]] for s in chosen})
    by_id = {}
    for row in records:
        require(type(row) is dict and row.get('plan_id') in expected and row['plan_id'] not in by_id,
                'Unknown or duplicate collection plan.')
        key = row['plan_id']; occurrences,args,pins = expected[key]
        require(row.get('selector_occurrences') == occurrences and row.get('pytest_arguments') == args
                and row.get('module_blobs') == pins, 'Collection plan options/occurrences/inputs changed: '+key)
        nodes = row.get('nodeids')
        require(type(nodes) is list and 0 < len(nodes) <= 50000
                and all(type(n) is str and 0 < len(n.encode('utf-8')) <= 65536 for n in nodes),
                'Invalid actual collected node list.')
        require(type(row.get('collected')) is int and row['collected'] == len(nodes)
                and row.get('status') == 'COLLECTION_ONLY' and row.get('collection_finished') is True
                and type(row.get('exit_code')) is int and row['exit_code'] == 0
                and type(row.get('execution_events')) is int and row['execution_events'] == 0
                and row.get('adverse') == [], 'Adverse or executed collection plan: '+key)
        require(all(any(matches(n,s) for _,s in occurrences) for n in nodes)
                and all(any(matches(n,s) for n in nodes) for _,s in occurrences), 'Incomplete plan coverage: '+key)
        by_id[key] = row
    require(set(by_id) == set(expected), 'Missing actual collection plan.')
    per_module = {module:by_id['focused-'+str(i).zfill(3)]['nodeids'] for i,module in enumerate(modules)}
    nodes = [n for module in modules for n in per_module[module]]
    require(len(nodes) == len(set(nodes)) and set(focus['EXPECTED_SKIPS']) <= set(nodes),
            'Focused identities changed or six retained skip IDs disappeared.')
    module_counts = {m:len(per_module[m]) for m in modules}; known_counts = {m:module_counts[m] for m in known}
    seven = [n for m in focus['SEVEN_MODULES'] for n in per_module[m]]
    final_nodes = [n for m in focus['FINAL_REGRESSION_MODULES'] for n in per_module[m]]
    seven_value = {'count':len(seven),'node_sha256':digest_nodes(seven)}
    final_value = {'count':len(final_nodes),'node_sha256':digest_nodes(final_nodes)}
    summary = report.get('focused')
    require(type(summary) is dict and summary.get('module_order') == modules
            and summary.get('module_counts') == module_counts and summary.get('known_counts') == known_counts
            and summary.get('historical_known_counts') == focus['KNOWN_COUNTS']
            and summary.get('total') == summary.get('collected') == len(nodes)
            and summary.get('node_ids') == nodes and summary.get('sorted_node_sha256') == digest_nodes(nodes)
            and summary.get('seven_audio') == seven_value and summary.get('final_regression') == final_value
            and summary.get('historical_skip_identities_collected') == focus['EXPECTED_SKIPS'],
            'Focused summary differs from actual retained node records.')
    require(summary.get('seven_audio_collected') == len(seven)
            and summary.get('seven_audio_sorted_node_sha256') == digest_nodes(seven)
            and set(summary.get('seven_audio_modules',[])) == set(focus['SEVEN_MODULES'])
            and summary.get('four_final_collected') == len(final_nodes)
            and summary.get('four_final_sorted_node_sha256') == digest_nodes(final_nodes)
            and summary.get('four_final_modules') == list(focus['FINAL_REGRESSION_MODULES']),
            'Focused subcohort inventory differs from its original selectors.')
    bulk_counts = {name:len(by_id['bulk-'+name]['nodeids']) for name in ('A','B')}
    bulk_nodes = [n for name in ('A','B') for n in by_id['bulk-'+name]['nodeids']]
    summary = report.get('bulk'); occurrences = sorted(partitions['A']+partitions['B'])
    require(type(summary) is dict and summary.get('original_arguments') == [*bulk['ORIGINAL_OPTIONS'],*bulk['BASE_SELECTORS']]
            and summary.get('removed_junit_option') == junit[0] and summary.get('original_options_preserved_except_junit') is True
            and summary.get('original_selector_occurrences') == 242 and summary.get('selector_occurrences') == occurrences
            and summary.get('total_selector_occurrences') == 243 and summary.get('unique_selectors') == 241
            and summary.get('unique_modules') == 238 and summary.get('worker_counts') == bulk_counts
            and summary.get('total') == summary.get('collected') == len(bulk_nodes)
            and summary.get('unique_nodeids') == len(set(bulk_nodes))
            and summary.get('duplicate_nodeids') == {n:c for n,c in Counter(bulk_nodes).items() if c>1}
            and summary.get('sorted_node_sha256') == digest_nodes(bulk_nodes),
            'Bulk summary differs from its actual ordered collection records.')
    for name in ('A','B'):
        require(summary.get(name) == {'count':bulk_counts[name], 'node_ids':by_id['bulk-'+name]['nodeids'],
            'occurrences':partitions[name], 'selectors':[s for _,s in partitions[name]]}, 'Bulk worker summary changed.')
    dependency_report = report.get('dependencies', {})
    require(dependency_report.get('application_distribution') == 'ABSENT', 'Source collection application origin changed.')
    observer_constants = constants(source_blob(root, old, TOOLS[0]),
                                   {'GROUPS', 'TEST_RANGE_PINS', 'BUILD_PINS'})
    project = tomllib.loads(source_blob(root, old, 'carr-library/pyproject.toml').decode('utf-8'))['project']
    requested = list(project['dependencies'])
    require(observer_constants['GROUPS'] == ('test', 'desktop', 'sync', 'trusted-client', 'ocr-language-detection'),
            'Collection dependency groups changed.')
    for group in observer_constants['GROUPS']:
        requested.extend(project['optional-dependencies'][group])
    requested = list(dict.fromkeys([*requested, *observer_constants['TEST_RANGE_PINS'],
                                   *observer_constants['BUILD_PINS']]))
    require(dependency_report.get('requested') == requested, 'Actual collection requirement inventory changed.')
    canonical_name = lambda name: re.sub('[-_.]+', '-', name).lower()
    installed = dependency_report.get('installed')
    require(type(installed) is list and 0 < len(installed) <= 512
            and all(type(row) is dict and set(row) == {'name', 'version'}
                    and type(row['name']) is type(row['version']) is str for row in installed),
            'Invalid actual dependency inventory.')
    versions = {canonical_name(row['name']): row['version'] for row in installed}
    require(len(versions) == len(installed), 'Ambiguous installed dependency identity.')
    exact = {}
    names = set()
    for requirement in requested:
        name = re.match(r'[A-Za-z0-9._-]+', requirement)
        require(name is not None, 'Invalid declared requirement.')
        name = canonical_name(name[0]); names.add(name)
        match = re.fullmatch(r'[A-Za-z0-9._-]+==([^ ;]+)(?:; sys_platform == \'win32\')?', requirement)
        if match:
            require(name not in exact or exact[name] == match[1], 'Conflicting exact dependency pins.')
            exact[name] = match[1]
    require(set(exact) == names and all(versions.get(name) == version for name,version in exact.items()),
            'Actual Windows dependency versions differ from the complete exact pins.')
    return {'windows_collection':{'status':'COLLECTION_ONLY','platform':'win32','implementation':'cpython',
        'python_version':report['python_version'],'source_commit':observed,'source_tree':report['source_tree'],
        'source_module_blobs':module_blobs,'source_input_blobs':input_blobs,
        'raw_file_sha256':hashlib.sha256(raw).hexdigest(),'raw_file_bytes':len(raw),
        'provenance_sha256':hashlib.sha256(provenance_raw).hexdigest(),'provenance':provenance,
        'archive':archive},
        'focused_module_counts':module_counts,'focused_known_counts':known_counts,'focused_total':len(nodes),
        'seven_audio':seven_value,'final_regression':final_value,
        'bulk_counts':bulk_counts,'bulk_total':len(bulk_nodes)}


def bind_source_inventory(root, source, report_path, provenance_path):
    """Strict final S binding; no alternate source totals or untracked receipts."""
    root = Path(root).resolve(strict=True)
    result = observe_report(root,source,report_path,provenance_path)
    rows = tree(root,source)
    metadata = constants(source_blob(root,rows,BULK),COUNT_NAMES)
    require(metadata['EXPECTED_CASES'] == result['bulk_counts']
            and metadata['EXPECTED_TOTAL'] == result['bulk_total'], 'Final source bulk totals differ from actual Windows collection.')
    configuration = tomllib.loads(source_blob(root, rows, 'carr-library/pyproject.toml').decode('utf-8'))
    declared = configuration['tool']['setuptools']['packages']
    require(type(declared) is list and len(declared) == len(set(declared)), 'Exact declared package inventory required.')
    installed_python = set()
    for name,prefix in (('carr_library','carr-library/src/carr_library/'), ('bootstrap','carr-library/bootstrap/')):
        for package in declared:
            if package == name or package.startswith(name + '.'):
                directory = prefix + '/'.join(package.split('.')[1:])
                directory = directory.rstrip('/') + '/'
                installed_python.update(path for path in rows if path.startswith(directory)
                    and '/' not in path[len(directory):] and path.endswith('.py'))
    require(type(metadata['EXPECTED_PYTHON_FILES']) is int
            and metadata['EXPECTED_PYTHON_FILES'] == len(installed_python) > 0,
            'Final source bulk installed count differs from the declared package inventory.')
    paths = {}
    for label,path in (('report',report_path),('provenance',provenance_path)):
        path = Path(path)
        require(not path.is_symlink(), 'Final collection receipt must be an ordinary source file.')
        path = path.resolve(strict=True)
        require(path.is_relative_to(root), 'Final collection receipt must be in source S.')
        relative = path.relative_to(root).as_posix();raw=path.read_bytes()
        require(raw == source_blob(root,rows,relative), 'Final collection receipt differs from source S.')
        paths[label]={'path':relative,'blob':rows[relative],'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
    result['windows_collection']['source_receipts']=paths
    result['bulk_installed_python_files']=metadata['EXPECTED_PYTHON_FILES']
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository',type=Path,required=True);parser.add_argument('--source',required=True)
    parser.add_argument('--report',type=Path,required=True);parser.add_argument('--provenance',type=Path,required=True)
    parser.add_argument('--derive-before-source-totals',action='store_true')
    args=parser.parse_args()
    function=observe_report if args.derive_before_source_totals else bind_source_inventory
    result=function(args.repository,args.source,args.report,args.provenance)
    print(json.dumps(result,ensure_ascii=True,sort_keys=True,indent=2))

if __name__=='__main__':main()
