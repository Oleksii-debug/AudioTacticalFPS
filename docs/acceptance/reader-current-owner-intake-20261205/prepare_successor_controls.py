"""Prepare the finite failed995 -> F -> G -> reviewed S -> O successor, never activate it.

The immutable fd94, EC, C and failed995 verifiers remain separate historical layers.
The exact PR-only F/G integrations are retained; future source fields remain unbound. Actual source collection, a reviewed finite source-delta
manifest, and an explicit platform routing decision are required for preparation.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import tokenize

HERE = Path(__file__).resolve().parent
BASELINE_SHA256 = 'faf069086c9d5f8419f6e14d61def885fdf4c9d54287aa933695309b48883e1d'
BASELINE = HERE / 'prepare_fd94_controls.py'
if hashlib.sha256(BASELINE.read_bytes()).hexdigest() != BASELINE_SHA256:
    raise ValueError('The retained fd94 generator changed')
_spec = importlib.util.spec_from_file_location('_immutable_fd94_controls', BASELINE)
historical = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(historical)

# Public primitive API retained for the isolated commit and real-checkout proof.
for _name in ('require', 'git', 'git_text', 'read_at', 'tree', 'required_checkout_depth',
              'digest', 'blob', 'once', 'assignment', 'value_of', 'replace_assignment',
              'body_of', 'contract_line', 'loopback_line', 'step_blocks', 'coverage',
              'BINDING', 'RUNNER', 'WORKFLOW', 'CONTROLS', 'BODY_PREFIX', 'BODY_SUFFIX',
              'PROJECT_MARKER', 'PRODUCTION_PREFIXES', 'PIN_PREFIXES', 'PIN_SUFFIXES',
              'NATIVE_BUDGET_STEP', 'INSTALLED_BUDGET_STEP', 'SOURCE_ONLY_WORKFLOW_GATE',
              'NVDA_SETUP_AFTER', 'NVDA_SETUP_BEFORE'):
    globals()[_name] = getattr(historical, _name)

EC_COMMIT = 'ec5903c2f8613d1c1b4c3f55ad05784ec645731f'
EC_TREE = '721b46cae1076a529223983162077cf61ece1f98'
EC_SOURCE = '2eddc3e96118b06758ee24a91d76ed70565a289e'
EC_SOURCE_TREE = 'a2aa21783119cdf52e2ad65226724772dd0bbeef'
PREDECESSOR = '70fb26ae2cac8bca0a3583f19dc70c360cf1db37'
PREDECESSOR_TREE = '0249b8a76da2177e10cd73dad617995e38e742a3'
INTEGRATION_WORKFLOW = '.github/workflows/res03-source-audio.yml'
INTEGRATION_WORKFLOW_BLOB = 'b2d4dd0ce56dc92fe718f32c01f66a6c23bea107'
CONTROL_BLOBS = {'.github/scripts/canonical_product_source_binding.ps1': '272c1ff0f386d16a4b0665e542bb12de96617a4a', '.github/scripts/run_canonical_focused_cohort.py': '55b96a02ef6f586c39ef7f42fa59b50179365213', '.github/workflows/resonance-owner-install.yml': '06d735e7f57e26c6aee38461d22688bfb19f231d'}
ORIGINAL_INVENTORY_SHA256 = 'ed2598e8c5cea7788216971ebd29d81d06f9544dcd031cf6342a8cb2b8cdedd3'
FINITE_SOURCE_PATHS = frozenset((
    'carr-library/src/carr_library/assistant/service.py',
    'carr-library/tests/assistant/test_res06_artifact_receipts.py',
    'carr-library/tests/assistant/test_res06_cross_receipt.py',
    'carr-library/tests/reader/test_res02_desk_admission.py',
))
REQUIRED_SOURCE_PATHS = FINITE_SOURCE_PATHS
CROSS_MODULE = 'tests/assistant/test_res06_cross_receipt.py'
# Already served by the inherited installed integrity route; outside the 318 collection.
READER_MODULE = 'tests/reader/test_res02_desk_admission.py'
READER_BEFORE = 'c4a752f5f98cb64c67e2177ab4b0d8cf11298a58'
READER_AFTER = '3cb27ed6d75e744f0026d1299a78d5dfae654b6f'
SOURCE_JOBS2_REVIEW_SHA256 = 'a5bbb7228bd2d8dd20c98e2b20e8fa7b9009f12a887aad268e836533bbc40fe9'
FINITE_POSIX_MODULES = (
    'tests/assistant/test_res06_artifact_receipts.py',
    'tests/assistant/test_res09_argos_installed_evidence.py',
    CROSS_MODULE,
)
ARGOS_MODULE = FINITE_POSIX_MODULES[1]
PREFIX_MARKER = "prefixes = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')\n"
HISTORY_MARKER = 'history = verify_integration_history()\n'


FAILED_995 = '995dfdb74761146a0601be25c520ddd82dd0987b'
FAILED_995_TREE = '0b4890ec8ac9c20f775f5ca030e3ea9c9bb91f7b'
FAILED_995_SOURCE = '64bbc03bdecf9461c4376dfb1c5540489fb3c1c5'
FAILED_995_SOURCE_TREE = 'b5c6bd9d48679c78bb154c91497cf2d71dc5b471'
FIXTURE_CHILD = '980addec8fd351c1b2bb7957b5e9a402676b35c0'
FIXTURE_CHILD_TREE = 'f9c4405cae1dfd3fd416c9e172e9522447af8d4b'
FIXTURE_PATH = 'carr-library/tests/packaging/test_full_bundle_evidence.py'
FIXTURE_BLOB = '35246069ae9a22f3b0d409af211607af82b8744a'
BUDGET_WORKFLOW = '.github/workflows/carr-audio.yml'
BUDGET_WORKFLOW_BLOB = 'fb41045e4ce4f6926d236a6f533bfaf8ad24c291'


def renamed(source, changes):
    """Rename Python identifiers only; never modify a literal or Git reference."""
    return tokenize.untokenize([
        token._replace(string=changes.get(token.string, token.string))
        if token.type == tokenize.NAME else token
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
    ])


def original_inventory():
    raw = (HERE / '995-original-inventory.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest() == ORIGINAL_INVENTORY_SHA256,
            'Original995 source collection changed')
    value = json.loads(raw)
    require(value['source'] == FAILED_995_SOURCE and value['source_tree'] == FAILED_995_SOURCE_TREE
            and value['phase'] == 'COLLECT_ONLY' and value['exit_code'] == 0,
            'Original995 collection identity changed')
    require(len(value['requested_modules']) == 317 and len(value['nodes']) == 12686
            and value['nodes'] == sorted(set(value['nodes']))
            and digest(value['nodes']) == value['nodes_sha256'], 'Original inventory identities changed')
    return value


def predecessor_inputs(repo):
    require(git_text(repo, 'rev-parse', FAILED_995 + '^{tree}') == FAILED_995_TREE,
            'Exact failed995 root tree changed')
    require(git_text(repo, 'show', '-s', '--format=%P', FAILED_995).split() == [FAILED_995_SOURCE],
            'Exact failed995 source parent changed')
    files = {path: read_at(repo, FAILED_995, path) for path in CONTROLS}
    require({path: blob(raw.encode()) for path, raw in files.items()} == CONTROL_BLOBS,
            'Exact failed995 control bytes changed')
    body = body_of(files[BINDING])
    config = value_of(body, 'CONFIG')
    require(config['source_commit'] == FAILED_995_SOURCE
            and config['source_tree'] == FAILED_995_SOURCE_TREE
            and config['checkout_depth'] == required_checkout_depth(repo, FAILED_995) == 16,
            'Actual995 source/depth binding changed')
    source_tree, owner_tree = tree(repo, FAILED_995_SOURCE), tree(repo, FAILED_995)
    require(set(source_tree) == set(owner_tree) and
            {path for path in source_tree if source_tree[path] != owner_tree[path]} == set(CONTROLS),
            'Historical995 is not an exact three-control child')
    original = original_inventory()
    require(original['module_blobs'] == {m: owner_tree['carr-library/' + m]
                                        for m in original['requested_modules']},
            'Original collection modules do not match995')
    return files, body, config, original


def historical_components(body):
    """Retain all fd94/EC/C layers and bind the complete former active995 block."""
    runtime = body.index(PROJECT_MARKER)
    fd = body.index('def verify_predecessor_history():\n', runtime)
    active = body.index(HISTORY_MARKER, fd)
    end = body.index(PREFIX_MARKER, active)
    rename = {'CONFIG': 'HISTORICAL_995_CONFIG',
              'transform_ec_successor_workflow': 'transform_failed995_workflow',
              'FINITE_CURRENT_SOURCE_PATHS': 'HISTORICAL_995_SOURCE_PATHS'}
    prefix = renamed(body[:runtime], rename)
    support = body[runtime:fd]
    older_functions = renamed(body[fd:active], rename)
    require('CONFIG' not in {t.string for t in tokenize.generate_tokens(io.StringIO(older_functions).readline)
                             if t.type == tokenize.NAME}, 'Historical verifier sees new outer CONFIG')
    segment = renamed(body[active:end], rename)
    segment = once(segment, "current = os.environ['GITHUB_SHA']\n", 'current = ' + repr(FAILED_995) + '\n')
    segment = once(segment,
        "assert re.fullmatch('[0-9a-f]{40}', current) and git('rev-parse', 'HEAD') == current\n",
        "assert re.fullmatch('[0-9a-f]{40}', current)\n"
        "assert git('rev-parse', current + '^{tree}') == " + repr(FAILED_995_TREE) + '\n')
    segment = once(segment, "git('rev-parse', 'HEAD^')", "git('rev-parse', current + '^')")
    segment = once(segment, "git('show', '-s', '--format=%P', 'HEAD')", "git('show', '-s', '--format=%P', current)")
    segment = once(segment, "tree('HEAD')", 'tree(current)')
    segment = once(segment, "owner_actual = source_bytes(root / WORKFLOW_PATH).decode('utf-8')",
        "owner_actual = subprocess.check_output(['git', 'show', current + ':' + WORKFLOW_PATH], cwd=root).decode('utf-8')")
    require("'HEAD'" not in segment and 'os.environ' not in segment,
            'Historical995 layer must use explicit immutable Git lookups')
    segment += """assert {path: actual[path] for path in CONTROL_PATHS} == FAILED995_CONTROL_BLOBS
