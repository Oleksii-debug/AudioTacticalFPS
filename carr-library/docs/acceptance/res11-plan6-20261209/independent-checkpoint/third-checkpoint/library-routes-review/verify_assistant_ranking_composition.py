"""Verify the one exact expected diagnostic and its complete 21-case gate."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).parent
REPO = ROOT.parent / 'library-routes-reconcile'
BASE = 'b97a3fd672d20f512e47d18df178faf6b0e8cbe1'
FINAL = '2bff4c2815a1224592a0a5d2622d4481567f04cc'
WORKFLOW = '.github/workflows/res15-plan6-query-topic-receiver.yml'
TEST = 'carr-library/tests/assistant/test_library_search_pages.py'


def git(*args):
    return subprocess.check_output(['git', '-C', str(REPO), *args])


def text(ref, path):
    return git('show', f'{ref}:{path}').decode('utf-8')


def identity(ref, path):
    body = git('show', f'{ref}:{path}')
    return dict(blob=git('rev-parse', f'{ref}:{path}').decode().strip(),
                sha256=hashlib.sha256(body).hexdigest(), bytes=len(body))


assert git('show', '-s', '--format=%P', FINAL).decode().split() == [BASE]
assert set(git('diff', '--name-only', BASE, FINAL).decode().splitlines()) == {WORKFLOW, TEST}
assert git('rev-parse', f'{FINAL}:carr-library/src') == git('rev-parse', f'{BASE}:carr-library/src')
before = text(BASE, TEST)
after = text(FINAL, TEST)
old = "'Source windows in edition/segment order; relevance is local to each window.')"
new = "'Source windows in edition/segment order; relevance is local to each window. '\n        'Work diversity first.')"
assert before.count(old) == 1 and before.replace(old, new) == after
runtime = text(FINAL, 'carr-library/src/carr_library/application.py')
assert "ordering += (' Work diversity first.' if ranking == 'diverse' else ' Relevance first.')" in runtime
assert "result_mode=None, ranking='diverse')" in runtime

old_workflow = text(BASE, WORKFLOW)
new_workflow = text(FINAL, WORKFLOW)
addition = "              'tests/assistant/test_library_search_pages.py',\n"
assert new_workflow.count(addition) == 1
assert new_workflow.replace(addition, '').replace(
    'assert len(modules) == len(set(modules)) == 49',
    'assert len(modules) == len(set(modules)) == 48') == old_workflow
selectors = lambda body: ast.literal_eval(body.split('modules = ', 1)[1].split(
    '          assert len(modules)', 1)[0].strip())
old_modules, new_modules = selectors(old_workflow), selectors(new_workflow)
assert len(old_modules) == len(set(old_modules)) == 48
assert len(new_modules) == len(set(new_modules)) == 49
assert [m for m in new_modules if m != 'tests/assistant/test_library_search_pages.py'] == old_modules

records = []
for name, failures, seconds in (('assistant-ranking-before.xml', 2, 4.75),
                                ('assistant-ranking-after.xml', 0, 5.34)):
    raw = (ROOT / name).read_bytes()
    suites = list(ET.fromstring(raw))
    cases = [case for suite in suites for case in suite.findall('testcase')]
    assert len(cases) == 21 and sum(int(s.attrib['tests']) for s in suites) == 21
    assert sum(int(s.attrib['failures']) for s in suites) == failures
    assert all(int(s.attrib[k]) == 0 for s in suites for k in ('errors', 'skipped'))
    failed = [case.get('name') for case in cases if case.find('failure') is not None]
    if failures:
        assert set(failed) == {
            'test_ranked_search_reports_local_window_order_without_global_claim[thematic]',
            'test_ranked_search_reports_local_window_order_without_global_claim[semantic]',
        }
        assert all('Work diversity first.' in case.find('failure').text
                   for case in cases if case.find('failure') is not None)
    records.append(dict(path=name, sha256=hashlib.sha256(raw).hexdigest(),
        passed=21-failures, failures=failures, errors=0, skipped=0, seconds=seconds,
        failed_cases=failed))

proof = dict(schema=1, verdict='COMPOSITION_SOURCE_READY_WITH_EXACT_ASSISTANT_RANKING_RECEIPT',
    candidate=FINAL, tree=git('rev-parse', f'{FINAL}^{{tree}}').decode().strip(),
    parent=BASE, composed_ancestors=['928c953ff5dc0547807423381952cc70c276b66d',
        'a3fe2c1e6be6d34602990112d7851108b3e37a6b'],
    previous_source_review='handoff928-a3-composition-review.json',
    production_tree=git('rev-parse', f'{FINAL}:carr-library/src').decode().strip(),
    production_change=False, native_probe_change=False, deadline_change=False,
    exact_changed_paths={p: identity(FINAL, p) for p in (WORKFLOW, TEST)},
    root_cause='Two parametrized cases in one fixture retained the old diagnostic before the accepted af69 explicit-ranking suffix.',
    expected_ordering='Source windows in edition/segment order; relevance is local to each window. Work diversity first.',
    assertion_kind='Exact full-string equality retained; all other source bytes and assertions unchanged.',
    workflow=dict(original_modules=48, preserved_original_modules=old_modules,
        added_complete_module='tests/assistant/test_library_search_pages.py', total_modules=49,
        original_workflow_executed_assistant_module=False,
        source_seconds=600, native_step_seconds=480, scenario_seconds=25, owned_child_seconds=40,
        all_native_selectors_and_artifact_retention_unchanged=True),
    independent_local_source=records,
    validation=dict(complete_module_after='21 PASS', strict_phase_gate='PASS', independent_junit_gate='PASS'),
    actual_native='No additional run; owner928 run48331101456 is separate and pending at this source review.',
    actions=dict(push=False, ref_update=False, ci_dispatch=False, whole_plan6_done=False))
(ROOT / 'assistant-ranking-composition-review.json').write_text(
    json.dumps(proof, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({k: proof[k] for k in ('verdict', 'candidate', 'tree', 'expected_ordering',
    'independent_local_source', 'exact_changed_paths')}, ensure_ascii=False, indent=2))
