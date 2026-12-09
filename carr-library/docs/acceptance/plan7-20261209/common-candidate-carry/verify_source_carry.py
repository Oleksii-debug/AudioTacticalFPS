"""Read immutable Git objects for the existing Plan 7 compatibility receipt.

No product imports, tests, model execution, native execution or remote mutation.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess

REPO = Path.cwd()
PREFIX = 'carr-library/src/carr_library/'
BASE = 'fa7db4bff38ffa492e49738c36277eccc7745158'
RECEIVER = '9ff117f8f0a626cad2653d7c68cf9e674785a935'
_trees = {}
_contents = {}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def tree(ref):
    if ref not in _trees:
        rows = git('ls-tree', '-r', '-z', ref).split(b'\0')
        _trees[ref] = {row.split(b'\t', 1)[1].decode(): row.split()[2].decode()
                       for row in rows if row}
    return _trees[ref]


def read(ref, path):
    identity = tree(ref)[path]
    if identity not in _contents:
        _contents[identity] = git('cat-file', 'blob', identity)
    return _contents[identity]


def document(ref, path):
    return json.loads(read(ref, path))


def compare(paths, first, final):
    a, b = tree(first), tree(final)
    rows = [{'path': path, 'from_blob': a.get(path), 'target_blob': b.get(path),
             'unchanged': a.get(path) == b.get(path)} for path in sorted(paths)]
    return {'files': len(rows), 'unchanged': sum(row['unchanged'] for row in rows),
            'changed': [row for row in rows if not row['unchanged']]}


def node(ref, path, name):
    value = ast.parse(read(ref, PREFIX + path))
    for part in name.split('.'):
        value = next(n for n in value.body if isinstance(n, (ast.ClassDef, ast.FunctionDef,
                        ast.AsyncFunctionDef)) and n.name == part)
    return ast.dump(value, include_attributes=False)


def main():
    global REPO
    parser = argparse.ArgumentParser()
    parser.add_argument('--repository', type=Path, default=REPO)
    parser.add_argument('--target', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    REPO = args.repository.resolve()
    target = args.target
    current = tree(target)
    root = 'carr-library/docs/acceptance/plan7-20261209/'
    d03 = document(RECEIVER, 'carr-library/docs/evidence/res11-plan6-common-candidate-20261209/d03-compatibility-through-af69.json')
    original = document(RECEIVER, root + 'PR3690_GENUINE_GRAPH_CARRY.json')
    intake = document('27709914fcb092a9c3e627370e978da9ac21d2ef',
        'carr-library/docs/acceptance/res12-retained-completegraph-20261209/elected-merge-input-inventory.json')
    old_scope = document('af9095d6629855fa566d858125b61f31f973c661', root + 'common-candidate-carry/source-boundary.json')
    d15 = document(RECEIVER, root + 'd15b-source-compatibility.json')
    loaded = original['loaded_comparison']
    actual = original['execution_source']
    for row in loaded:
        assert tree(actual)[row['path']] == row['execution_blob']
        assert hashlib.sha256(read(actual, row['path'])).hexdigest() == row['execution_sha256']
    d11paths = {path for ref in (old_scope['refs']['carry570'], target)
                for path in tree(ref) if any(
                    path == PREFIX + scope or path.startswith(PREFIX + scope + '/')
                    for scope in old_scope['d11_scopes'])}
    methods = [key for key in d15['stable_authority_and_graph_methods']
               if key != 'providers.py:BudgetLedger']
    stable = {key: node(BASE, *key.split(':')) == node(target, *key.split(':'))
              for key in methods}
    stable.update({'research/span_snapshot.py:' + name:
        node(BASE, 'research/span_snapshot.py', name) == node(target, 'research/span_snapshot.py', name)
        for name in ('_encode', '_verify', 'seal_span', '_decode_snapshot')})
    provider_names = ('WindowsCredentialVault', 'CredentialVault', 'ProfileStore',
        'ProviderRequest', 'LocalPlanRequest', 'GoogleTranslationRequest',
        'LocalTranslationRequest', 'LocalContextTranslationRequest', 'QwenTranslationRequest',
        'GoogleAdvancedTranslationRequest', 'JobApproval', '_validate_llm_response',
        '_local_translation_wire', '_advanced_wire', '_decode_advanced_translation_response',
        'translation_request', '_await_local_llm_headers', 'google_oauth_credential', 'google_oauth_token')
    for name in provider_names:
        if name != 'ProviderRequest':
            stable['providers.py:' + name] = node(BASE, 'providers.py', name) == node(target, 'providers.py', name)
    for name in ('approve', 'reserve', 'complete', 'uncertain', 'report'):
        try:
            stable['providers.py:BudgetLedger.' + name] = (
                node(BASE, 'providers.py', 'BudgetLedger.' + name) ==
                node(target, 'providers.py', 'BudgetLedger.' + name))
        except StopIteration:
            pass
    a, b = (ast.parse(read(ref, PREFIX + 'audio/engines.py')) for ref in (BASE, target))
    for module in (a, b):
        module.body = [n for n in module.body if not (isinstance(n, ast.ClassDef)
                       and n.name == 'DordiaiVoicesEngine')]
    stable['audio/engines.py:entire_module_except_DordiaiVoicesEngine'] = ast.dump(a) == ast.dump(b)
    groups = {}
    for name, group in d15['unchanged_or_exact_qualified_groups'].items():
        if name in ('backup_sync_metadata', 'transcription_core', 'translation', 'ranking'):
            groups[name] = compare([x['path'] for x in group['paths']], group['donor'], target)
    expected = {
        'backup_merge.py': '82e4cdd480d89fbe6d1b045973a192dd8ff91418',
        'backup_merge_catalog.py': '6e2f205a23a173fcb56603527c8b121b321f31bc',
        'library_backup.py': '8eec429796adee793b6d52b3e8a1367277f23bf6',
        'provider_jobs.py': '4919ca560831d2fe887fac4a423ef7c78c9a1200',
        'provider_history.py': '7e330ce09496d8ce7999fdb4be8a18fabc862059',
        'provider_job_backup.py': '31792da6c06b0e335b0fe4c06e98431d9b40ff69',
        'providers.py': '4aa6ab59acaca3e1d03e2a362e1fff8c258313db',
        'provider_preferences.py': '142e98382c806d47f67f44f3674113b41edb8673',
        'provider_preference_transfer.py': '64acf662d7e2820fc151690fff28489a2d6337eb',
        'ui/ebook_reader.py': '47afdb3aa06979879e11563b9e4872a4e56b8b48',
        'ui/productivity.py': '2a5102e29ee07d6983661835e6a3cca0273fc31c',
        'ui/workspace_shell.py': '3834fb52f0d7c9416f0c0ea716543a1929c8978a',
        'audio/playback_processing.py': 'e062773610060ca7e2e5a12d7c998ae329599d3c',
    }
    exact = {PREFIX + path: {'expected': blob, 'actual': current.get(PREFIX + path),
             'match': current.get(PREFIX + path) == blob} for path, blob in expected.items()}
    for path in ('catalog/insights.py', 'research/saved_evidence.py',
                 'research/span_snapshot.py', 'storage/revisions.py'):
        expected_blob = tree('2e1a33f7dbd7fc9f29a53f22a69f52d09e859094')[PREFIX + path]
        exact[PREFIX + path] = {'expected': expected_blob, 'actual': current[PREFIX + path],
                              'match': current[PREFIX + path] == expected_blob}
    source_paths = {path for ref in (BASE, target) for path in tree(ref)
                    if path.startswith(('carr-library/src/', 'carr-library/bootstrap/'))}
    retained_scope_paths = [PREFIX + path for path in (
        'provider_audio.py', 'assistant/llm.py', 'runtime_settings.py', 'security/credentials.py',
        'incremental_backup.py', 'incremental_backup_cli.py', 'pending_backup.py',
        'backup_historical.py', 'backup_legacy_state.py', 'assistant/state.py',
        'assistant/templates.py', 'assistant/snapshots.py', 'ui/save_all.py',
        'ui/assistant_dialog.py', 'ui/desktop_app.py', 'ui/reading_desk.py',
        'ui/narration_editor.py', 'ui/incremental_backup_dialog.py', 'ui/portable_sync.py')]
    retained_scope = compare(retained_scope_paths, BASE, target)
    assert retained_scope['files'] == retained_scope['unchanged']
    report = {
        'schema': 'plan7-final-common-source-carry/1',
        'review_kind': 'immutable Git source compatibility; no product execution',
        'target': target, 'target_tree': git('rev-parse', target + '^{tree}').decode().strip(),
        'target_source_tree': git('rev-parse', target + ':carr-library/src').decode().strip(),
        'baseline': BASE, 'receiver': RECEIVER,
        'd03': compare([row['path'] for row in d03['core_blob_comparison']],
                       old_scope['refs']['qualified_scene'], target),
        'd11': compare(d11paths, old_scope['refs']['carry570'], target),
        'genuine_graph': {'execution_source': actual, 'verified_original_runtime_hashes': len(loaded),
                          **compare([row['path'] for row in loaded], actual, target)},
        'original_input_inventory': {
            'receipt_commit': '27709914fcb092a9c3e627370e978da9ac21d2ef',
            'artifact': intake['original_artifact'], 'artifact_sha256': intake['original_zip_sha256'],
            'replay_receipt_sha256': intake['primary_replay_receipt_sha256'],
            'inputs': {name: {'members': len(intake[name + '_member_sha256']),
                'namespace_members': {namespace: [path for path in intake[name + '_member_sha256']
                    if namespace in path] for namespace in ('state/provider-jobs/',
                    'api-preferences.json', 'api-preference-scope.json',
                    'remote-transcription-jobs/', 'state/merge-history/')}}
                for name in ('original', 'second')},
        },
        'd15_existing_dependency_groups': groups,
        'additional_D14AB_D15AC_source_bindings': retained_scope,
        'stable_method_AST': stable,
        'exact_qualified_postimages': exact,
        'all_production_delta_from_fa7': compare(source_paths, BASE, target)['changed'],
        'product_execution': 'NOT_RUN', 'new_native_or_model_run': False,
    }
    assert all(stable.values()), [key for key, value in stable.items() if not value]
    assert all(item['match'] for item in exact.values())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'target': target, 'source_tree': report['target_source_tree'],
        'd03': (report['d03']['files'], report['d03']['unchanged']),
        'd11': (report['d11']['files'], report['d11']['unchanged']),
        'genuine_graph': (report['genuine_graph']['files'], report['genuine_graph']['unchanged']),
        'AST_checks': len(stable), 'postimages': len(exact),
        'dependency_groups': {key: (value['files'], value['unchanged']) for key, value in groups.items()},
        'production_delta': len(report['all_production_delta_from_fa7']),
        'sha256': hashlib.sha256(args.output.read_bytes()).hexdigest()}))


if __name__ == '__main__':
    main()
