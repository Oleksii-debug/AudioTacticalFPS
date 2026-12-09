"""Run only the independent two-source regression against the reviewed source.

This imports production code from the owner checkout without modifying it.
All library data are disposable pytest fixtures, and transport is synthetic.
"""
import ast
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest

review = Path(__file__).resolve().parent
owner = Path('/workspace/scratch/04e260502900/resonance-plan6-schema/carr-library')
independent = Path('/workspace/scratch/412d60ddc6ad/plan6-answer-schema/carr-library')
source_relative = 'carr-library/src/carr_library/research/local_answers.py'
source_path = owner / 'src/carr_library/research/local_answers.py'
test_path = independent / 'tests/research/test_local_answers.py'
base = '0aabd47d669eb08b510648dc3fe7056c9815f007'

sys.path[:0] = [str(owner / 'src'), str(owner)]
import carr_library.research.local_answers as answers

assert Path(answers.__file__).resolve() == source_path.resolve()
before = source_path.read_bytes()
baseline = subprocess.run(['git', 'show', base + ':' + source_relative],
    cwd=independent.parent, check=True, stdout=subprocess.PIPE).stdout
protected = ('_parse', '_parse_stored_draft', 'generate_research',
    'prepare_research', 'research_spans', 'research_request',
    'render_research', 'save_research', '_revalidate')
def definitions(raw):
    return {node.name: ast.dump(node, include_attributes=False)
            for node in ast.parse(raw).body if isinstance(node, ast.FunctionDef)}
old_ast, current_ast = definitions(baseline), definitions(before)
assert all(old_ast[name] == current_ast[name] for name in protected)

args = ['-q', '-p', 'no:cacheprovider', '-o', 'pythonpath=' + str(owner / 'src'),
        str(test_path), '-k', 'missing_only_abstention',
        '--junitxml=' + str(review / 'independent-two-source-tests.xml')]
print('Production module:', answers.__file__)
print('Production source SHA256:', sha256(before).hexdigest())
result = int(pytest.main(args))
after = source_path.read_bytes()
assert before == after, 'Reviewed owner source changed during independent execution.'
patch = subprocess.run(['git', 'diff', '--', 'carr-library/tests/research/test_local_answers.py'],
    cwd=independent.parent, check=True, stdout=subprocess.PIPE).stdout
(review / 'two-source-regression.patch').write_bytes(patch)
record = dict(schema='res11-independent-missing-only-review/1',
    base_sha=base, production_module=str(source_path),
    production_source_sha256=sha256(before).hexdigest(),
    baseline_source_sha256=sha256(baseline).hexdigest(),
    test_path=str(test_path), test_sha256=sha256(test_path.read_bytes()).hexdigest(),
    patch_sha256=sha256(patch).hexdigest(), source_unchanged_during_test=True,
    protected_functions_ast_equal=list(protected), pytest_exit=result,
    cases=4, languages=['en', 'uk'], modes=['answer', 'summary'],
    coverage=['supported duration and missing measured temperature in one question',
              'missing-only assessment omits genuinely supported secondary original',
              'both selected originals stay in the model request',
              'both authenticated originals render in the abstention note',
              'immutable saved references retain both source evidence records',
              'omitted supported original is not the note primary anchor',
              'deleting omitted secondary original makes reopening fail',
              'exactly one synthetic transport call per case, including save/reopen'],
    actual_model_calls=0,
    limitations=['Synthetic transport proves protocol and authentication, not semantic model quality.',
                 'No external write, production source edit, model inference, or Plan 6 acceptance.'])
(review / 'independent-two-source-review.json').write_text(
    json.dumps(record, indent=2, ensure_ascii=False) + '\n')
raise SystemExit(result)
