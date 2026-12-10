"""Re-read existing strict logs; execute no product code and rerun no tests."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

OUT = Path(__file__).resolve().parent
BASE = OUT.parent
ROOT = BASE / 'res07-canonical91-port'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parents(raw):
    result = []
    for line in raw.splitlines():
        if not line.startswith(('tests/', 'scripts/qualification/')) or ' PASSED' not in line:
            continue
        node, _, tail = line.rpartition(' PASSED')
        if re.fullmatch(r'\s*(?:\[\s*\d+%\])?\s*', tail):
            result.append(node)
    return result


original = json.loads((OUT / 'summary.json').read_text())
source_log, installed_log = [(OUT / name).read_text() for name in ('source.log', 'installed.log')]
source, installed = parents(source_log), parents(installed_log)
assert len(source) == len(set(source)) == 369
assert len(installed) == len(set(installed)) == 271
assert original['source']['whole_modules'] == 11 and original['installed']['whole_modules'] == 9
assert original['installed']['exit_code'] == 0
assert json.loads((OUT / 'source-exit.json').read_text())['exit_code'] == 0
for label, nodes in [('source', source), ('installed', installed)]:
    reports = original[label]['reports']
    assert all(r['failed'] == r['skipped'] == r['pytest_exit'] == 0 for r in reports)
    assert len({r['module'] for r in reports}) == len(reports)
    for row in reports:
        assert sum(n.startswith(row['module'] + '::') for n in nodes) == row['passed'], row['module']
assert not re.findall(r'^(?:FAIL|SKIP):.*$', source_log + installed_log, re.M)
accepted_modules = {r['module'] for r in original['installed']['reports']}
assert {n for n in source if n.split('::', 1)[0] in accepted_modules} == set(installed)
assert original['source_unchanged'] and original['installed_inventory_unchanged']
assert original['source_before'] == original['source_after']
site = OUT / 'installed-venv/lib/python3.12/site-packages'
current = {str(p.relative_to(site)): sha(p) for package in ('carr_library', 'bootstrap')
           for p in sorted((site / package).rglob('*.py'))}
assert current == json.loads((OUT / 'installed-inventory.json').read_text()) and len(current) == 482
wheel = OUT / 'wheel/universal_research_library-0.2.0.dev3-py3-none-any.whl'
assert sha(wheel) == original['wheel']['wheel_sha256']
with ZipFile(wheel) as archive:
    assert all(hashlib.sha256(archive.read(name)).hexdigest() == digest for name, digest in current.items())
assert not subprocess.check_output(['git', '-C', str(ROOT), 'status', '--porcelain']).strip()
manifest = json.loads((BASE / 'res07-canonical91-files.json').read_text())
assert len(manifest['paths']) == 14
for row in manifest['paths']:
    assert sha(ROOT / row['path']) == row['sha256']
reviewed = dict(original)
reviewed['status'] = 'PASS'
reviewed['source'] = dict(original['source'], distinct_parent_nodes=369,
    whole_module_selection_single_run=True, passing_subreports_not_added_to_parent_total=80)
reviewed['installed'] = dict(original['installed'], distinct_parent_nodes=271,
    whole_module_selection_single_run=True, passing_subreports_not_added_to_parent_total=41)
for name, nodes in [('source', source), ('installed', installed)]:
    reviewed[name]['sorted_node_ids_sha256'] = hashlib.sha256(('\n'.join(sorted(nodes)) + '\n').encode()).hexdigest()
reviewed['metadata_correction'] = {
    'original_driver_exit': 1,
    'original_summary_status': 'FAIL',
    'original_source_parsed_node_count': original['source']['distinct_parent_nodes'],
    'original_installed_parsed_node_count': original['installed']['distinct_parent_nodes'],
    'reason': 'The evidence driver used a whitespace-excluding regex for node IDs. Exactly38 legitimate parametrized node IDs containing spaces were omitted in each mode. Strict ci_check already returned exit0 for every whole module.',
    'correction': 'Parse the full node ID to the final PASSED status marker, retain spaces, and verify exact per-module counts, uniqueness and the identical271 source/installed node set.',
    'original_summary_sha256': sha(OUT / 'summary.json'),
    'original_driver_log_sha256': sha(OUT / 'driver.log'),
    'original_driver_sha256': sha(OUT / 'run_installed.py'),
    'parser_sha256': sha(Path(__file__)),
    'runtime_source_wheel_changed': False,
    'tests_rerun': False,
    'original_failure_preserved': True,
}
reviewed['base'] = manifest['base']
reviewed['base_tree'] = manifest['base_tree']
reviewed['source_change_files'] = 14
reviewed['source_manifest_sha256'] = sha(BASE / 'res07-canonical91-files.json')
reviewed['source_patch_sha256'] = sha(BASE / 'res07-canonical91.patch')
reviewed['preservation'] = {
    'canonical_runtime_setup_outside_comparison_methods_byte_identical': True,
    'canonical_owner_workflow_unchanged': True,
    'canonical_carr_workflow_unchanged': True,
    'ci_check_blob_unchanged': 'daae210d5b34f516da18a874d323db65fcafeb25',
    'controller_test_blob_unchanged': '7bfefcfc0084ec4af957b3fcecb9655ab38cd8f7',
    'bulk_selector_occurrences_unchanged': 240,
    'bulk_expected_cases': {'A': 6668, 'B': 118, 'total': 6786},
    'bulk_expected_counts_are_not_executed_bulk_results': True,
    'CER_module_added_once_to_existing_optimal_trace_step': True,
}
reviewed['donor_scopes'] = {
    '2170': 'Four production and three test files from4a9b575; service test6355fbaa retains the full body/assertions and removes the Windows-only skip. Canonical dialog receives comparison hunks only.',
    '2184': 'Exact accepted helpera8d5b552 and tests8612fe37.',
    '2199': 'Exact accepted helper8097b5df and tests06fa9ba5.',
    'prior_evidence': 'Parent retains the26 original handoff proof files separately; this receipt is new canonical91 qualification.',
}
reviewed['peer_review'] = 'Static14-path independent review ACCEPT received; final evidence review is a separate immutable receipt.'
reviewed['scope_note'] = 'Source and ordinary installed Linux acceptance only. No native Windows cwd/NVDA/model inference or full6786 execution inferred; owner source/producer unchanged.'
(OUT / 'acceptance.json').write_text(json.dumps(reviewed, indent=2, sort_keys=True) + '\n')
print(json.dumps({'status': 'PASS', 'source': '11 whole modules /369 parents /80 subreports',
                  'installed': '9 whole modules /271 parents /41 subreports',
                  'installed_seconds': reviewed['installed']['seconds'],
                  'source_input_files': reviewed['source_before']['files'],
                  'wheel_sha256': sha(wheel), 'wheel_payload': reviewed['wheel']['payload_files'],
                  'runtime_python_files': 482, 'acceptance_sha256': sha(OUT / 'acceptance.json')}, indent=2))
