"""Read retained native evidence; do not launch the application or model."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import argparse
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', required=True, type=Path)
parser.add_argument('--artifact', required=True, type=Path)
parser.add_argument('--archive', required=True, type=Path)
parser.add_argument('--output', required=True, type=Path)
args = parser.parse_args()
REPO = args.source.resolve(strict=True)
COMMIT = '68fa7bfe2dccc349f7dd716a4804c95317f804a2'
PATHS = {
    'probe_sha256': 'carr-library/tests/ui/native_local_research_smoke.py',
    'provider_observer_sha256': 'carr-library/tests/ui/probe_literature_matrix_providers.py',
    'provider_validator_sha256': 'carr-library/tests/ui/native_federated_provider_smoke.py',
}
SOURCES = {
    'carr_library.research.local_answers': 'carr-library/src/carr_library/research/local_answers.py',
    'carr_library.ui.research_answers': 'carr-library/src/carr_library/ui/research_answers.py',
}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


native = args.artifact.resolve(strict=True)
assert git('rev-parse', 'HEAD').decode().strip() == COMMIT
assert (native / 'source-commit.txt').read_text().strip() == COMMIT
tree = git('rev-parse', COMMIT + ':carr-library').decode().strip()
assert (native / 'product-tree.txt').read_text().strip() == tree
assert digest(args.archive) == 'ab55bca42f418e5e5411ed7b7c2fd978856ef5f2b3d7d25348c99388de165ae5'
code = git('show', COMMIT + ':' + PATHS['provider_validator_sha256']).decode()
syntax = ast.parse(code)
functions = [node for node in syntax.body if isinstance(node, ast.FunctionDef)
             and node.name in ('require', 'validate_rows')]
assert len(functions) == 2
namespace = {}
exec(compile(ast.Module(body=functions, type_ignores=[]), PATHS['provider_validator_sha256'], 'exec'), namespace)
receipts = []
for language in ('en', 'uk'):
    path = native / ('native-' + language + '.json')
    data = json.loads(path.read_text())
    assert data['status'] == 'PASS' and not data['errors']
    assert len(data['checks']) == 113
    for key, source in PATHS.items():
        assert sha256(git('show', COMMIT + ':' + source)).hexdigest() == data[key]
    for name, source in SOURCES.items():
        assert sha256(git('show', COMMIT + ':' + source)).hexdigest() == data['source_sha256'][name]
    assert data['source_sha256']['carr_library.research.local_answers'] == '1a1554ffff40d5b6feb473a8935003bcdbc058748a551d448453b1e1203cf074'
    for provider in data['native_providers']:
        assert provider['status'] == 'PASS'
        namespace['validate_rows'](provider['targets'], provider['rows'])
    assert len(data['native_providers']) == len(data['button_key_activations']) == 11
    assert all(button['observed'] for button in data['button_key_activations'])
    assert len(data['native_menus']) == 4
    for menu in data['native_menus']:
        assert menu['opened'] and menu['closed'] and menu['selected'] == menu['target']
        assert menu['highlights'][-1] == menu['target']
        assert menu['entry_keys'] == 'F10/Home/Right by actual top-menu index/Down'
        assert any(row['in_menu'] and row['menu_owner_hwnd'] == row['owner_hwnd']
                   and row['foreground_hwnd'] == row['owner_hwnd']
                   and row['menu'] == menu['hmenu'] and menu['native_target'] in row['highlighted']
                   for row in menu['native_observations'])
    assert all(event['target_wrapper_match'] and event['top_indices'] == [4]
               for event in data['wx_menu_events'])
    assert sum(event['kind'] == 'open' for event in data['wx_menu_events']) == 4
    assert sum(event['kind'] == 'close' for event in data['wx_menu_events']) == 4
    assert data['model_transport'] == 'SYNTHETIC_NO_NETWORK'
    assert data['actual_model'] == 'NOT_RUN_BY_THIS_PROBE'
    assert data['physical_keyboard'] == data['nvda'] == 'NOT_RUN'
    receipts.append(dict(language=language, status='PASS_RETAINED_NATIVE_PROVIDER_AND_MENU_BINDINGS',
        primary_sha256=digest(path), checks=len(data['checks']), keyboard_events=len(data['keyboard_events']),
        native_menu_attempts=4, provider_observations=11, button_activations=11,
        provider_rows_revalidated_with_original_validator=True,
        source_hashes=data['source_sha256'], helper_hashes={key:data[key] for key in PATHS},
        native_scenario_seconds=data['native_scenario_seconds'],
        bounds={key:data[key] for key in ('model_transport','actual_model','windows_native','physical_keyboard','nvda')}))
report = dict(schema='carr-native-research-binding-review/1', reviewer_role='frozen-prompt-implementer; technical provenance review only', status='PASS_FOR_DECLARED_SCOPE',
    source_commit=COMMIT, product_tree=tree, run_id=48346277655, job_id=148454130541,
    artifact_id=16306765605, artifact_sha256=digest(args.archive), languages=receipts,
    first_215_native_failure_retained=True,
    limitations=['Actual Win32 simulated keyboard and UIA/MSAA providers, with synthetic no-network model transport.',
                 'No physical keyboard, spoken NVDA or actual-model claim comes from this probe.',
                 'This source-bound native result does not replace semantic adjudication of any actual-model cohort.'])
output = args.output
if output.exists():
    raise FileExistsError('Refusing to overwrite an existing review.')
output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(dict(path=str(output), sha256=digest(output), status=report['status'])))
