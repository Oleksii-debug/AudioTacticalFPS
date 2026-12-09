"""Finite read-only carry audit of accepted928 into merged PR3640."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).parent
REPO = ROOT.parent / 'library-routes-reconcile'
OWNER = '928c953ff5dc0547807423381952cc70c276b66d'
HEAD = '82d1152057278d415594fc4aa48992e95859f357'
RECEIVER = '1dc36873ecc8d3f612ef766e68e084461a3c273a'
MERGE = '35d8a239855318d75fc55069e481ab687f731bcb'
MERGE_RECEIVER = '99c895e454ed81dff8cc57db4132f83822c63f68'
LOCAL = '2bff4c2815a1224592a0a5d2622d4481567f04cc'
PRIOR = '75d16b4b60802ec6ea1677b7e7f8aceea1c0963e'


def git(*args):
    return subprocess.check_output(['git', '-C', str(REPO), *args])


def body(ref, path):
    return git('show', f'{ref}:{path}')


def tree(ref):
    result = {}
    for row in git('ls-tree', '-r', '-z', ref).split(b'\0'):
        if row:
            meta, name = row.decode().split('\t', 1)
            result[name] = meta
    return result


def nodes(raw):
    result = {}
    def walk(statements, prefix=''):
        for node in statements:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                name = prefix + node.name
                result[name] = node
                walk(node.body, name + '.')
    walk(ast.parse(raw).body)
    return result


def dump(node):
    return ast.dump(node, include_attributes=False)


def identity(ref, path):
    raw = body(ref, path)
    return dict(blob=git('rev-parse', f'{ref}:{path}').decode().strip(),
                sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))


trees = {ref: tree(ref) for ref in (OWNER, HEAD, RECEIVER, MERGE, MERGE_RECEIVER, LOCAL, PRIOR)}
assert git('show', '-s', '--format=%P', HEAD).decode().split() == [OWNER, RECEIVER]
assert git('show', '-s', '--format=%P', MERGE).decode().split() == [MERGE_RECEIVER, HEAD]
incoming = {p for p in set(trees[HEAD]) | set(trees[RECEIVER])
            if trees[HEAD].get(p) != trees[RECEIVER].get(p)}
received = {p for p in set(trees[MERGE_RECEIVER]) | set(trees[RECEIVER])
            if trees[MERGE_RECEIVER].get(p) != trees[RECEIVER].get(p)}
assert not incoming & received
for path in set().union(*(set(trees[r]) for r in (HEAD, MERGE_RECEIVER, MERGE))):
    expected = trees[HEAD].get(path) if path in incoming else trees[MERGE_RECEIVER].get(path)
    assert trees[MERGE].get(path) == expected, path

native_paths = [
    '.github/workflows/res15-plan6-query-topic-receiver.yml',
    'carr-library/tests/ui/native_dialog_text.py',
    'carr-library/tests/ui/probe_native_api_profile_restore.py',
    'carr-library/tests/ui/test_native_api_profile_input.py',
    'carr-library/tests/ui/probe_native_query_locale.py',
    'carr-library/tests/ui/probe_native_topic_reordering.py',
]
for path in native_paths:
    assert trees[HEAD][path] == trees[MERGE][path] == trees[OWNER][path], path

core_paths = [
    'carr-library/src/carr_library/extract/document_formats.py',
    'carr-library/src/carr_library/extract/document_formats_text.py',
    'carr-library/src/carr_library/extract/docx_ordered.py',
    'carr-library/src/carr_library/ui/advanced_search.py',
    'carr-library/src/carr_library/ui/topic_panel.py',
    'carr-library/src/carr_library/ui/progress_labels.py',
    'carr-library/src/carr_library/ui/search_result_notices.py',
]
for path in core_paths:
    assert trees[HEAD][path] == trees[MERGE][path] == trees[OWNER][path], path

search_paths = [p for p in trees[LOCAL] if p.startswith('carr-library/src/carr_library/search/')]
for path in [*search_paths, 'carr-library/src/carr_library/application.py']:
    assert trees[HEAD][path] == trees[MERGE][path] == trees[LOCAL][path], path
assert identity(MERGE, 'carr-library/src/carr_library/search/pagination.py')['blob'] == (
    'e0aaf0ba409a3bec93c121f46ef3fd4f751655eb')

ast_paths = {
    'carr-library/src/carr_library/providers.py': ['ProfileStore'],
    'carr-library/src/carr_library/ui/api_connections.py': ['show_api_connections.Dialog.import_profiles'],
}
ast_equivalence = []
for path, symbols in ast_paths.items():
    original = nodes(body(OWNER, path))
    current = nodes(body(MERGE, path))
    for symbol in symbols:
        expected = dump(original[symbol])
        assert dump(current[symbol]) == expected
        ast_equivalence.append(dict(path=path, symbol=symbol,
            normalized_ast_sha256=hashlib.sha256(expected.encode()).hexdigest()))
labels_path = 'carr-library/src/carr_library/ui/api_connection_labels.py'
def labels(ref):
    assignment, = [n for n in ast.parse(body(ref, labels_path)).body
                   if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'UK' for t in n.targets)]
    return ast.literal_eval(assignment.value)
old_labels, new_labels = labels(OWNER), labels(MERGE)
assert len(old_labels) == 88
assert all(new_labels.get(k) == v for k, v in old_labels.items())

shared = 'carr-library/src/carr_library/ui/studio_dialog_language.py'
old_shared, new_shared = nodes(body(OWNER, shared)), nodes(body(MERGE, shared))
assert dump(old_shared['accessible_caption']) == dump(new_shared['accessible_caption'])
old_translator = old_shared['dialog_translator'].body[1:]
new_translator = new_shared['dialog_translator'].body[2:]
extracted_language = new_shared['dialog_language'].body[1:-1]
assert [dump(n) for n in old_translator] == [dump(n) for n in [*extracted_language, *new_translator]]

prior_proof = json.loads((ROOT / '392-source-native-and-composition-review.json').read_text())
native75_paths = list(prior_proof['all_seven_accepted_cli_native75_blobs_preserved'])
assert len(native75_paths) == 7
for path in native75_paths:
    assert trees[MERGE][path] == trees[HEAD][path] == trees[PRIOR][path], path

assistant = 'carr-library/tests/assistant/test_library_search_pages.py'
assert dump(ast.parse(body(LOCAL, assistant))) == dump(ast.parse(body(HEAD, assistant)))
assert trees[HEAD][assistant] == trees[MERGE][assistant]
fixture = 'carr-library/tests/ui/test_api_connections_locale.py'
receiver_nodes, composed_nodes = nodes(body(RECEIVER, fixture)), nodes(body(HEAD, fixture))
for name, node in receiver_nodes.items():
    if name.startswith('test_') and '.' not in name:
        if name == 'test_real_profile_form_localizes_controls_and_keeps_literal_values':
            old_function = ast.get_source_segment(body(RECEIVER, fixture).decode(), node)
            old_expectation = 'assert len(keys) == 6 and len(set(keys)) == 6'
            new_expectation = 'assert len(keys) == 7 and len(set(keys)) == 7'
            assert old_function.count(old_expectation) == 1
            expected_function = ast.parse(old_function.replace(old_expectation, new_expectation)).body[0]
            # ast.get_source_segment excludes decorators; they remain exact separately.
            expected_function.decorator_list = node.decorator_list
            assert dump(expected_function) == dump(composed_nodes[name]), name
        else:
            assert dump(node) == dump(composed_nodes[name]), name
fixture_text = body(HEAD, fixture).decode()
assert all(repr(flag) in fixture_text for flag in ('FD_OPEN', 'FD_FILE_MUST_EXIST', 'EVT_WINDOW_DESTROY'))

owner_receipt_path = 'carr-library/docs/acceptance/res14-profile-import-928c953-20261209.json'
owner_receipt = json.loads(body(MERGE, owner_receipt_path))
assert owner_receipt['source_sha'] == OWNER and owner_receipt['run_id'] == 48331101456
assert owner_receipt['composition']['affected_cases'] == 376
assert owner_receipt['composition']['subtests'] == 50
with zipfile.ZipFile(ROOT / 'windows-928-48331101456.zip') as z:
    for index, row in enumerate(owner_receipt['profile_cases']):
        prefix = f'owned-native-cases/test_native_profile_import_kee{index}/'
        for name, expected in row['files'].items():
            assert hashlib.sha256(z.read(prefix + name)).hexdigest() == expected
    for name in ('native-profile-restore-receipt.json', 'native-profile-restore-progress.jsonl',
                 'owned-child-output.txt', 'reviewed-profiles.json', 'owned-application-profile/api-connections.json'):
        assert z.read('owned-native-cases/test_native_profile_import_keecurrent/' + name) == z.read(
            'owned-native-cases/test_native_profile_import_kee5/' + name)

proof = dict(schema=1, verdict='MERGED_PR3640_SCOPED_COMPATIBILITY_ACCEPTED',
    pr=3640, head=HEAD, head_tree=git('rev-parse', f'{HEAD}^{{tree}}').decode().strip(),
    head_parents=[OWNER, RECEIVER], merge_commit=MERGE,
    merge_tree=git('rev-parse', f'{MERGE}^{{tree}}').decode().strip(),
    merge_parents=[MERGE_RECEIVER, HEAD], merged_at='2026-12-09T15:14:17Z',
    full_merge_union=dict(pr_changed_paths=len(incoming), receiver_delta_paths=len(received),
        overlapping_changes=0, all_receiver_and_pr_contents_preserved=True),
    exact_owner_native_paths={p: identity(MERGE, p) for p in native_paths},
    exact_owner_core_paths={p: identity(MERGE, p) for p in core_paths},
    import_implementation_ast_equivalence=ast_equivalence,
    all_original_uk_labels_preserved=len(old_labels),
    shared_language_helper='accessible_caption exact; dialog_language extraction reconstructs the exact prior translator body.',
    ranking=dict(pagination_blob='e0aaf0ba409a3bec93c121f46ef3fd4f751655eb',
        complete_search_package_and_application_exact_local2bff=True,
        previous_meaningful_cases=86, proof='392-source-native-and-composition-review.json'),
    accepted_cli_native75={p: identity(MERGE, p) for p in native75_paths},
    assistant=dict(integrated_blob=identity(MERGE, assistant),
        complete_module_ast_identical_to_local21_pass=True,
        expected_ordering='Source windows in edition/segment order; relevance is local to each window. Work diversity first.',
        proof='assistant-ranking-composition-review.json',
        workflow_source_modules=48, added49th_selector='LOCAL_PRECAUTION_NOT_REQUIRED; no new publication or rerun requested'),
    owner_composition_source=dict(cases=376, passing_subtests=50,
        evidence=owner_receipt_path,
        status='Owner-reported composed source proof retained; not relabeled as an independent local execution.',
        receiver_fixture_test_functions_preserved=True,
        exact_caption_assertion_extension='Require seven distinct accelerators after adding the actual Import profiles button; all other receiver test AST is exact.',
        file_open_and_destroy_flags_preserved=True),
    primary_acceptance=dict(receipt='owner928-source-native-review.json', run=48331101456,
        source_per_os=2060, subtests_per_os=56, windows_native=30,
        original_artifact_hashes_and_all_case_file_hashes_verified=True,
        current_alias_excluded_and_verified_exact=True),
    separate_automatic_composition_run=dict(id=48333590300, source=HEAD,
        status='QUEUED_AT_REVIEW; no result substituted for owner928 primary proof'),
    historical_failures=['392/run48323061219/native26PASS4FAIL', '170/run48327838838/native27PASS3FAIL'],
    causal_limit='All six launcher grants FALSE and return grants TRUE are retained; actual focus checks pass, but causality and historical foreign PID6980 identity are not established.',
    not_claimed=['whole Plan6 DONE', 'native NVDA by this profile workflow', 'physical keyboard',
        'typed file-picker path', 'paid provider execution', 'final app build or installation'],
    remote_actions_by_this_reviewer=False,
    local2bff_status='SUPERSEDED; adopt existing merged owner composition, do not publish.')
(ROOT / 'integrated82-35d8-compatibility-review.json').write_text(
    json.dumps(proof, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({k: proof[k] for k in ('verdict', 'head', 'merge_commit', 'full_merge_union',
    'all_original_uk_labels_preserved', 'assistant', 'primary_acceptance')}, ensure_ascii=False, indent=2))
