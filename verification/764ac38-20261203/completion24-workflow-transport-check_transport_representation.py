from __future__ import annotations
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path('/tmp/resonance-workflow-transport-764ac38')
STAGED = ROOT / 'staged'
TARGET = {'qualifier': '1219121569a63db6ded6cef8d45a8ae95dc2383a'}
PRODUCER = {'workflow_path': '.github/workflows/resonance-madlad7-v2-installed-owner.yml',
            'workflow_blob': 'e976487536f4d4f47e0e1011c59279af3bdde95d'}
spec = importlib.util.spec_from_file_location('transport_adapter_data_only', STAGED / 'recover_installed_owner_zip.py')
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)
helper, _, helper_raw = adapter.pinned_helper(STAGED / 'installed_owner_artifact.py')
def forbidden_api(*args, **kwargs):
    raise AssertionError('Complete metadata execution is outside this finite source check')
derived_function, derived_raw = adapter.rest_metadata_validator(helper, helper_raw, forbidden_api)
assert derived_raw == (STAGED / 'execution_metadata_page1.py').read_bytes()
function = ast.parse(derived_raw).body[0]
assert isinstance(function, ast.FunctionDef)
assert len(function.body[-4:-1]) == 3
assert isinstance(function.body[-4], ast.Expr) and isinstance(function.body[-3], ast.Assign) and isinstance(function.body[-2], ast.Expr)
predicate_code = compile(ast.Module(body=function.body[-4:-1], type_ignores=[]), '<actual-workflow-connector-predicate-only>', 'exec')
workflow = json.loads((ROOT / 'originals/workflow-fetch-file-structured.json').read_bytes())
full = json.loads((ROOT / 'originals/workflow-fetch-file-full-connector.json').read_bytes())
assert full['isError'] is False and full['structuredContent'] == workflow
def run_predicate(value):
    namespace = dict(helper.execution_metadata.__globals__)
    namespace.update(workflow=value, actual=TARGET, producer=PRODUCER)
    exec(predicate_code, namespace)
    source = namespace['source']
    assert len(source) == 56202
    assert hashlib.sha256(source).hexdigest() == 'c52f650b0028183ec0e59b48cb025fc28f943cc289dbf781fb95c27a179df78b'
    return source
source = run_predicate(workflow)
assert source == (STAGED / 'owner-caller.yml').read_bytes()
mutations = []
for label, field, value in (
    ('wrong immutable ref', 'display_url', workflow['display_url'].replace(TARGET['qualifier'], '0' * 40)),
    ('wrong path', 'display_url', workflow['display_url'] + '.changed'),
    ('wrong title', 'display_title', 'another.yml'),
    ('wrong declared Git', 'sha', '0' * 40),
    ('wrong encoding', 'encoding', 'utf-8'),
    ('complete valid base64 but wrong bytes', 'content', 'eA=='),
    ('invalid base64', 'content', workflow['content'] + '!'),
    ('non-string content', 'content', ['not', 'original']),
    ('invented REST field', 'type', 'file'),
):
    candidate = copy.deepcopy(workflow)
    candidate[field] = value
    try:
        run_predicate(candidate)
    except (RuntimeError, ValueError, TypeError, AssertionError):
        mutations.append({'label': label, 'result': 'REFUSED'})
    else:
        raise AssertionError('Mutation accepted: ' + label)
for name in ('recover_installed_owner_zip.py', 'execution_metadata_page1.py'):
    compile((STAGED / name).read_bytes(), str(STAGED / name), 'exec')
proof = json.loads((ROOT / 'transport-transform-proof.json').read_bytes())
for name, row in proof['changed_local_data_sources'].items():
    current = (STAGED / name).read_text(encoding='utf-8')
    for transform in reversed(row['transforms']):
        assert current.count(transform['after']) == 1
        current = current.replace(transform['after'], transform['before'])
    assert current.encode() == (ROOT / 'baseline' / name).read_bytes()
report = {'schema': 'resonance-workflow-connector-local-representation-controls/1',
          'status': 'PASS_LOCAL_DATA_REPRESENTATION_ONLY',
          'scope': 'Actual current immutable fetch_file object and three isolated workflow predicates; no run/job/artifact authority or complete recovery fixture executed.',
          'actual_object_losslessly_matches_complete_connector_return': True,
          'actual_workflow_whole_bytes_equal_pinned_current_caller': True,
          'six_metadata_transforms_byte_exact': True,
          'four_source_inverses_byte_exact': True,
          'python_source_syntax': 'PASS', 'mutation_controls': mutations,
          'native_source_or_model_tests_executed': False,
          'complete_native_result_or_acceptance_created': False}
(ROOT / 'python-representation-controls.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
