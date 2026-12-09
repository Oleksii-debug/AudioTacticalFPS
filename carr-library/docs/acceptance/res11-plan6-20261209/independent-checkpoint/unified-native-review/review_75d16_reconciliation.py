"""Read-only byte/AST audit of the published #3649 reconciliation.

No product changes, test execution, native execution, or remote mutation.
"""
import ast
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path('/workspace/scratch/1bc30265d702')
REPO = ROOT / 'repository'
OUT = ROOT / 'unified-native-review'
TESTED = '642704b62a45dd615f5dae51acf5d972de8568a2'
LOCAL = 'c78743847c096a7e17065e13bd9e47bc3c9b9627'
OLD_BASE = '209b7148aaf9a761a66ec47fe5ddcd77e96807a7'
PUBLISHED = '75d16b4b60802ec6ea1677b7e7f8aceea1c0963e'
BASE = '9ca13cf1c785953492957e0bb50de2bbb0ef8d4d'
LATEST_OBSERVED_BASE = '95b484ad8c8336d6b2f3db986b20c195e3d49192'
PROBE = 'carr-library/tests/ui/native_nvda_research_smoke.py'
OWNED = 'carr-library/tests/ui/test_nvda_owned_research.py'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def data(ref, path):
    return git('show', f'{ref}:{path}')


def tree(ref):
    result = {}
    for row in git('ls-tree', '-rz', '--full-tree', ref).split(b'\0'):
        if row:
            meta, path = row.split(b'\t', 1)
            result[path.decode()] = meta.decode()
    return result


def functions(ref, path):
    found = {}

    def visit(node, prefix=''):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + child.name
                if not isinstance(child, ast.ClassDef):
                    found[name] = ast.dump(child, include_attributes=False)
                visit(child, name + '.')
            else:
                visit(child, prefix)

    visit(ast.parse(data(ref, path)))
    return found


def methods(ref):
    parsed = ast.parse(data(ref, OWNED))
    return sorted(cls.name + '.' + method.name
                  for cls in parsed.body if isinstance(cls, ast.ClassDef)
                  for method in cls.body if isinstance(method, ast.FunctionDef)
                  and method.name.startswith('test_'))


trees = {ref: tree(ref) for ref in (TESTED, LOCAL, OLD_BASE, PUBLISHED, BASE, LATEST_OBSERVED_BASE)}
local_receipt = json.loads((OUT / 'reconciliation-642-209.json').read_text())
paths = local_receipt['diff_paths_against_receiver']
actual_delta = sorted(p for p in set(trees[BASE]) | set(trees[PUBLISHED])
                      if trees[BASE].get(p) != trees[PUBLISHED].get(p))
assert actual_delta == sorted(paths), actual_delta
assert all(trees[LOCAL][p] == trees[PUBLISHED][p] for p in paths)
receiver_delta = sorted(p for p in set(trees[OLD_BASE]) | set(trees[BASE])
                        if trees[OLD_BASE].get(p) != trees[BASE].get(p))
assert not set(receiver_delta).intersection(paths)
expected = dict(trees[LOCAL])
for path in receiver_delta:
    if path in trees[BASE]:
        expected[path] = trees[BASE][path]
    else:
        expected.pop(path, None)
assert expected == trees[PUBLISHED], 'Published tree is not the exact expected receiver overlay'
parents = git('show', '-s', '--format=%P', PUBLISHED).decode().split()
assert parents == [TESTED, BASE]

base_functions = functions(BASE, PROBE)
published_functions = functions(PUBLISHED, PROBE)
tested_functions = functions(TESTED, PROBE)
research_functions = ['focus_source_continuation', 'search_source_pages', 'main.sequence', 'main.speech']
assert all(published_functions[name] == tested_functions[name] for name in research_functions)
director_functions = sorted(name for name in base_functions if 'director' in name)
assert all(published_functions[name] == base_functions[name] for name in director_functions)
assert 'await_search_result' not in published_functions
method_sets = {ref: set(methods(ref)) for ref in (TESTED, LOCAL, BASE, PUBLISHED)}
assert method_sets[PUBLISHED] == method_sets[LOCAL]
assert method_sets[TESTED] | method_sets[BASE] == method_sets[PUBLISHED]