historical_production = {path: value for path, value in actual.items()
    if path.startswith(('carr-library/src/carr_library/', 'carr-library/bootstrap/'))}
assert len(historical_production) == HISTORICAL_995_CONFIG['production_files']
assert sum(path.endswith('.py') for path in historical_production) == HISTORICAL_995_CONFIG['production_python_files']
historical_pin_prefixes = ('carr-library/src/carr_library/', 'carr-library/bootstrap/',
    'carr-library/scripts/', 'carr-library/tests/', 'carr-library/packaging/')
historical_pin_suffixes = ('.py', '.json', '.lock', '.toml', '.in', '.c', '.h', '.rc', '.cmd', '.sql', '.txt')
historical_pins = {path: value for path, value in actual.items()
    if path in CONTROL_PATHS or path in ('carr-library/pyproject.toml', 'carr-library/MANIFEST.in')
    or (path.startswith(historical_pin_prefixes) and path.endswith(historical_pin_suffixes))}
assert len(historical_pins) == HISTORICAL_995_CONFIG['source_pin_count']
return {**history, 'failed995_source_correction_delta': source_correction_delta,
    'failed995_source_commit': source, 'failed995_producer_commit': current,
    'failed995_producer_tree': git('rev-parse', current + '^{tree}'),
    'failed995_control_blobs': FAILED995_CONTROL_BLOBS,
    'failed995_workflow_sha256': hashlib.sha256(owner_actual.encode('utf-8')).hexdigest(),
    'failed995_noncontrol_source_map_sha256': unchanged_digest,
    'failed995_actual_outcome': 'FAIL_RUN47535188244_JOB145720912146'}
