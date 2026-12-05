"""Finite review of the exact source_file closure; no product execution."""
import ast
import hashlib
import json
import os
from pathlib import Path
import tempfile

BASE = Path('/workspace/scratch/40ce2d5a1198')
OLD = BASE / 'nvda-source-expectation-probe-preparation/prepare_consumer_binding.py'
NEW = BASE / 'nvda-source-expectation-empty-production-preparation/prepare_consumer_binding.py'
HELPER = BASE / 'nvda-complete-consumer-preparation/control/.github/scripts/admit_owner_nvda_wheel.py'
OUT = Path(__file__).parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def source_function(tree):
    freeze = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == 'freeze')
    return next(x for x in freeze.body if isinstance(x, ast.FunctionDef) and x.name == 'source_file')


old_raw, new_raw, helper_raw = OLD.read_bytes(), NEW.read_bytes(), HELPER.read_bytes()
assert sha(helper_raw) == 'c91f4d1503c66dc3f80dec128a2a758e6a9be19c24a88b6e4e2199d613779ec1'
old_tree, new_tree = ast.parse(old_raw), ast.parse(new_raw)
old_fn, new_fn = source_function(old_tree), source_function(new_tree)
constant = next(x for x in new_tree.body if isinstance(x, ast.Assign)
                and isinstance(x.targets[0], ast.Name) and x.targets[0].id == 'EXACT_EMPTY_PRODUCTION_FILES')
new_tree.body.remove(constant)
freeze = next(x for x in new_tree.body if isinstance(x, ast.FunctionDef) and x.name == 'freeze')
freeze.body[freeze.body.index(new_fn)] = old_fn
assert ast.dump(new_tree, include_attributes=False) == ast.dump(old_tree, include_attributes=False)

util = {'__name__': '_independent_review', '__file__': str(NEW)}
exec(compile(new_raw, str(NEW), 'exec'), util)
helper = {'__name__': '_independent_reviewed_helper', '__file__': str(HELPER)}
exec(compile(helper_raw, str(HELPER), 'exec'), helper)
paths = sorted(util['EXACT_EMPTY_PRODUCTION_FILES'])
assert paths == ['carr-library/src/carr_library/ui/__init__.py',
                 'carr-library/src/carr_library/ui/_vendor/wx_grid/__init__.py']
empty_blob = util['identity'](b'')['git_blob']
assert empty_blob == 'e69de29bb2d1d6434b8b29ae775ad8c2e48c5391'
results = []

with tempfile.TemporaryDirectory(prefix='resonance-empty-source-review-') as scratch:
    root = Path(scratch)
    ot = {}
    namespace = dict(util, root=root, ot=ot, helper=helper)
    exact_fn = source_function(ast.parse(new_raw))
    exec(compile(ast.Module(body=[exact_fn], type_ignores=[]), str(NEW), 'exec'), namespace)
    read_source = namespace['source_file']

    def reset(path, raw=b'', blob=None):
        target = root / path
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            target.rmdir()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        ot[path] = ('100644', 'blob', blob or util['identity'](raw)['git_blob'])
        return target

    def check(name, path, expected=None, rejection=False):
        try:
            data = read_source(path)
        except (ValueError, OSError) as exc:
            assert rejection, (name, repr(exc))
            results.append({'name': name, 'status': 'EXPECTED_REFUSAL',
                            'error_type': type(exc).__name__, 'error': str(exc)})
        else:
            assert not rejection and data == expected, (name, data)
            results.append({'name': name, 'status': 'PASS', 'bytes': len(data)})

    for path in paths:
        reset(path)
        check('exact_empty:' + path, path, b'')
    chosen = paths[0]
    reset(chosen, b'x', empty_blob)
    check('allowlisted_nonempty_refused', chosen, rejection=True)
    target = reset(chosen)
    target.unlink()
    outside = root / 'outside-empty'
    outside.write_bytes(b'')
    target.symlink_to(outside)
    check('allowlisted_symlink_refused', chosen, rejection=True)
    target = reset(chosen)
    link = root / 'second-name'
    os.link(target, link)
    check('allowlisted_hardlink_refused', chosen, rejection=True)
    link.unlink()
    reset(chosen, b'', '0' * 40)
    check('allowlisted_wrong_git_identity_refused', chosen, rejection=True)
    target = reset(chosen)
    target.unlink()
    target.mkdir()
    check('allowlisted_directory_refused', chosen, rejection=True)
    ordinary = 'carr-library/src/carr_library/independent_review_only.py'
    reset(ordinary)
    check('other_empty_source_still_refused', ordinary, rejection=True)
    reset(ordinary, b'unchanged strict reader\n')
    check('other_nonempty_source_same_reader', ordinary, b'unchanged strict reader\n')
    reset(ordinary, b'actual\n', util['identity'](b'expected\n')['git_blob'])
    check('other_git_byte_mismatch_refused', ordinary, rejection=True)

report = {
    'schema': 'independent-empty-production-freezer-review/1',
    'status': 'ACCEPT_FINITE_UTILITY_ONLY_CORRECTION',
    'old_utility_sha256': sha(old_raw), 'new_utility_sha256': sha(new_raw),
    'helper_sha256': sha(helper_raw),
    'exact_ast_inverse': True,
    'changed_scope': ['EXACT_EMPTY_PRODUCTION_FILES', 'freeze.source_file'],
    'exact_empty_paths': paths,
    'exact_function_ast_compiled_without_reimplementation': True,
    'checks': results, 'check_count': len(results),
    'actual_owner_or_source_checkout_mutation': False,
    'receipt_reader_changes': False, 'product_execution': 'NOT_RUN',
    'full_actual_freeze': 'OWNED_SEPARATELY_BY_ROOT',
}
OUT.mkdir(parents=True, exist_ok=True)
(OUT / 'review.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
print(json.dumps(report, indent=2, sort_keys=True))
