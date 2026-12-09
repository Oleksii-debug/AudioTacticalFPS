"""Bounded read-only source comparison. No app, suite, model or CI execution."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path('/workspace/scratch/1bc30265d702')
REPO = ROOT / 'library-routes-reconcile'
OUT = Path(__file__).resolve().parent
BASELINE = '20806286ced6fd29c33dee02f41f9e323917f06d'
SEED = '4288b97a851dbbeda5561aca6b835fab93eaac55'
CANDIDATE = 'fbdc1acd77f3a06b0eebe250e11ef81342609e3a'
RECEIVER = 'c0b67b543ca7bb201b747458dbd9834965245bea'
SEMANTIC = '3587645895424e9fcd2188468f3eae6855b8f481'
ANSWERS = '215ce2472ab832bf9443faa9c63ebde521c9c23d'
NATIVE = '784c2952e36e2dc859726e1b3568bfe3fc505181'
LIBRARY = '35d8a239855318d75fc55069e481ab687f731bcb'
CLI_NATIVE = '75d16b4b60802ec6ea1677b7e7f8aceea1c0963e'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def identity(path):
    raw = path.read_bytes()
    return {'path': str(path), 'bytes': len(raw), 'sha256': sha(raw)}


def blob(ref, path):
    proc = subprocess.run(['git', 'rev-parse', '--verify', ref + ':' + path],
                          cwd=REPO, capture_output=True)
    return proc.stdout.decode().strip() if proc.returncode == 0 else None


def raw(ref, path):
    return git('show', ref + ':' + path)


def nodes(ref, path):
    output = {}
    def walk(body, prefix=''):
        for node in body:
            if isinstance(node, ast.ClassDef):
                output[prefix + node.name] = node
                walk(node.body, prefix + node.name + '.')
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                output[prefix + node.name] = node
                walk(node.body, prefix + node.name + '.')
    walk(ast.parse(raw(ref, path)).body)
    return output


def ast_sha(node):
    return sha(ast.dump(node, include_attributes=False).encode())


def method_row(path, name, baseline=BASELINE):
    digests = {key: ast_sha(nodes(ref, path)[name])
               for key, ref in [('baseline', baseline), ('candidate', CANDIDATE), ('receiver', RECEIVER)]}
    return {'path': path, 'object': name, 'baseline_ref': baseline,
            'ast_sha256': digests,
            'candidate_exact': digests['candidate'] == digests['baseline'],
            'receiver_exact': digests['receiver'] == digests['baseline']}


def module_row(path, baseline=BASELINE):
    values = {key: blob(ref, path) for key, ref in [
        ('baseline', baseline), ('candidate', CANDIDATE), ('receiver', RECEIVER)]}
    assert values['baseline'] is not None, ('missing baseline object', baseline, path)
    return {'path': path, 'baseline_ref': baseline, 'blobs': values,
            'candidate_exact': values['candidate'] == values['baseline'],
            'receiver_exact': values['receiver'] == values['baseline']}


def changed_methods(path, old, new):
    a, b = nodes(old, path), nodes(new, path)
    return [name for name in sorted(set(a) | set(b))
            if name not in a or name not in b or ast_sha(a[name]) != ast_sha(b[name])]


d03_path = ROOT / 'plan6-compat-review/final-common/d03-common-candidate-compatibility.json'
d11_path = ROOT / 'plan6-compat-review/final-common/d11-common-candidate-compatibility.json'
library_path = ROOT / 'library-routes-review/integrated82-35d8-compatibility-review.json'
native_path = ROOT / 'grounded-native-review/b30-784-native-review.json'
d03, d11, library = read(d03_path), read(d11_path), read(library_path)

d03_modules = [module_row(row['path']) for row in d03['exact_module_identities']]
d03_methods = [method_row(row['path'], row['object']) for row in d03['exact_ast_identities']]
assert len(d03_modules) == 24 and len(d03_methods) == 7
assert all(row['candidate_exact'] and row['receiver_exact'] for row in d03_modules + d03_methods)

d11_modules = [module_row(row['path']) for row in d11['modules']]
scale_methods = [method_row(row['path'], row['function']) for row in d11['scale_scope']['function_identities']]
mixed_methods = [method_row(row['path'], row['function']) for row in d11['mixed_scope']['function_identities']]

codec_rows = []
for earlier in d11['future_material_watchset']:
    path = earlier['path']
    row = module_row(path)
    row.update(donor_215_blob=blob(ANSWERS, path),
        exact_215=blob(CANDIDATE, path) == blob(ANSWERS, path),
        changed_asts_from_208=changed_methods(path, BASELINE, CANDIDATE),
        candidate_sha256=sha(raw(CANDIDATE, path)),
        reached_by_ordinary_notebook_reopen_or_restore=True)
    assert row['exact_215']
    assert row['receiver_exact'] and not row['candidate_exact']
    codec_rows.append(row)

cli_rows = [module_row(path, CLI_NATIVE) for path in library['accepted_cli_native75']]
assert len(cli_rows) == 7
assert all(row['candidate_exact'] and row['receiver_exact'] for row in cli_rows)

library_rows = [module_row(path, LIBRARY) for path in
    dict.fromkeys([*library['exact_owner_native_paths'], *library['exact_owner_core_paths'],
                  'carr-library/src/carr_library/search/pagination.py'])]
assert all(row['receiver_exact'] for row in library_rows)

progress_path = 'carr-library/src/carr_library/ui/progress_labels.py'
def literal_mapping(ref, path, name):
    for node in ast.parse(raw(ref, path)).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(name)
old_labels = literal_mapping(LIBRARY, progress_path, '_UK')
new_labels = literal_mapping(CANDIDATE, progress_path, '_UK')
assert all(new_labels.get(k) == v for k, v in old_labels.items())
assert len(set(new_labels) - set(old_labels)) == 3

provider_path = 'carr-library/src/carr_library/providers.py'
provider_exact_names = ['LocalPlanRequest', 'ProviderRequest', 'JobApproval', 'BudgetLedger',
    'ProfileStore.profiles', 'ProviderProfile.fingerprint', '_validate_llm_response',
    '_await_local_llm_headers']
provider_rows = [method_row(provider_path, name, ANSWERS) for name in provider_exact_names]
assert all(row['candidate_exact'] and row['receiver_exact'] for row in provider_rows)
answer_paths = ['carr-library/src/carr_library/research/local_answers.py',
                'carr-library/src/carr_library/ui/research_answers.py']
answer_rows = [module_row(path, ANSWERS) for path in answer_paths]
assert all(row['candidate_exact'] for row in answer_rows)
probe_path = 'carr-library/tests/ui/native_local_research_smoke.py'
probe = {'path': probe_path, 'candidate_blob': blob(CANDIDATE, probe_path),
         '215_failed_probe_blob': blob(ANSWERS, probe_path),
         '784_qualified_probe_blob': blob(NATIVE, probe_path),
         '784_probe_sha256': sha(raw(NATIVE, probe_path))}
assert probe['candidate_blob'] == probe['215_failed_probe_blob']
assert probe['candidate_blob'] != probe['784_qualified_probe_blob']

candidate_paths = set(git('diff', '--name-only', SEED, CANDIDATE).decode().splitlines())
receiver_paths = set(git('diff', '--name-only', SEED, RECEIVER).decode().splitlines())
overlap = sorted(candidate_paths & receiver_paths)
assert not overlap
receiver_carry = [{'path': path, 'receiver_blob': blob(RECEIVER, path),
                   'candidate_blob': blob(CANDIDATE, path),
                   'candidate_equals_seed': blob(CANDIDATE, path) == blob(SEED, path)}
                  for path in sorted(receiver_paths)
                  if path.startswith(('carr-library/src/', '.github/workflows/', 'carr-library/tests/ui/'))]
assert all(row['candidate_equals_seed'] for row in receiver_carry)

ranking_paths = ['carr-library/src/carr_library/application.py',
    'carr-library/src/carr_library/search/ranking.py']
ranking_rows = [module_row(path) for path in ranking_paths]
assert all(row['candidate_exact'] and row['receiver_exact'] for row in ranking_rows)
semantic_tree = ast.parse(raw(CANDIDATE, 'carr-library/src/carr_library/semantic.py'))
snapshot = next(node for node in semantic_tree.body if isinstance(node, ast.FunctionDef) and node.name == 'search_snapshot')
ranking_index = [arg.arg for arg in snapshot.args.kwonlyargs].index('ranking')
assert ast.literal_eval(snapshot.args.kw_defaults[ranking_index]) == 'diverse'
calls = [n for n in ast.walk(snapshot) if isinstance(n, ast.Call)]
assert any(isinstance(n.func, ast.Name) and n.func.id == 'validate_ranking' for n in calls)
ranked_calls = [ast.unparse(n.func) for n in calls
                if any(k.arg == 'ranking' and isinstance(k.value, ast.Name) and k.value.id == 'ranking' for k in n.keywords)]
assert 'search_windowed' in ranked_calls

for name, old, new, paths in [
    ('208-to-fbd-codec.diff', BASELINE, CANDIDATE, [row['path'] for row in codec_rows]),
    ('215-to-fbd-providers.diff', ANSWERS, CANDIDATE, [provider_path]),
    ('fbd-to-c0b-providers.diff', CANDIDATE, RECEIVER, [provider_path]),
    ('seed-to-fbd-research-menu.diff', SEED, CANDIDATE,
     ['carr-library/src/carr_library/ui/academic_tools.py',
      'carr-library/src/carr_library/ui/menu_localization.py', progress_path])]:
    (OUT / name).write_bytes(git('diff', '--unified=5', old, new, '--', *paths))

report = {
    'schema': 'plan6-final-composition-bounded-source-intake/1',
    'reviewer': '/root/semantic_quality',
    'recorded_at_utc': datetime.now(timezone.utc).isoformat(),
    'decision': 'REUSE_EXISTING_3702_CANDIDATE; FINITE_RECEIVER_AND_NATIVE_INTEGRATION_PENDING',
    'existing_owner': {'pr': 3702, 'lane': 'RES-11-PLAN6-INTEGRATION',
        'url': 'https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3702',
        'head': CANDIDATE, 'tree': blob(CANDIDATE, ''),
        'parents': git('show', '-s', '--format=%P', CANDIDATE).decode().strip().split(),
        'advertised_local_equivalent': '8fcf69a1fad7eaece0b1f5c7ae5e6799408ca2dc',
        'receiver_snapshot': RECEIVER, 'seed': SEED,
        'semantic_donor': SEMANTIC, 'answer_donor': ANSWERS,
        'existing_native_handoff_comment': 7556272620,
        'source_scope_review': 'No independent retrieval labels, queries or model outputs read.'},
    'prior_reviews': [identity(path) for path in (d03_path, d11_path, library_path, native_path)],
    'd03': {'decision': 'CARRY_208_FUNCTIONAL_PROOF; NO_NEW_PIPER_RUN',
        'module_count': len(d03_modules), 'ast_count': len(d03_methods),
        'modules': d03_modules, 'asts': d03_methods,
        'primary_run': 48310267248, 'primary_source': d03['tested_source'],
        'performance_claim': 'No new source timing, RSS or Windows physical/NVDA assertion.'},
    'd11': {'modules': d11_modules, 'scale_called_methods': scale_methods,
        'mixed_direct_libraryapp_methods': mixed_methods, 'material_codec_watchset': codec_rows,
        'codec_review': [
            'Ordinary save with no references still invokes exact existing seal_span; legacy version-1/single-anchor payloads are not rewritten.',
            'Version-2 primary and referenced spans remain distinct; independent topic/evidence membership, checksum and source attestors are required.',
            'Storage reopen/restore and SavedEvidenceStore get/iteration call the changed decoder and reference checks even for ordinary legacy rows.',
            'Catalog links decode the primary span, preserving source identity checks rather than counting a joined multi-edition quote.'
        ],
        'bounded_final_action': 'Run the existing 520-original mixed restoration harness once after stable accepted composition; retain all current assertions.',
        'required_existing_assertions': ['520 original assets', 'complete restored collection and library results',
            '3 immutable evidence rows', '5 byte-identical exports', 'original inputs and library physically removed',
            'source identities before/after', 'zero failed or skipped checks'],
        'prior_mixed_run': 48300912489,
        'prior_mixed_source': '3bf3b1bc724b482482dc8b26993efc850a6bf0f9',
        'no_new_50k_or_2gib_run': True,
        'limit': 'Exact direct methods alone do not prove the changed transitive evidence-codec route.'},
    'ranking': {'unchanged_shared_modules': ranking_rows,
        'ranking_options_identity': 'An import alias for carr_library.search.ranking, not a separate source file.',
        'semantic_snapshot_default': 'diverse', 'validation_present': True,
        'forwarded_calls': ranked_calls,
        'receiver_pagination_blob_to_preserve': 'e0aaf0ba409a3bec93c121f46ef3fd4f751655eb',
        'four_path_acceptance_wiring_review': 'Separate integrator review; no duplicate corpus/policy audit or inference here.'},
    'cli_native75': {'decision': 'ALL_SEVEN_BLOBS_EXACT_IN_CANDIDATE_AND_RECEIVER', 'paths': cli_rows,
        'actual_run': 48321914949,
        'historical_per_locale': {'source': 452, 'native': 53, 'speech': 13},
        'limits': 'Existing Windows EN/UK execution, not two operating systems or a new candidate run.'},
    'library_routes': {'accepted_merge': LIBRARY, 'paths': library_rows,
        'all_receiver_paths_exact_accepted': True,
        'all_original_progress_labels_retained_in_candidate': True,
        'candidate_additional_progress_labels': sorted(set(new_labels) - set(old_labels)),
        'primary_928_run': 48331101456,
        'prior_native_failures_preserved': ['392: 26 PASS / 4 FAIL', '170: 27 PASS / 3 FAIL'],
        'scope': 'Candidate requires receiver carry for extraction, pagination and profile/native helpers; no new extraction or native reimplementation.'},
    'answer_native': {'exact_answer_service_and_ui': answer_rows, 'probe': probe,
        'accepted_native_source': NATIVE, 'native_run': 48334677165, 'native_job': 148412296628,
        'primary_215_actual_model_run': 48333768624, 'primary_model_job': 148409054303,
        'first_model_authority_unchanged': True,
        'receiver_provider_delta': 'Adds only ProfileStore.preview_import/import_profiles; pre-existing local-request authority unchanged.',
        'provider_exact_called_objects': provider_rows,
        'provider_215_to_candidate_review': 'Typed audio support adds disjoint audio request/route branches and default application/json transport forwarding. LocalPlanRequest remains a local llm-only /chat/completions request, with unchanged request encoding, authority, ledger, response validation, quiet-header wait and response limit. Whole providers.py is not byte-identical.',
        'provider_changed_asts': changed_methods(provider_path, ANSWERS, CANDIDATE),
        'required_probe_action': 'Retain exact accepted784 F10 probe unless existing3703 genuine Alt+A successor becomes independently qualified; do not retain failed215 probe as accepted native proof.',
        'parallel_existing_pr3703': {'head': '17758e43e8bee47195bd308fff3cb8e729f1426a',
            'status': 'SEPARATE_OWNER; ACTUAL_ACCEPTANCE_NOT_REVIEWED_HERE'}},
    'receiver_intake': {'changed_path_intersection_from_seed': overlap,
        'source_fact': 'No file changed on both seed-to-candidate and seed-to-receiver sides at these fixed SHAs.',
        'prospective_merge_only': 'No merge tree, source commit, ref update or remote publication created by this reviewer.',
        'runtime_workflow_and_native_carry_paths': receiver_carry,
        'retain_portable_worker_settlement': 'Receiver includes accepted99c895/#3691; receive its existing blobs.'},
    'not_accepted_here': ['untouched independent retrieval quality', 'actual answer claim correctness',
        'new source performance', 'new native/NVDA execution', 'whole Plan6 DONE'],
    'activity': {'app_execution': False, 'test_suite_execution': False, 'model_inference': False,
        'ci_dispatch': False, 'remote_mutation': False, 'product_worktree_edit': False}
}
report['existing_owner']['tree'] = git('rev-parse', CANDIDATE + '^{tree}').decode().strip()
(OUT / 'fbd3702-source-intake.json').write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({'decision': report['decision'],
    'candidate': CANDIDATE, 'd03_objects': len(d03_modules), 'd03_asts': len(d03_methods),
    'd11_modules': len(d11_modules),
    'scale_methods_exact_candidate': sum(row['candidate_exact'] for row in scale_methods),
    'scale_method_count': len(scale_methods),
    'mixed_methods_exact_candidate': sum(row['candidate_exact'] for row in mixed_methods),
    'mixed_method_count': len(mixed_methods),
    'codec_modules': len(codec_rows), 'cli_native_paths': len(cli_rows),
    'receiver_carry_paths': len(receiver_carry), 'path_conflicts': len(overlap),
    'report': identity(OUT / 'fbd3702-source-intake.json')}, ensure_ascii=False))