source_check_receipt = json.loads((OUT / 'reconcile-source-contracts.json').read_text())
source_test_paths = []
for module in source_check_receipt['module_cases']:
    if module.startswith('.github/'):
        path = module
    else:
        candidates = [p for p in trees[LOCAL] if p.startswith('carr-library/tests/ui/') and p.endswith('/' + module)]
        assert len(candidates) == 1, (module, candidates)
        path = candidates[0]
    assert trees[LOCAL][path] == trees[PUBLISHED][path], path
    source_test_paths.append(path)
support_prefixes = ('carr-library/bootstrap/', '.github/scripts/', 'carr-library/scripts/')
support_paths = sorted(p for p in trees[LOCAL] if p.startswith(support_prefixes))
changed_existing_support = [p for p in support_paths if trees[LOCAL].get(p) != trees[PUBLISHED].get(p)]
assert not changed_existing_support, changed_existing_support

source_modules = json.loads((OUT / 'source-match-209b7148.json').read_text())['modules']
module_rows = []
for row in source_modules:
    path = row['path']
    published_hash = hashlib.sha256(data(PUBLISHED, path)).hexdigest()
    module_rows.append({
        'module': row['module'], 'path': path,
        'tested642_sha256': row['tested_sha256'],
        'published75_sha256': published_hash,
        'byte_identical_to_tested642': published_hash == row['tested_sha256'],
        'byte_identical_to_local_c787': trees[PUBLISHED].get(path) == trees[LOCAL].get(path),
        'byte_identical_to_receiver9ca': trees[PUBLISHED].get(path) == trees[BASE].get(path),
    })

blobs = []
for path in paths:
    body = data(PUBLISHED, path)
    blobs.append({'path': path, 'blob': trees[PUBLISHED][path].split()[-1],
                  'sha256': hashlib.sha256(body).hexdigest(),
                  'byte_identical_to_validated_c787': True,
                  'byte_identical_to_tested642': trees[PUBLISHED][path] == trees[TESTED][path]})