"""
    function = 'def verify_failed995_history():\n' + ''.join('    ' + line if line.strip() else line
                                                        for line in segment.splitlines(True)) + '\n\n'
    return prefix, support, older_functions, function, body[end:]


PR_INTEGRATION_HISTORY = "def verify_pr_successor_history():\n    history = verify_failed995_history()\n    current = FIXTURE_CHILD\n    assert git('rev-parse', current + '^{tree}') == FIXTURE_CHILD_TREE\n    assert git('show', '-s', '--format=%P', current).split() == [FAILED995_COMMIT]\n    before, after = tree(FAILED995_COMMIT), tree(current)\n    assert set(before) == set(after)\n    delta = {p: {'before': before[p], 'after': after[p]} for p in sorted(after) if before[p] != after[p]}\n    assert list(delta) == [FIXTURE_PATH] and delta[FIXTURE_PATH]['after'] == FIXTURE_BLOB\n    assert {p: after[p] for p in CONTROL_PATHS} == FAILED995_CONTROL_BLOBS\n    prefixes = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')\n    assert {p: v for p, v in before.items() if p.startswith(prefixes)} == {p: v for p, v in after.items() if p.startswith(prefixes)}\n    fixture_record = {'commit': current, 'tree': FIXTURE_CHILD_TREE, 'parents': [FAILED995_COMMIT],\n        'role': 'PR_ONLY_TEST_FIXTURE_INTEGRATION_NOT_CANONICAL_OWNER',\n        'product_tree': git('rev-parse', current + ':carr-library')}\n    current = BUDGET_CHILD\n    assert git('rev-parse', current + '^{tree}') == BUDGET_CHILD_TREE\n    assert git('show', '-s', '--format=%P', current).split() == [FIXTURE_CHILD]\n    before, after = tree(FIXTURE_CHILD), tree(current)\n    assert set(before) == set(after)\n    budget_delta = {p: {'before': before[p], 'after': after[p]} for p in sorted(after) if before[p] != after[p]}\n    assert list(budget_delta) == [BUDGET_WORKFLOW] and budget_delta[BUDGET_WORKFLOW]['after'] == BUDGET_WORKFLOW_BLOB\n    assert {p: after[p] for p in CONTROL_PATHS} == FAILED995_CONTROL_BLOBS\n    assert git('rev-parse', current + ':carr-library') == fixture_record['product_tree']\n    old = subprocess.check_output(['git', 'show', FIXTURE_CHILD + ':' + BUDGET_WORKFLOW], cwd=root).decode('utf-8')\n    new = subprocess.check_output(['git', 'show', current + ':' + BUDGET_WORKFLOW], cwd=root).decode('utf-8')\n    assert once(old, '    timeout-minutes: 90\\n', '    timeout-minutes: 180\\n') == new\n    return {**history, 'fixture_integration_child': fixture_record, 'fixture_integration_delta': delta,\n        'budget_integration_child': {'commit': current, 'tree': BUDGET_CHILD_TREE, 'parents': [FIXTURE_CHILD],\n            'role': 'PR_ONLY_STUDIO_AGGREGATE_INTEGRATION_NOT_CANONICAL_OWNER',\n            'product_tree': fixture_record['product_tree']}, 'budget_integration_delta': budget_delta}\n\n\n"


def readonly_history_review(repo, files=None, body=None):
    if files is None:
        files, body, _, _ = predecessor_inputs(repo)
    prefix, _, older_functions, failed_function, _ = historical_components(body)
    namespace = {'__name__': '_explicit_failed995_history_review'}
    exec(compile(prefix, '<retained-historical-pure-recipes>', 'exec'), namespace)
    namespace.update(root=repo, FAILED995_COMMIT=FAILED_995, FAILED995_TREE=FAILED_995_TREE,
        FAILED995_CONTROL_BLOBS=CONTROL_BLOBS, FIXTURE_CHILD=FIXTURE_CHILD, FIXTURE_CHILD_TREE=FIXTURE_CHILD_TREE,
        FIXTURE_PATH=FIXTURE_PATH, FIXTURE_BLOB=FIXTURE_BLOB, BUDGET_CHILD=PREDECESSOR,
        BUDGET_CHILD_TREE=PREDECESSOR_TREE, BUDGET_WORKFLOW=BUDGET_WORKFLOW, BUDGET_WORKFLOW_BLOB=BUDGET_WORKFLOW_BLOB,
        git=lambda *args: git_text(repo, *args), tree=lambda ref: tree(repo, ref))
    exec(compile(older_functions + failed_function + PR_INTEGRATION_HISTORY,
                 '<explicit-fd94-ec-c-995-f-g-history>', 'exec'), namespace)
    result = namespace['verify_pr_successor_history']()
    require(result['failed995_producer_commit'] == FAILED_995
            and result['failed995_source_commit'] == FAILED_995_SOURCE
            and result['budget_integration_child']['commit'] == PREDECESSOR,
            'Historical995/PR integration receipt mismatch')
    return result


def require_reader_fixture(before, after):
    path = 'carr-library/' + READER_MODULE
    require((before.get(path), after.get(path)) == (READER_BEFORE, READER_AFTER),
            'Only the exact qualified Reader fixture correction is admitted')


def validate_source_delta(repo, source, manifest_path):
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw)
    require(manifest.get('schema') == 'resonance.995-source-delta/1'
            and manifest.get('base') == PREDECESSOR and manifest.get('source') == source,
            'Finite reviewed delta manifest identity differs')
    before, after = tree(repo, PREDECESSOR), tree(repo, source)
    require_reader_fixture(before, after)
    require(set(before) == set(after), 'This finite repair must retain the complete source path inventory')
    delta = {p: {'before': before[p], 'after': after[p]} for p in sorted(after) if before[p] != after[p]}
    require(set(delta) == REQUIRED_SOURCE_PATHS
            and any(p.startswith('carr-library/src/carr_library/') for p in delta),
            'Only the reviewed native acceptance correction is admitted; fixture-only/no-op repairs refuse')
    require(delta == manifest.get('delta'), 'Actual source bytes differ from the independently reviewed manifest')
    require(not set(delta).intersection(CONTROLS)
            and {p: after[p] for p in CONTROLS} == CONTROL_BLOBS,
            'S must inherit all three failed995 controls byte-for-byte')
    return before, after, delta, hashlib.sha256(raw).hexdigest()


def planned_modules(repo, source, modules=None, workflow=None, extra_modules=()):
    require(not extra_modules, 'No optional feature/module intake is admitted by this finite repair')
    original = original_inventory()
    before, after = tree(repo, PREDECESSOR), tree(repo, source)
    require_reader_fixture(before, after)
    changed = sorted(p.removeprefix('carr-library/') for p in after
        if p.startswith('carr-library/tests/') and p.endswith('.py')
        and Path(p).name.startswith('test_') and before.get(p) != after[p])
    needed = sorted(set(original['requested_modules']) | {CROSS_MODULE})
    require(len(needed) == 318 and CROSS_MODULE not in original['requested_modules'],
            'Finite cross-receipt whole-module addition changed')
    require(changed == ['tests/assistant/test_res06_artifact_receipts.py', CROSS_MODULE, READER_MODULE],
            'Only the reviewed two test changes and exact qualified Reader fixture are admitted')
    return [CROSS_MODULE], needed, changed


NEXT_TRANSFORM = 'def transform_995_successor_workflow(previous, reverse=False):\n    """Retain every selector/budget; add cross17, source jobs2 and actual depth20."""\n    old, new = HISTORICAL_995_CONFIG, CONFIG\n    for key in (\'cohort_cases\', \'installed_python_files\', \'production_files\', \'production_python_files\'):\n        assert old[key] == new[key]\n    module = \'tests/assistant/test_res06_cross_receipt.py\'\n    assert new[\'added_contract_modules\'] == [module]\n    assert new[\'contract_additions\'] == {\'source\': [module], \'installed\': [module]}\n    assert new[\'source_ordinary_jobs\'] == 2\n    result = previous\n    for mode in (\'source\', \'installed\'):\n        suffix = "Tee-Object \'owner-install-results/" + mode + "-contracts.txt\'"\n        lines = [line for line in result.splitlines(True) if suffix in line]\n        assert len(lines) == 1\n        current_line = lines[0]\n        assert current_line.split().count(module) == int(reverse)\n        before = \' 2>&1 | Tee-Object \'\n        after = \' \' + module + before\n        updated = once(current_line, after if reverse else before, before if reverse else after)\n        if mode == \'source\':\n            before = \'python -B scripts/ci_check.py \'\n            after = \'python -B scripts/ci_check.py --jobs 2 \'\n            assert current_line.split().count(\'--jobs\') == int(reverse)\n            updated = once(updated, after if reverse else before, before if reverse else after)\n        result = once(result, current_line, updated)\n    before = \'          fetch-depth: \' + str(old[\'checkout_depth\']) + \'\\n\'\n    after = \'          fetch-depth: \' + str(new[\'checkout_depth\']) + \'\\n\'\n    result = once(result, after if reverse else before, before if reverse else after)\n    assert result.count(\'      - name: Qualify SAPI voice identity against real prepared Windows audio\\n        timeout-minutes: 20\\n\') == 1\n    assert result.count(\'      - name: Exercise installed native desktop and real local runtime with egress blocked\\n        timeout-minutes: 90\\n\') == 1\n    assert result.count(\'    timeout-minutes: 240\\n\') == 1\n    assert sum(line.startswith(\'      - \') for line in result.splitlines()) == 23\n    return result\n\n\n'

OUTER_HISTORY = "history = verify_pr_successor_history()\ncurrent = os.environ['GITHUB_SHA']\nsource = CONFIG['source_commit']\nassert re.fullmatch('[0-9a-f]{40}', current) and git('rev-parse', 'HEAD') == current\nassert isinstance(source, str) and re.fullmatch('[0-9a-f]{40}', source)\nassert git('rev-parse', 'HEAD^') == source\nassert git('show', '-s', '--format=%P', 'HEAD').split() == [source]\nassert git('rev-parse', source + '^{tree}') == CONFIG['source_tree']\nassert git('show', '-s', '--format=%P', source).split() == CONFIG['source_parents']\nprevious_owner = CONFIG['previous_owner']\nassert previous_owner['commit'] == FAILED995_COMMIT and previous_owner['tree'] == FAILED995_TREE\nassert CONFIG['source_parents'] == [BUDGET_CHILD]\nassert CONFIG['source_predecessor'] == history['budget_integration_child']\nassert len(CONFIG['source_chain']) == 14\nassert CONFIG['source_chain'] == HISTORICAL_995_CONFIG['source_chain'] + [\n    {'commit': FAILED995_COMMIT, 'tree': FAILED995_TREE, 'parents': [HISTORICAL_995_CONFIG['source_commit']]},\n    {'commit': FIXTURE_CHILD, 'tree': FIXTURE_CHILD_TREE, 'parents': [FAILED995_COMMIT]},\n    {'commit': BUDGET_CHILD, 'tree': BUDGET_CHILD_TREE, 'parents': [FIXTURE_CHILD]},\n    {'commit': source, 'tree': CONFIG['source_tree'], 'parents': [BUDGET_CHILD]}]\nassert CONFIG['lineage_anchor'] == HISTORICAL_995_CONFIG['lineage_anchor']\nsource_predecessor = CONFIG['lineage_anchor']['commit']\nfor revision in CONFIG['source_chain']:\n    assert revision['parents'] == [source_predecessor]\n    assert git('show', '-s', '--format=%P', revision['commit']).split() == revision['parents']\n    assert git('rev-parse', revision['commit'] + '^{tree}') == revision['tree']\n    source_predecessor = revision['commit']\nassert source_predecessor == source\nassert git('rev-parse', previous_owner['commit'] + ':carr-library') == previous_owner['product_tree']\nassert git('rev-parse', source + ':carr-library') == CONFIG['product_tree']\npredecessor = tree(BUDGET_CHILD)\nactual, original = tree('HEAD'), tree(source)\nassert set(predecessor) == set(original)\nsource_correction_delta = {name: {'before': predecessor[name], 'after': original[name]}\n    for name in sorted(original) if original[name] != predecessor[name]}\nassert source_correction_delta == CONFIG['source_correction_delta']\nassert set(source_correction_delta) == set(FINITE_CURRENT_SOURCE_PATHS)\nassert not set(source_correction_delta) & set(CONTROL_PATHS)\nassert {path: original[path] for path in CONTROL_PATHS} == FAILED995_CONTROL_BLOBS\nassert len(actual) == len(original) == CONFIG['source_file_count']\nassert set(actual) == set(original)\nassert {path for path in actual if actual[path] != original[path]} == set(CONTROL_PATHS)\nunchanged = [[path, actual[path]] for path in sorted(actual) if path not in CONTROL_PATHS]\nassert unchanged == [[path, original[path]] for path in sorted(original) if path not in CONTROL_PATHS]\nunchanged_digest = hashlib.sha256(json.dumps(unchanged, ensure_ascii=True,\n    separators=(',', ':')).encode('ascii')).hexdigest()\nassert unchanged_digest == CONFIG['noncontrol_source_map_sha256']\nowner_original = subprocess.check_output(['git', 'show', source + ':' + WORKFLOW_PATH], cwd=root).decode('utf-8')\npredecessor_workflow = subprocess.check_output(['git', 'show', FAILED995_COMMIT + ':' + WORKFLOW_PATH], cwd=root).decode('utf-8')\nassert owner_original == predecessor_workflow\nowner_expected = transform_995_successor_workflow(owner_original)\nassert transform_995_successor_workflow(owner_expected, reverse=True) == owner_original\nowner_actual = source_bytes(root / WORKFLOW_PATH).decode('utf-8')\nassert owner_actual == owner_expected\nassert sum(line.startswith('      - ') for line in owner_actual.splitlines()) == 23\nassert len(owner_actual.encode('utf-8')) < 500000\nsuccessor_delta = history['source_successor_delta']\ncorrection_delta = history['observed_ci_correction_delta']\nprevious_product = history['previous_qualified_product']\nprevious_source_correction_delta = history['ec_source_correction_delta']\nprior_control = previous_owner\n\n"


def build_binding(old_body, config):
    prefix, support, older_functions, failed_function, suffix = historical_components(old_body)
    constants = ('FAILED995_COMMIT = ' + repr(FAILED_995) + '\nFAILED995_TREE = ' + repr(FAILED_995_TREE)
        + '\nFAILED995_CONTROL_BLOBS = ' + repr(CONTROL_BLOBS)
        + '\nFIXTURE_CHILD = ' + repr(FIXTURE_CHILD) + '\nFIXTURE_CHILD_TREE = ' + repr(FIXTURE_CHILD_TREE)
        + '\nFIXTURE_PATH = ' + repr(FIXTURE_PATH) + '\nFIXTURE_BLOB = ' + repr(FIXTURE_BLOB)
        + '\nBUDGET_CHILD = ' + repr(PREDECESSOR) + '\nBUDGET_CHILD_TREE = ' + repr(PREDECESSOR_TREE)
        + '\nBUDGET_WORKFLOW = ' + repr(BUDGET_WORKFLOW) + '\nBUDGET_WORKFLOW_BLOB = ' + repr(BUDGET_WORKFLOW_BLOB)
        + '\nFINITE_CURRENT_SOURCE_PATHS = ' + repr(tuple(sorted(FINITE_SOURCE_PATHS))) + '\n'
        + 'CONFIG = json.loads(' + repr(json.dumps(config, separators=(',', ':'))) + ')\n\n')
    suffix = once(suffix, "    'failed_ec_job': 145693005138,\n",
        "    'failed_ec_job': 145693005138,\n"
        "    'failed_995_run': 47535188244, 'failed_995_job': 145720912146,\n"
        "    'failed_995_history': history['failed995_source_correction_delta'],\n"
        "    'fixture_integration_child': history['fixture_integration_child'],\n"
        "    'budget_integration_child': history['budget_integration_child'],\n")
    result = prefix + constants + NEXT_TRANSFORM + support + older_functions + failed_function + PR_INTEGRATION_HISTORY + OUTER_HISTORY + suffix
    compile(result, BINDING + ':embedded-python', 'exec', dont_inherit=True)
    return BODY_PREFIX + result + BODY_SUFFIX


def build_runner(old_runner, config, source_tree, nodes, old_inventory):
    modules = value_of(old_runner, 'MODULES')
    focused = sorted(n for n in nodes if n.split('::')[0] in modules)
    old_focused = sorted(n for n in old_inventory['nodes'] if n.split('::')[0] in modules)
    require(focused == old_focused and len(focused) == 3441,
            'This finite repair may not change or drop the complete ec focused3441 selection')
    require(modules == {m: source_tree['carr-library/' + m] for m in modules},
            'A protected focused module unexpectedly changed in this finite repair')
    runner = replace_assignment(old_runner, 'PRODUCT', config['source_commit'])
    runner = replace_assignment(runner, 'PRODUCT_TREE', config['source_tree'])
    for name, value in (('EXPECTED_PRODUCTION_FILES', config['production_files']),
                        ('EXPECTED_PRODUCTION_PYTHON_FILES', config['production_python_files']),
                        ('EXPECTED_INSTALLED_PYTHON_FILES', config['installed_python_files'])):
        require(value_of(runner, name) == value, 'Finite repair changed an original production path count')
    # All actual test, timeout, outcome, byte, wheel, and identity guard code stays
    # byte-identical. Only the two immutable source identity literals change.
    inverse = replace_assignment(replace_assignment(runner, 'PRODUCT', value_of(old_runner, 'PRODUCT')),
                                 'PRODUCT_TREE', value_of(old_runner, 'PRODUCT_TREE'))
    require(inverse == old_runner, 'Runner changed outside its two source identity literals')
    compile(runner, RUNNER, 'exec', dont_inherit=True)
    require(len(runner.encode()) <= 128 * 1024, 'Runner exceeds unchanged self-read limit')
    return runner, value_of(old_runner, 'CASE_RETENTION')


def module_tokens(line):
    return [word for word in line.split() if word.endswith('.py')
            and (word.startswith('tests/') or word in historical.REQUIRED_SCRIPT_CONTRACTS)]


def prepare(repo, source, inventory_path, output, extra_modules=(), *, reviewed_source_delta,
            windows_posix_only_modules):
    require(re.fullmatch(r'[0-9a-f]{40}', source) is not None, 'Explicit immutable source commit required')
    require(git_text(repo, 'show', '-s', '--format=%P', source).split() == [PREDECESSOR],
            'New S must have only the exact current PR integration G as parent')
    require(not output.exists(), 'Choose a fresh output directory')
    excluded = sorted(set(windows_posix_only_modules))
    require(len(excluded) == len(windows_posix_only_modules) and excluded == [ARGOS_MODULE], 'Explicit finite POSIX routing decision required')
    files, body, prior_config, original = predecessor_inputs(repo)
    history = readonly_history_review(repo, files, body)
    before, after, delta, delta_sha = validate_source_delta(repo, source, reviewed_source_delta)
    added, needed, changed = planned_modules(repo, source, extra_modules=extra_modules)
    require(not set(excluded) & set(value_of(files[RUNNER], 'MODULES')),
            'Platform routing must not change the protected69 focused modules')
    driver = 'carr-library/scripts/ci_check.py'
    require(after[driver] == before[driver] == value_of(files[RUNNER], 'DRIVER_BLOB'),
            'The original strict per-module driver must remain byte-identical')
    raw_inventory = inventory_path.read_bytes()
    inventory = json.loads(raw_inventory)
    require(inventory['schema'] == 'resonance.control-source-collection/1'
            and inventory['phase'] == 'COLLECT_ONLY' and inventory['exit_code'] == 0,
            'Successful actual collection is required')
    require(inventory['source'] == source
            and inventory['source_tree'] == git_text(repo, 'rev-parse', source + '^{tree}'),
            'Actual collection binds another source')
    require(inventory['source_bytes_before'] == inventory['source_bytes_after'] == 'MATCH_GIT_TREE',
            'Actual collection source bytes were not admitted')
    require(inventory['requested_modules'] == needed and inventory['added_contract_modules'] == added
            and inventory['changed_test_modules'] == changed, 'Collection/planner disagreement')
    require(inventory['module_blobs'] == {m: after['carr-library/' + m] for m in needed},
            'Collection module blobs mismatch')
    nodes = inventory['nodes']
    require(nodes == sorted(set(nodes)) and digest(nodes) == inventory['nodes_sha256'], 'Node identity mismatch')
    retained = set(original['nodes'])
    added_nodes = sorted(set(nodes) - retained)
    require(retained <= set(nodes) and len(nodes) == 12703
            and len(added_nodes) == 17 and all(n.startswith(CROSS_MODULE + '::') for n in added_nodes),
            'Finite correction must retain every original12686 ID and add exactly whole cross17')
    require(inventory['module_counts'] == dict(sorted(Counter(n.split('::')[0] for n in nodes).items())),
            'Actual module case counts mismatch')
    log = (inventory_path.parent / inventory['log']['filename']).read_bytes()
    require(len(log) == inventory['log']['bytes'] and hashlib.sha256(log).hexdigest() == inventory['log']['sha256'],
            'Original actual collection log is absent or changed')
    source_only = historical.source_only_inventory_inputs(inventory, inventory_path, after)
    require(source_only == prior_config['source_only_contracts'], 'External diagnostic33 identities changed')
    production = {p:v for p,v in after.items() if p.startswith(PRODUCTION_PREFIXES)}
    require(set(production) == {p for p in before if p.startswith(PRODUCTION_PREFIXES)},
            'Finite repair changed the production payload path inventory')
    pins = {p:v for p,v in after.items() if p in CONTROLS or p in ('carr-library/pyproject.toml','carr-library/MANIFEST.in')
            or (p.startswith(PIN_PREFIXES) and p.endswith(PIN_SUFFIXES))}
    focused_modules = value_of(files[RUNNER], 'MODULES')
    focused = sorted(n for n in nodes if n.split('::')[0] in focused_modules)
    config = dict(prior_config)
    config.update(source_commit=source, source_tree=inventory['source_tree'],
        product_tree=git_text(repo, 'rev-parse', source + ':carr-library'), source_parents=[PREDECESSOR],
        source_predecessor=history['budget_integration_child'],
        previous_owner={'commit':FAILED_995,'tree':FAILED_995_TREE,
                        'product_tree':git_text(repo, 'rev-parse', FAILED_995 + ':carr-library')},
        source_chain=prior_config['source_chain'] + [
            {'commit':FAILED_995,'tree':FAILED_995_TREE,'parents':[FAILED_995_SOURCE]},
            {'commit':FIXTURE_CHILD,'tree':FIXTURE_CHILD_TREE,'parents':[FAILED_995]},
            {'commit':PREDECESSOR,'tree':PREDECESSOR_TREE,'parents':[FIXTURE_CHILD]},
            {'commit':source,'tree':inventory['source_tree'],'parents':[PREDECESSOR]}],
        previous_control_blobs=CONTROL_BLOBS, source_correction_delta=delta,
        source_correction_manifest_sha256=delta_sha, added_files=[], source_file_count=len(after),
        noncontrol_source_map_sha256=digest([[p,after[p]] for p in sorted(after) if p not in CONTROLS]),
        production_files=len(production),production_python_files=sum(p.endswith('.py') for p in production),
        source_pin_count=len(pins),cohort_cases=len(focused),
        checkout_depth=required_checkout_depth(repo, source, additional_control_child=True),
        coverage_candidate_modules=added,added_contract_modules=added,
        retained_ec_contract_modules=prior_config['retained_ec_contract_modules'],
        contract_additions={mode:[CROSS_MODULE] for mode in ('source','installed')},
        source_ordinary_jobs=2, source_ordinary_jobs_review_sha256=SOURCE_JOBS2_REVIEW_SHA256,
        loopback_contract_additions={mode:[] for mode in ('source','installed')},
        windows_posix_only_modules=excluded,
        host_posix_qualification_modules=list(FINITE_POSIX_MODULES),
        ec_contract_lines=prior_config['ec_contract_lines'],
        source_only_contracts=source_only,
        source_only_input_blobs={p:after[p] for p in historical.SOURCE_EXTERNAL_SCRIPT_PATHS},
        source_collection={'sha256':hashlib.sha256(raw_inventory).hexdigest(),
            'nodes_sha256':inventory['nodes_sha256'],'focused_nodes_sha256':digest(focused),'phase':'COLLECT_ONLY',
            'retained_ec_inventory_sha256':prior_config['source_collection']['retained_ec_inventory_sha256'],
            'retained_995_inventory_sha256':ORIGINAL_INVENTORY_SHA256})
    require(config['checkout_depth'] == prior_config['checkout_depth'] + 4 == 20,
            'Actual complete straight ancestry requires depth20')
    config['reviewed_installed_aggregate'] = dict(prior_config['reviewed_installed_aggregate'])
    binding = build_binding(body, config)
    runner, retention = build_runner(files[RUNNER], config, after, nodes, original)
    namespace = {}
    exec(compile(body_of(binding).split(PROJECT_MARKER,1)[0], '<pure-ec-successor-recipes>', 'exec'),namespace)
    workflow = namespace['transform_995_successor_workflow'](files[WORKFLOW])
    require(namespace['transform_995_successor_workflow'](workflow,reverse=True) == files[WORKFLOW],
            'Workflow does not invert exactly to failed995')
    require([b.splitlines()[0] for b in step_blocks(workflow)] == [b.splitlines()[0] for b in step_blocks(files[WORKFLOW])],
            'Original23 step names/order changed')
    for mode in ('source','installed'):
        old = module_tokens(contract_line(files[WORKFLOW],mode)); new = module_tokens(contract_line(workflow,mode))
        require(new == old + [CROSS_MODULE], 'Original ordinary selector order changed beyond whole cross17')
        require(loopback_line(workflow,mode) == loopback_line(files[WORKFLOW],mode), 'Loopback route changed')
        require(not any(m in workflow for m in excluded), 'A POSIX-only module remains in a Windows route')
    artifacts = {BINDING:binding,RUNNER:runner,WORKFLOW:workflow}
    output.mkdir(parents=True)
    for path,text in artifacts.items():
        destination=output/path;destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(text.encode())
    receipt={'schema':'resonance.successor-control-preparation/2','status':'PREPARED_NOT_ACTIVATED',
        'source':source,'source_tree':config['source_tree'],'predecessor':PREDECESSOR,
        'canonical_predecessor':FAILED_995,'source_predecessor':history['budget_integration_child'],
        'source_delta':delta,'source_correction_manifest_sha256':delta_sha,
        'actual_collection_sha256':hashlib.sha256(raw_inventory).hexdigest(),
        'focused_modules':69,'focused_cases':len(focused),'case_retention':retention,
        'coverage_candidate_modules':added,'added_contract_modules':added,'changed_test_modules':changed,
        'retained_ec_contract_modules':config['retained_ec_contract_modules'],
        'contract_additions':config['contract_additions'],
        'loopback_contract_modules':config['loopback_contract_modules'],
        'loopback_contract_additions':config['loopback_contract_additions'],
        'external_native_modules':config['external_native_modules'],
        'windows_posix_only_modules':excluded,'host_posix_qualification_modules':list(FINITE_POSIX_MODULES),
        'posix_qualification':'NOT_CLAIMED_BY_PREPARATION',
        'reviewed_installed_aggregate':config['reviewed_installed_aggregate'],
        'source_only_contracts':source_only,'source_only_input_blobs':config['source_only_input_blobs'],
        'historical_verification':history,'retained_owner_steps':23,'checkout_depth':20,
        'source_ordinary_jobs':2,'source_ordinary_jobs_review_sha256':SOURCE_JOBS2_REVIEW_SHA256,
        'workflow_inverse':'EXACT_995_EXCEPT_DEPTH16_TO20_CROSS17_BOTH_MODES_SOURCE_JOBS2','runner_inverse':'EXACT_995_EXCEPT_PRODUCT_AND_PRODUCT_TREE',
        'strict_driver_blob':after[driver],'control_commit_execution':'NOT_RUN',
        'windows_execution':'NOT_RUN','remote_mutations':[],
        'artifacts':{p:{'blob':blob(v.encode()),'sha256':hashlib.sha256(v.encode()).hexdigest(),'bytes':len(v.encode())}
                     for p,v in artifacts.items()}}
    (output/'preparation-receipt.json').write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
    return receipt


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',required=True,type=Path)
    parser.add_argument('--source')
    parser.add_argument('--inventory',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--reviewed-source-delta',type=Path)
    parser.add_argument('--windows-posix-only-module',action='append',default=[])
    parser.add_argument('--extra-module',action='append',default=[])
    parser.add_argument('--review-predecessor',action='store_true')
    parser.add_argument('--plan',action='store_true')
    args=parser.parse_args();repo=args.repo.resolve(strict=True)
    if args.review_predecessor:
        value=readonly_history_review(repo)
        print(json.dumps({'status':'PASS_EXPLICIT_IMMUTABLE_FD94_EC_C_995_F_G_HISTORY',
            'ec_producer_commit':value['ec_producer_commit'],'ec_producer_tree':value['ec_producer_tree'],
            'ec_source_commit':value['ec_source_commit'],'integration_child':value['integration_child'],
            'failed995_producer_commit':value['failed995_producer_commit'],
            'fixture_integration_child':value['fixture_integration_child'],
            'budget_integration_child':value['budget_integration_child'],
            'head_or_git_substitution':'NONE'},indent=2));return
    require(args.source is not None,'--source is required')
    if args.plan:
        added,needed,changed=planned_modules(repo,args.source,extra_modules=args.extra_module)
        print(json.dumps({'source':args.source,'added_contract_modules':added,'requested_modules':needed,
                          'changed_test_modules':changed},indent=2));return
    require(all(v is not None for v in (args.inventory,args.output,args.reviewed_source_delta)),
            'Actual inventory, reviewed delta and fresh output are required')
    result=prepare(repo,args.source,args.inventory.resolve(strict=True),args.output.resolve(),args.extra_module,
                   reviewed_source_delta=args.reviewed_source_delta.resolve(strict=True),
                   windows_posix_only_modules=args.windows_posix_only_module)
    print(json.dumps({k:result[k] for k in ('status','source','source_tree','predecessor','focused_cases',
                                         'checkout_depth','windows_posix_only_modules','workflow_inverse')},indent=2))


if __name__=='__main__':
    main()
