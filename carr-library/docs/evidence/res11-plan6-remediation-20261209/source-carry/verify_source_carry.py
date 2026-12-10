"""Read-only source comparison; no product imports, tests or model execution."""
import ast
import copy
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

BASE = Path('/workspace/scratch/37269e3e0ee9')
EVIDENCE = BASE / 'evidence'
PRIOR = EVIDENCE / 'plan6-closure-125-review'
PREP = EVIDENCE / 'research-span-v3-preparation'
OUT = EVIDENCE / 'plan6-common-000853-source-carry'
REPO = BASE / 'resonance-d12-p3-representation'
LOCAL = BASE / 'resonance-plan6-compose'
COMMIT = '0008533919067a984fab93e3b64283f90f40ca77'
TREE = 'a54eb5a4de7781856eb206b539719779cfed26f4'
SRC_TREE = '84fd6e091da2b5a189ff5219cd1332d2cc9fb336'
ENV = {**os.environ, 'GIT_NO_LAZY_FETCH': '1'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO, env=ENV)


def read_json(path):
    return json.loads(path.read_text())


def bind(path):
    raw = path.read_bytes()
    return dict(path=str(path), sha256=sha(raw), bytes=len(raw))


def methods(raw):
    result = {}

    def walk(body, prefix=''):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                result[prefix + node.name] = node
            elif isinstance(node, ast.ClassDef):
                walk(node.body, prefix + node.name + '.')

    walk(ast.parse(raw).body)
    return result


def ast_digest(node):
    return sha(ast.dump(node, include_attributes=False).encode())


