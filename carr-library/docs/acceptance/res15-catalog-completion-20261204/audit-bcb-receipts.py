"""Recount the frozen bcb evidence using only Python's standard library.

Run this file from its published bundle, or pass the bundle directory explicitly.
It reads evidence, verifies raw/stored hashes, and emits a deterministic summary.
It never changes files or treats the original nonzero runs as successful.
"""
from __future__ import annotations

import collections
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys

SOURCE = 'bcb28e50c0f4918a28481c9d70bb4fb60ac6fb5c'
LOCAL = 'e56ea91c51ac3e0f5729a4d63e82880a62679df3'
TREE = '97d7d9ed05a812e01c2ba3ace6ab525ec7d9713b'
SRC_TREE = 'd2529e539c9c9015eede323b56cf6c79e79e1ac0'
RECEIPT = re.compile(
    r'^(PASS|FAIL): ([^\r\n]+?): junit_passed=(\d+), failed=(\d+), '
    r'skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([0-9.]+)$', re.M
)
PASSED = re.compile(r'^(tests/[^\r\n]+?) PASSED(?:\s|$)', re.M)
IDENTITY = re.compile(
    r'^PASS: isolated installed package bytes match this exact source checkout; '
    r'(\d+) declared Python files$', re.M
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def raw(bundle: Path, name: str) -> bytes:
    data = (bundle / name).read_bytes()
    return gzip.decompress(data) if name.endswith('.gz') else data


def js(bundle: Path, name: str) -> dict:
    return json.loads(raw(bundle, name))


def parse(bundle: Path, name: str) -> dict:
    data = raw(bundle, name)
    text = data.decode('utf-8')
    rows = RECEIPT.findall(text)
    modules = {}
    ids = PASSED.findall(text)
    assert len(ids) == len(set(ids)), ('duplicate testcase IDs', name)
    counts = collections.Counter(test_id.split('::', 1)[0] for test_id in ids)
    for result, path, passed, failed, skipped, exit_code, elapsed in rows:
        assert path not in modules, ('duplicate module receipt', name, path)
        item = {
            'status': result, 'passed': int(passed), 'failed': int(failed),
            'skipped': int(skipped), 'pytest_exit': int(exit_code),
        }
        assert counts[path] == item['passed'], (name, path, counts[path], item)
        if result == 'PASS':
            assert (item['failed'], item['skipped'], item['pytest_exit']) == (0, 0, 0)
        modules[path] = item
    assert set(counts) <= modules.keys(), (name, 'test IDs without receipt')
    assert len(ids) == sum(item['passed'] for item in modules.values())
    return {
        'name': name, 'bytes': len(data), 'sha256': sha(data),
        'modules': modules, 'ids': set(ids),
        'installed_identity_counts': [int(value) for value in IDENTITY.findall(text)],
    }


def combined(initial: list[dict], recovery: dict, expected: set[str]) -> tuple[dict, set[str]]:
    modules = {}
    original_ids = set()
    for item in initial:
        assert not modules.keys() & item['modules'].keys()
        assert not original_ids & item['ids']
        modules.update(item['modules'])
        original_ids |= item['ids']
    assert set(modules) == expected
    failed_modules = {path for path, item in modules.items() if item['status'] == 'FAIL'}
    assert failed_modules == recovery['modules'].keys()
    assert all(item['status'] == 'PASS' for item in recovery['modules'].values())
    accepted_initial = {
        test_id for test_id in original_ids
        if modules[test_id.split('::', 1)[0]]['status'] == 'PASS'
    }
    assert not accepted_initial & recovery['ids']
    final_ids = accepted_initial | recovery['ids']
    duplicate_partial_passes = len(original_ids & recovery['ids'])
    assert sum(item['skipped'] for item in modules.values()) == 0
    assert len(final_ids) == len(original_ids) + len(recovery['ids']) - duplicate_partial_passes
    summary = {
        'original_attempt': {
            'status': 'FAIL',
            'unique_module_receipts': len(modules),
            'passing_complete_modules': len(modules) - len(failed_modules),
            'failing_modules': sorted(failed_modules),
            'passed_testcase_ids': len(original_ids),
            'failed_testcases': sum(item['failed'] for item in modules.values()),
            'skipped_testcases': 0,
        },
        'separate_recovery': {
            'status': 'PASS', 'complete_modules': len(recovery['modules']),
            'passed_testcase_ids': len(recovery['ids']),
            'failed_testcases': 0, 'skipped_testcases': 0,
        },
        'reconciled_passing_module_coverage': {
            'status': 'PASS_SELECTED_COMPLETE_MODULE_COVERAGE',
            'unique_complete_modules': len(modules),
            'unique_passed_testcase_ids': len(final_ids),
            'failed_testcases': 0, 'skipped_testcases': 0,
            'duplicate_prior_partial_passes_excluded': duplicate_partial_passes,
            'sorted_passed_test_ids_sha256': sha(('\n'.join(sorted(final_ids)) + '\n').encode()),
            'hash_format': 'UTF-8; sorted testcase IDs; one LF after every ID including the last',
            'method': 'Use complete passing modules from the initial run and complete passing recovery modules. Do not relabel the initial run.',
        },
    }
    return summary, final_ids


def recount(bundle: Path) -> dict:
    selection = js(bundle, 'final-attempt2/selection-corrected.json')
    assert (selection['source'], selection['tree'], selection['source_tree']) == (SOURCE, TREE, SRC_TREE)
    assert 'local_build_source' not in selection
    expected = {path for group in selection['groups'].values() for path in group}
    assert len(expected) == sum(len(group) for group in selection['groups'].values()) == 122
    recovery_receipt = js(bundle, 'final-attempt2/capacity-recovery/receipt.json')
    assert recovery_receipt['complete'] is True and recovery_receipt['source'] == SOURCE
    summary = {
        'schema': 'resonance.independent-bcb-receipt-recount/1',
        'source': SOURCE, 'identical_reviewed_local_source': LOCAL,
        'whole_tree': TREE, 'source_tree': SRC_TREE,
        'claim_scope': 'Selected Linux source and isolated Python wheel module coverage on this exact source only. No acceptance transfer to a later receiver composition.',
        'modes': {},
    }
    all_ids = {}
    for mode in ('source', 'installed'):
        prefix = f'final-attempt2/{mode}'
        execution = js(bundle, prefix + '/execution.json')
        exits = js(bundle, prefix + '/exit-codes.json')
        assert (execution['source'], execution['whole_tree'], execution['source_tree']) == (SOURCE, TREE, SRC_TREE)
        assert execution['head_after'] == SOURCE and execution['whole_tree_after'] == TREE
        assert execution['git_status_before'] == execution['git_status_after'] == ''
        assert execution['started_at_utc'] and execution['ended_at_utc']
        assert exits == {'offline': 1, 'numeric-loopback': 0}
        initial = []
        for command in execution['commands']:
            group = command['group']
            item = parse(bundle, prefix + '/' + group + '.log.gz')
            assert set(item['modules']) == set(selection['groups'][group])
            assert command['exit_code'] == exits[group]
            assert command['log_bytes'] == item['bytes']
            assert command['log_sha256'] == item['sha256']
            initial.append(item)
        assert len(initial) == 2
        recovery = parse(bundle, f'final-attempt2/capacity-recovery/{mode}.log.gz')
        terminal = [item for item in recovery_receipt['results'] if item['mode'] == mode]
        assert len(terminal) == 1 and terminal[0]['exit_code'] == 0
        assert terminal[0]['log_bytes'] == recovery['bytes']
        assert terminal[0]['log_sha256'] == recovery['sha256']
        mode_summary, all_ids[mode] = combined(initial, recovery, expected)
        assert mode_summary['original_attempt']['passed_testcase_ids'] == 4656
        assert mode_summary['original_attempt']['failed_testcases'] == 6
        assert mode_summary['separate_recovery']['passed_testcase_ids'] == 23
        assert mode_summary['reconciled_passing_module_coverage']['unique_passed_testcase_ids'] == 4662
        assert mode_summary['reconciled_passing_module_coverage']['duplicate_prior_partial_passes_excluded'] == 17
        mode_summary['original_group_exit_codes'] = exits
        mode_summary['recovery_exit_code'] = 0
        mode_summary['checkout_unchanged_and_clean_before_after'] = True
        identity = [value for item in initial for value in item['installed_identity_counts']]
        if mode == 'installed':
            assert identity == [475] * 122
            assert recovery['installed_identity_counts'] == [475] * 3
            mode_summary['installed_identity'] = {
                'declared_python_files': 475,
                'initial_module_checks': len(identity),
                'recovery_module_checks': len(recovery['installed_identity_counts']),
            }
        else:
            assert not identity and not recovery['installed_identity_counts']
        summary['modes'][mode] = mode_summary
    assert all_ids['source'] == all_ids['installed']
    component_manifest = js(bundle, 'journal-identity/component/source-17-manifest.json')
    assert component_manifest['commit'] == LOCAL
    initial = parse(bundle, 'journal-identity/component/source-17-modules.log.gz')
    recovery = parse(bundle, 'journal-identity/component/source-3-modules-capacity-recovery.log.gz')
    assert component_manifest['initial_attempt']['exit_code'] == 1
    assert component_manifest['recovery']['exit_code'] == 0
    assert component_manifest['initial_attempt']['sha256'] == initial['sha256']
    assert component_manifest['recovery']['sha256'] == recovery['sha256']
    component, component_ids = combined([initial], recovery, set(initial['modules']))
    assert len(initial['modules']) == 17 and len(component_ids) == 495
    assert component['original_attempt']['failed_testcases'] == 10
    assert component['separate_recovery']['passed_testcase_ids'] == 75
    assert component['reconciled_passing_module_coverage']['duplicate_prior_partial_passes_excluded'] == 65
    assert component['reconciled_passing_module_coverage']['sorted_passed_test_ids_sha256'] == component_manifest['effective_selected_coverage']['sorted_passed_test_ids_sha256']
    assert component_ids <= all_ids['source']
    summary['component_source_scope'] = component
    summary['source_and_installed_testcase_sets_identical'] = True
    summary['component_495_cases_are_subset_of_4662'] = True
    summary['count_policy'] = 'Modes, component scopes and retries are not additive. Original complete runs remain FAIL; recovered complete-module coverage is PASS.'
    return summary


def verify_manifest(bundle: Path) -> None:
    manifest = js(bundle, 'bundle-manifest.json')
    for item in manifest['files']:
        data = (bundle / item['bundle_path']).read_bytes()
        assert len(data) == item['bundle_bytes'] and sha(data) == item['bundle_sha256']
        original = gzip.decompress(data) if item['encoding'].startswith('gzip') else data
        assert len(original) == item['original_bytes'] and sha(original) == item['original_sha256']
    for item in manifest['generated_files']:
        data = (bundle / item['bundle_path']).read_bytes()
        assert len(data) == item['bytes'] and sha(data) == item['sha256']


if __name__ == '__main__':
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    verify_manifest(path)
    print(json.dumps(recount(path), indent=2) + '\n', end='')
