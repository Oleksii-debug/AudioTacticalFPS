"""Independent read-only review of the existing streamed-import CLI change."""
import ast
import copy
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).parent
REPO = ROOT.parent / 'repository'
TESTED = '6e23bd8fee0dd45dad66ff6fdcea4a8f74ac2f14'
RECEIVER = '2c9e5140d5c421027d0516c273dbcfcdcb2580d4'
FINAL = '9a2f717dba796b40dca254308dd9568621be0857'
FIX = '2c5f46c90d38a5b4d6debf8a7bac49cca29254c6'
PRODUCT = 'carr-library/src/carr_library/streamed_import_cli.py'
TEST = 'carr-library/tests/e2e/test_streamed_import_cli.py'
ARTIFACTS = {
    'windows': (16290440465, 148325878136, 'e87e4ff05a8c60b4d10f1993215fa716b50ee1132d9aaee3f94fd58a332795db'),
    'linux': (16288956193, 148325878881, '3ac56b969b06460c409e8bbb3fbd41be855ec0136208bcfcb6be17057bb2a179'),
}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO)


def source(ref, path):
    return git('show', ref + ':' + path)


blobs = []
for path, expected in [(PRODUCT, '906d734ccf4fdb97c2b7f59c55a0545bc270d2a4'),
                       (TEST, '76285a5374021bed1c9cc5783c6198eac90427b8')]:
    for ref in (TESTED, FINAL, FIX):
        assert git('rev-parse', ref + ':' + path).decode().strip() == expected
    local = ROOT.parent / 'cli-intake' / path
    assert local.read_bytes() == source(TESTED, path)
    blobs.append(dict(path=path, git_blob=expected, sha256=sha256(local.read_bytes()).hexdigest(),
        receiver_preimage=git('rev-parse', RECEIVER + ':' + path).decode().strip()))

metadata_path = 'carr-library/src/carr_library/native_file_metadata.py'
old = {node.name: node for node in ast.parse(source(TESTED, metadata_path)).body if isinstance(node, ast.FunctionDef)}
new = {node.name: node for node in ast.parse(source(RECEIVER, metadata_path)).body if isinstance(node, ast.FunctionDef)}
old_stream, new_stream = old['stream_change_time'], new['stream_change_time']
assert [ast.dump(n) for n in old_stream.body[:3]] == [ast.dump(n) for n in new_stream.body[:3]]
call = new_stream.body[3].value
assert isinstance(call, ast.Call) and call.func.id == '_handle_change_time'


class InlineHandle(ast.NodeTransformer):
    def visit_Name(self, node):
        return copy.deepcopy(call.args[0]) if node.id == 'handle' else node


expanded = [InlineHandle().visit(copy.deepcopy(node)) for node in new['_handle_change_time'].body]
assert [ast.dump(n) for n in old_stream.body[3:]] == [ast.dump(n) for n in expanded]
stable = ['carr-library/bootstrap', 'carr-library/src/carr_library/application.py',
    'carr-library/src/carr_library/ingest', 'carr-library/src/carr_library/extract',
    'carr-library/src/carr_library/storage', 'carr-library/src/carr_library/catalog',
    'carr-library/src/carr_library/operations', 'carr-library/scripts/ci_check.py',
    'carr-library/tests/conftest.py']
assert not git('diff', '--name-only', TESTED, RECEIVER, '--', *stable).strip()
changed = git('diff', '--name-only', TESTED, RECEIVER, '--',
    'carr-library/src', 'carr-library/bootstrap').decode().splitlines()

primary = []
case_sets = []
for platform, (artifact_id, job_id, digest) in ARTIFACTS.items():
    archive = ROOT / (platform + '-48310448588.zip')
    assert sha256(archive.read_bytes()).hexdigest() == digest
    with zipfile.ZipFile(archive) as z:
        assert z.read('tested-commit.txt').decode('utf-8-sig').strip() == TESTED
        text = z.read('source-tests.txt').decode('utf-8-sig')
        runtime = json.loads(z.read('runtime.json').decode('utf-8-sig'))
        rows = [dict(suite=m[0], passed=int(m[1]), failed=int(m[2]), skipped=int(m[3]), exit=int(m[4]))
            for m in re.findall(r'PASS: (\S+): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(\d+)', text)]
        assert len(rows) == 16 and sum(r['passed'] for r in rows) == 427
        assert all(r['failed'] == r['skipped'] == r['exit'] == 0 for r in rows)
        cases = re.findall(r'^tests/e2e/test_streamed_import_cli.py::(\S+) PASSED', text, re.M)
        assert len(cases) == 10
        case_sets.append(cases)
        primary.append(dict(platform=platform, run_id=48310448588, job_id=job_id,
            artifact_id=artifact_id, archive_sha256=digest, tested_head=TESTED,
            complete_suites=16, passed=427, failed=0, skipped=0, cli_cases=cases,
            runtime=runtime, source_log_sha256=sha256(z.read('source-tests.txt')).hexdigest(),
            source_tree=z.read('source-tree.txt').decode('utf-8-sig').strip(),
            test_tree=z.read('test-tree.txt').decode('utf-8-sig').strip(), suites=rows))