def merkle(leaves):
    root = {}
    for row in leaves:
        branch = root
        parts = row['path'].split('/')
        for part in parts[:-1]:
            branch = branch.setdefault(part, {})
        branch[parts[-1]] = (row['mode'], row['sha'])

    def tree(branch):
        raw = b''
        for name, value in sorted(branch.items(), key=lambda item:
                (item[0] + ('/' if isinstance(item[1], dict) else '')).encode()):
            mode, digest = ('40000', tree(value)) if isinstance(value, dict) else value
            raw += mode.encode() + b' ' + name.encode() + b'\0' + bytes.fromhex(digest)
        return hashlib.sha1(b'tree ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()

    return tree(root)


prior_receipt = read_json(PRIOR / 'source-acceptance-eligibility.json')
prior_leaves = read_json(PRIOR / 'expected-union-leaves.json')
prior = {row['path']: row for row in prior_leaves}
assert merkle(prior_leaves) == prior_receipt['tree']['expected_root_tree']
assert git('rev-parse', COMMIT + '^{tree}').decode().strip() == TREE
assert git('rev-parse', COMMIT + ':carr-library/src').decode().strip() == SRC_TREE
assert git('show', '-s', '--format=%P', COMMIT).decode().split() == [
    '920d6b9fe2ec61f1b215ebca178996b4f9fb4f4e',
    'bed9de5ed2d040a144051dad154db832aa713efb']
public = {}
for line in git('ls-tree', '-r', '--full-tree', COMMIT).decode().splitlines():
    metadata, path = line.split('\t', 1)
    mode, kind, digest = metadata.split()
    public[path] = dict(path=path, mode=mode, type=kind, sha=digest)
assert merkle(public.values()) == TREE
delta = [dict(path=p, before=prior.get(p), after=public.get(p))
         for p in sorted(set(prior) | set(public)) if prior.get(p) != public.get(p)]
production_paths = [r['path'] for r in delta if r['path'].startswith('carr-library/src/')]
assert production_paths == ['carr-library/src/carr_library/providers.py',
    'carr-library/src/carr_library/research/local_answers.py',
    'carr-library/src/carr_library/semantic.py']
runtime = [row for p, row in public.items() if p.startswith('carr-library/src/')]
assert len(runtime) == 579
for row in runtime:
    assert blob((LOCAL / row['path']).read_bytes()) == row['sha'], row['path']
for row in read_json(PREP / 'source-input-bindings.json')['files']:
    assert public[row['path']]['sha'] == row['git_blob']


def old_source(path):
    for candidate in [PRIOR / 'research-output-budget/before' / Path(path).relative_to('carr-library'),
                      PRIOR / 'joined-carr-library' / Path(path).relative_to('carr-library')]:
        if candidate.is_file():
            raw = candidate.read_bytes()
            if blob(raw) == prior[path]['sha']:
                return raw
    raw = git('cat-file', 'blob', prior[path]['sha'])
    assert blob(raw) == prior[path]['sha']
    return raw


method_delta = []
for path in production_paths:
    before, after = old_source(path), (LOCAL / path).read_bytes()
    a, b = methods(before), methods(after)
    same = sorted(name for name in a.keys() & b.keys() if ast_digest(a[name]) == ast_digest(b[name]))
    changed = sorted(name for name in a.keys() & b.keys() if name not in same)
    method_delta.append(dict(path=path, before_blob=prior[path]['sha'], after_blob=public[path]['sha'],
        after_sha256=sha(after), unchanged_count=len(same),
        unchanged=[dict(symbol=name, ast_sha256=ast_digest(b[name])) for name in same],
        changed=[dict(symbol=name, before_ast_sha256=ast_digest(a[name]),
                      after_ast_sha256=ast_digest(b[name])) for name in changed],
        added=sorted(b.keys() - a.keys()), removed=sorted(a.keys() - b.keys())))
assert method_delta[0]['unchanged_count'] == 73
assert [r['symbol'] for r in method_delta[0]['changed']] == [
    'LocalResearchRequest.__post_init__', 'ProviderGateway.perform']
assert method_delta[1]['unchanged_count'] == 9
assert method_delta[2]['unchanged_count'] == 14
assert [r['symbol'] for r in method_delta[2]['changed']] == ['OfflineSemanticRanker.rank']

# Prove every nonresearch provider branch, constant and import is unchanged.
p = production_paths[0]
old_tree, new_tree = ast.parse(old_source(p)), ast.parse((LOCAL / p).read_bytes())
old_class = next(n for n in old_tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalResearchRequest')
normalized = copy.deepcopy(new_tree)
for node in normalized.body:
    if isinstance(node, ast.ClassDef) and node.name == 'LocalResearchRequest':
        node.body[0] = copy.deepcopy(old_class.body[0])
        fields = [n for n in node.body if isinstance(n, ast.AnnAssign)
                  and getattr(n.target, 'id', None) == 'max_output_tokens']
        assert len(fields) == 1 and ast.literal_eval(fields[0].value) == 1536
        node.body = [n for n in node.body if n not in fields]
        post = next(n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == '__post_init__')
        guards = [n for n in post.body if isinstance(n, ast.If) and 'max_output_tokens' in ast.unparse(n.test)]
        assert len(guards) == 1
        post.body = [n for n in post.body if n not in guards]


class RemoveResearchBudget(ast.NodeTransformer):
    count = 0

    def visit_Assign(self, node):
        if (len(node.targets) == 1 and ast.unparse(node.targets[0]) == "body['max_tokens']"
                and ast.unparse(node.value) == 'request.max_output_tokens'):
            self.count += 1
            return None
        return self.generic_visit(node)


transformer = RemoveResearchBudget()
normalized = transformer.visit(normalized)
assert transformer.count == 1 and ast_digest(normalized) == ast_digest(old_tree)


def dependencies(rows, baseline_key):
    return [dict(path=r['path'], baseline_blob=r[baseline_key], public_blob=public[r['path']]['sha'],
                 exact=r[baseline_key] == public[r['path']]['sha']) for r in rows]


plan7 = dependencies(read_json(PRIOR / 'plan7-critical-bindings.json'), 'git_blob')
d03 = dependencies(read_json(PRIOR / 'proof-and-d03-bindings.json')['d03_bindings'], 'accepted956')
citations = dependencies(read_json(PRIOR / 'citation-dependency-bindings.json'), 'joined_blob')
assert len(plan7) == 47 and sum(r['exact'] for r in plan7) == 45
assert [r['path'] for r in plan7 if not r['exact']] == [
    'carr-library/src/carr_library/providers.py', 'carr-library/src/carr_library/provider_capabilities.py']
assert len(d03) == 15 and all(r['exact'] for r in d03)
assert len(citations) == 99 and all(r['exact'] for r in citations)

probe_path = EVIDENCE / 'mixed520-c0-corrected/review-inputs/qualify_res15_receiver_restored_notebook.py'
probe = ast.parse(probe_path.read_bytes())
invoked = sorted({n.func.attr for n in ast.walk(probe) if isinstance(n, ast.Call)
    and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
    and n.func.value.id in ('app', 'restored', 'reopened')})
application_path = 'carr-library/src/carr_library/application.py'
assert public[application_path] == prior[application_path]
application_methods = methods((LOCAL / application_path).read_bytes())
invoked_bindings = [dict(symbol='LibraryApp.' + name,
                        ast_sha256=ast_digest(application_methods['LibraryApp.' + name])) for name in invoked]
assert len(invoked_bindings) == 18
constructors = [n for n in ast.walk(probe) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name) and n.func.id == 'LibraryApp']
assert constructors and all(not n.keywords for n in constructors)
assert not any(isinstance(n, ast.Name) and n.id in ('LocalResearchRequest', 'OfflineSemanticRanker',
    'ProviderGateway', 'generate_research', 'research_request') for n in ast.walk(probe))

inputs = [PRIOR / name for name in ['source-acceptance-eligibility.json', 'FINAL_CONTROL_PATCH_RECIPE.md',
    'expected-union-leaves.json', 'plan7-critical-bindings.json', 'plan7-final-candidate-carry.json',
    'plan7-retained-routes.json', 'plan7-receiver57-carry.json', 'proof-and-d03-bindings.json',
    'citation-dependency-bindings.json', 'plan6-method-delta-inventory.json', 'control-snapshot-bindings.json']]
inputs += [PRIOR / 'research-output-budget/source-receipt.json',
    PREP / 'source-input-bindings.json', PREP / 'public-tree-readback.json',
    EVIDENCE / 'plan6-cache-coalescing-39061165-handoff.json',
    EVIDENCE / 'mixed520-c0-corrected/independent-carry-review.json', probe_path]
logs = []
for path in [PRIOR / 'joined-source-gates.log', PRIOR / 'joined-source-gates-offline.log',
        PRIOR / 'research-output-budget/source-check.log', PREP / 'combined-source-check.log',
        PREP / 'combined-proof-check.log', BASE / 'res11-local-qa/cache-coalescing-concept-contracts.log',
        BASE / 'res11-local-qa/cache-coalescing-source-cache-cancel.log']:
    rows = re.findall(r'^PASS: (.+): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+),',
                      path.read_text(), re.M)
    assert rows and all((f, s, c) == ('0', '0', '0') for _, _, f, s, c in rows)
    logs.append({**bind(path), 'passing_module_records':len(rows),
        'passing_case_records':sum(int(p) for _, p, _, _, _ in rows),
        'modules':[dict(path=n, passed=int(p)) for n, p, _, _, _ in rows]})

bindings = dict(schema='plan6-source-carry-bindings/1', public_commit=COMMIT,
    prior_union_to_public_delta=delta, plan7_critical=plan7, d03_material=d03,
    citation_dependencies=citations, method_delta=method_delta,
    provider_normalized_ast_sha256=ast_digest(old_tree), mixed520_invoked_methods=invoked_bindings,
    input_receipts=[bind(p) for p in inputs], existing_source_logs=logs)
(OUT / 'bindings.json').write_text(json.dumps(bindings, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(dict(status='SOURCE_CARRY_ASSERTIONS_PASS', commit=COMMIT, tree=TREE,
    src_tree=SRC_TREE, runtime_files=579, unchanged_runtime_files=576,
    production_deltas=3, plan7_exact='45/47; two explicitly reviewed overlaps',
    d03_exact='15/15', citation_exact='99/99', mixed_methods=len(invoked_bindings),
    new_tests=0, new_model_calls=0, bindings=bind(OUT / 'bindings.json')), indent=2))
