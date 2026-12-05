"""Select fixed recovery cohorts; disclose existing POSIX-only Windows exclusions.

Every other module stays whole. These two mixed files are pinned in full so a
changed test inventory requires review before any Windows function selection.
This script only selects tests; ci_check.py retains every existing verdict gate.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
INVENTORY_SHA256 = 'cd7377f0807f9481561b772e3f3c5e3b203dc7b4c4c39b63b0952142a10470cc'
MIXED = {
    'tests/audio/test_res12_audio_snapshot_reads.py': {
        'blob': 'b7fcbe8ff1891c8adb463414ea44c152e5f7bd7d',
        'posix': 'test_substituted_special_file_cannot_block',
        'parameters': ('fifo-json', 'fifo-payload', 'fifo-snapshot',
                       'symlink-json', 'symlink-payload', 'symlink-snapshot'),
        'reason': 'Existing POSIX FIFO/symlink race fixture; excluded on Windows, not passed.',
        'portable': (
            'test_reads_only_admitted_bytes_plus_one',
            'test_metadata_rejects_regular_file_replacement',
            'test_metadata_expected_identity_cannot_be_replaced',
            'test_mutable_json_allows_atomic_replacement_retry',
            'test_exact_byte_budget',
            'test_metadata_rejects_hard_link',
            'test_backup_manifest_and_project_remain_bound',
            'test_backup_failure_never_publishes_partial_zip',
        ),
    },
    'tests/storage/test_res12_library_backup_reads.py': {
        'blob': 'f3cf247dbdbb60b054dabd4611b54a0db651a6f5',
        'posix': 'test_library_read_rejects_replaced_admitted_input',
        'parameters': ('fifo-optional', 'fifo-studio', 'fifo-copy',
                       'regular-optional', 'regular-studio', 'regular-copy'),
        'reason': 'Existing POSIX race fixture; excluded on Windows, not passed.',
        'portable': (
            'test_library_metadata_reads_only_admitted_size',
            'test_library_metadata_missing_and_hard_link_policy',
            'test_library_copy_cancelled_before_open_or_destination_creation',
            'test_library_copy_retains_hash_for_approved_internal_alias',
        ),
    },
}


def selection(modules, platform, cohort):
    inventory = ('\n'.join(modules) + '\n').encode('utf-8')
    if len(modules) != 56 or hashlib.sha256(inventory).hexdigest() != INVENTORY_SHA256:
        raise ValueError('The original ordered 56-module inventory is required.')
    if platform not in ('Linux', 'Windows') or cohort not in ('core', 'extension'):
        raise ValueError('Only the declared platform and cohort combinations are supported.')
    for module, expected in MIXED.items():
        raw = (ROOT / module).read_bytes()
        blob = hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
        if blob != expected['blob']:
            raise ValueError('Review the changed mixed-platform test bytes: ' + module)
        functions = tuple(node.name for node in ast.parse(raw, filename=module).body
                          if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                          and node.name.startswith('test_'))
        if functions != (expected['posix'], *expected['portable']):
            raise ValueError('The complete mixed-platform function inventory changed: ' + module)
    cohort_modules = modules[:34] if cohort == 'core' else modules[34:]
    selectors, excluded = [], []
    for module in cohort_modules:
        if platform == 'Windows' and module in MIXED:
            expected = MIXED[module]
            selectors.extend(module + '::' + name for name in expected['portable'])
            excluded.extend({'nodeid': module + '::' + expected['posix'] + '[' + parameters + ']',
                             'reason': expected['reason'], 'counted_as_pass': False}
                            for parameters in expected['parameters'])
        else:
            selectors.append(module)
    return {'schema': 'resonance.final-regression-selection/1',
            'platform': platform, 'cohort': cohort,
            'original_modules': modules, 'original_inventory_sha256': INVENTORY_SHA256,
            'cohort_modules': cohort_modules, 'required_selectors': selectors,
            'mixed_module_blobs': {module: value['blob'] for module, value in MIXED.items()},
            'posix_only_exclusions': excluded}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=('Linux', 'Windows'), required=True)
    parser.add_argument('--cohort', choices=('core', 'extension'), required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    parser.add_argument('modules', nargs='+')
    args = parser.parse_args()
    actual_platform = {'win32': 'Windows', 'linux': 'Linux'}.get(sys.platform)
    if args.platform != actual_platform:
        parser.error('The selection platform must match the running Linux or Windows interpreter.')
    receipt = selection(args.modules, args.platform, args.cohort)
    args.receipt.write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    # Bash mapfile must receive LF on Windows too, without CR in a selector.
    sys.stdout.buffer.write(('\n'.join(receipt['required_selectors']) + '\n').encode('utf-8'))


if __name__ == '__main__':
    main()