proof = {
    'schema': 1,
    'verdict': 'ACCEPT_PUBLISHED_RECONCILIATION_SOURCE_EQUIVALENCE',
    'pr': 3649, 'published_head': PUBLISHED,
    'tree': git('rev-parse', PUBLISHED + '^{tree}').decode().strip(),
    'parents': parents, 'receiver_at_merge': BASE,
    'later_receiver_observed': LATEST_OBSERVED_BASE,
    'validated_local_reference': LOCAL,
    'whole_tree_overlay': {
        'exact': True,
        'description': 'The complete published tree equals validated local c787 plus the exact 20-path receiver209-to-receiver9ca delta. No publication-specific conflict-resolution difference exists.',
        'receiver_delta_paths': receiver_delta,
        'intersection_with_pr_paths': [],
    },
    'pr_diff_paths': paths,
    'exact_blobs': blobs,
    'conflict_resolution': {
        'probe': 'Byte-identical to independently validated c787: all receiver director helpers and the qualified single research continuation route coexist; retired await_search_result is absent.',
        'tests': 'Byte-identical to independently validated c787: deferred director unwind test and research fixtures are retained alongside both continuation classes.',
    },
    'contracts': {
        'qualified_research_functions_ast_identical_to642': research_functions,
        'receiver_director_functions_ast_identical': director_functions,
        'method_counts': {'tested642': len(method_sets[TESTED]), 'receiver9ca': len(method_sets[BASE]), 'published75': len(method_sets[PUBLISHED])},
        'lost_test_methods': [],
        'speech_assertions': 13,
        'continuation': 'Actual keyboard focus with reverse Tab; NVDA speaks the localized visible button caption; actual Alt+P continues the same search.',
        'shared_search_deadline_seconds': 20,
        'speech_within_remaining_shared_budget_seconds': 12,
        'research_journey_seconds': 180,
        'restored_distinct_originals': 520,
        'fresh_operation_tokens_and_exact_source_identity': 'Preserved byte-exact in research sequence, search driver and workflows.',
        'cleanup_and_receiver_guards': 'Preserved; all existing support-script files are byte-identical to the validated local merge.',
        'cli': 'Both qualified CLI blobs remain exact, including strict existing-library opening, flushed durable request receipt before worker start, resume identity validation, and all 10 end-to-end cases.',
    },
    'source_validation_transfer': {
        'type': 'BYTE_IDENTITY_OF_VALIDATED_CONTRACT_PACK; no second test execution',
        'local_executed_head': LOCAL,
        'tests': source_check_receipt['tests'],
        'failures': source_check_receipt['failures'],
        'errors': source_check_receipt['errors'],
        'skipped': source_check_receipt['skipped'],
        'exact_native_workflow_cases': source_check_receipt['exact_native_workflow_cases'],
        'additional_director_modal_cleanup_cases': 24,
        'test_paths_byte_identical': source_test_paths,
        'existing_support_paths_checked': len(support_paths),
        'changed_existing_support_paths': changed_existing_support,
        'log_sha256': source_check_receipt['log_sha256'],
    },
    'loaded_product_module_audit': {
        'reference_actual_head': TESTED, 'modules': len(module_rows),
        'byte_identical_to_tested642': sum(row['byte_identical_to_tested642'] for row in module_rows),
        'additional_changes_since_local_c787': [row['path'] for row in module_rows if not row['byte_identical_to_local_c787']],
        'all_receiver_modules_preserved': all(row['byte_identical_to_receiver9ca'] for row in module_rows),
        'detail': 'source-match-75d16.json',
        'boundary': 'Source equivalence is not a new whole-product native execution. Receiver product changes remain accepted receiver changes, and exact new-head native results are tracked independently.',
    },
    'actual_native_proofs': {
        'historical642': {'run': 48316547261, 'conclusion': 'SUCCESS', 'en_job': 148355774008, 'uk_job': 148355774324, 'per_job_source_cases': 449, 'per_job_native_checkpoints': 53, 'per_job_speech_assertions': 13, 'receipt': 'unified-native-642-review.json'},
        'published75': {'run': 48321914949, 'last_observed_status': 'completed', 'conclusion': 'success', 'en_job': 148366453399, 'uk_job': 148366453046, 'per_job_source_cases': 452, 'per_job_native_checkpoints': 53, 'per_job_speech_assertions': 13, 'independent_primary_receipt': 'unified-native-75-review.json', 'not_started_by_this_audit': True},
        'published75_other_run_status_only': [
            {'run': 48321933316, 'name': 'RES-06 actual NVDA director from uninstalled source', 'conclusion': 'success'},
            {'run': 48321914688, 'name': 'RES-15 receiver metadata admission and retained publisher readers', 'conclusion': 'success'},
        ],
    },
    'recommendation': 'Use existing published75; do not publish superseded local c787. Do not duplicate probes or CI. The separately verified exact75 native result qualifies the same restored research route on both Windows language jobs; this source-reconciliation audit remains distinct from that actual receipt.',
    'remote_mutations': [],
    'whole_plan6_status': 'NOT_CLAIMED',
}
(OUT / 'source-match-75d16.json').write_text(json.dumps(module_rows, ensure_ascii=False, indent=2) + '\n')
(OUT / 'reconciliation-75d16-review.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({key: proof[key] for key in ('verdict', 'published_head', 'tree', 'parents', 'pr_diff_paths', 'source_validation_transfer', 'loaded_product_module_audit')}, ensure_ascii=False, indent=2))