assert case_sets[0] == case_sets[1]
local_path = ROOT / 'local-cli-junit.xml'
tree = ET.parse(local_path)
cases = tree.findall('.//testcase')
failures = [dict(case=c.attrib['name'], seconds=float(c.attrib['time']),
                exception=c.find('failure').attrib['message'])
            for c in cases if c.find('failure') is not None]
assert len(cases) == 10 and len(failures) == 3
receipt = dict(schema=1, verdict='QUALIFIED_EXISTING_LIBRARY_DURABLE_STREAMED_IMPORT_CLI',
    pr=3649, tested_head=TESTED, current_scoped_head=FINAL,
    published_native_followup='642704b62a45dd615f5dae51acf5d972de8568a2',
    published_tree='4b70aa0e35529fd53842c8ec625bab0b5bf15418',
    equivalent_local_tree=git('rev-parse', FIX + '^{tree}').decode().strip(),
    exact_cli_blobs=blobs, primary=primary,
    implementation_findings=[
        'Strict open_existing_library preserves existing-library authority; no create/migrate fallback.',
        'The durable version2 request is persisted before worker dispatch; stderr prepared request_id is flushed before run_request.',
        'Resume validates exact library root, request schema and workspace and retains source profile and metadata.',
        'Actual subprocess import and reopened retained-source resume are covered; deletion of the original path does not lose the saved source.',
        'All six invalid choices and prior wrong-workspace protection remain; empty-database refusal and worker-failure prepared-receipt recovery add two cases.'
    ],
    receiver_compatibility=dict(receiver=RECEIVER, byte_identical_subtrees_or_files=stable,
        native_metadata=dict(path=metadata_path, expanded_stream_change_time_ast_equal=True,
            finding='The same Windows handle, GetFileInformationByHandleEx query, reparse/directory rejection, positive ChangeTime check and Linux no-op remain. New path_change_time is outside this CLI route.'),
        complete_changed_source_paths=changed,
        other_changes='Assistant/UI code is outside CLI execution; thematic changes only ranking helpers, outside default phrase search. This is static source compatibility, not a local passing full CLI run.'),
    local_execution=dict(status='ENVIRONMENT_BLOCKED', passed=7, failures=3, skips=0,
        junit_sha256=sha256(local_path.read_bytes()).hexdigest(), failures_preserved=failures,
        observed_resource_failure='Timed out waiting for shared resources; heavy work was not started.',
        diagnosis='A later df observation measured about1.4GiB free on /tmp, below unchanged 2176MiB default-profile reservation (1408+512+256). Two actual subprocesses reached their unchanged45-second test bounds; actual resume reported the60-second shared resource refusal. The prepared ID was already emitted.',
        no_retry_or_policy_change=True),
    intake=dict(worktree=str(ROOT.parent/'cli-intake'), files=2, additions=69, deletions=11,
        publication='NOT_PUBLISHED; existing PR3649 remains the single integration route'),
    limits=['No whole Plan6 acceptance.', 'Source tests; no application build/install, NVDA, model inference or physical power-cut acceptance.'])
assert receipt['published_tree'] == receipt['equivalent_local_tree']
(ROOT/'cli-intake-review.json').write_text(json.dumps(receipt, indent=2, ensure_ascii=False)+'\n')
print(json.dumps(dict(verdict=receipt['verdict'], primary=[dict(platform=r['platform'],passed=r['passed'],cli=len(r['cli_cases'])) for r in primary],
    local=receipt['local_execution']['status'], receipt=str(ROOT/'cli-intake-review.json')), indent=2))
