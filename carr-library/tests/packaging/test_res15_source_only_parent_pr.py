"""Check actual workflow admission for the existing source-only parent PR.

This is a static event matrix, not an installed/native acceptance result.
Unrelated PRs, canonical pushes and explicit later dispatches retain all jobs.
"""
import ast
import json
from pathlib import Path
import re
import textwrap

import pytest


WORKFLOWS = Path(__file__).resolve().parents[3] / '.github/workflows'
JOBS = (
    ('carr-audio.yml', 'windows-audio'),
    ('carr-bibliography.yml', 'windows-bibliography'),
    ('carr-managed-update.yml', 'managed-update'),
    ('carr-publication.yml', 'installed-conformance'),
    ('carr-sync.yml', 'windows-sync'),
    ('carr-trusted-client.yml', 'signed-client'),
    ('carr-windows.yml', 'integrated-desktop'),
    ('carr-windows.yml', 'keyboard-native'),
    ('carr-windows.yml', 'portable-shared-contracts'),
)
PRODUCT_BRANCH = 'resonance/product-completion-current-20261204'
PRODUCT_PR = {
    'github.event_name': 'pull_request',
    'github.event.pull_request.number': 2204,
    'github.event.pull_request.head.repo.full_name': 'Oleksii-debug/AudioTacticalFPS',
    'github.repository': 'Oleksii-debug/AudioTacticalFPS',
    'github.head_ref': PRODUCT_BRANCH,
    'github.base_ref': 'carr-library',
    'github.ref': 'refs/pull/2204/merge',
}
EVENTS = (
    ({}, False),
    ({'github.event.pull_request.number': 3307}, True),
    ({'github.head_ref': 'resonance/unrelated-work'}, True),
    ({'github.head_ref': PRODUCT_BRANCH + '-later'}, True),
    ({'github.base_ref': 'res14/receive-product-privacy-https-20261208'}, True),
    ({'github.event.pull_request.head.repo.full_name': 'someone/AudioTacticalFPS'}, True),
    ({'github.event_name': 'push', 'github.ref': 'refs/heads/' + PRODUCT_BRANCH}, True),
    ({'github.event_name': 'push', 'github.ref': 'refs/heads/carr-library'}, True),
    ({'github.event_name': 'workflow_dispatch', 'github.ref': 'refs/heads/' + PRODUCT_BRANCH}, True),
)
TOKENS = re.compile(r"\s+|'[^']*'|github(?:\.[A-Za-z_][A-Za-z_0-9]*)+|"
                    r'startsWith|==|!=|&&|\|\||!|[(),]|\d+')


def _job_section(filename, job):
    source = (WORKFLOWS / filename).read_text(encoding='utf-8')
    section = source.split('  ' + job + ':\n', 1)[1]
    return re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]


def _condition(filename, job):
    found = re.findall(r'(?m)^    if: (.+)$', _job_section(filename, job))
    assert len(found) == 1, (filename, job, found)
    return found[0]


def _evaluate(condition, context):
    """Evaluate only the small, token-allowlisted Actions boolean subset used here.

    Context values are serialized as literals, never interpolated as code.
    Actions string equality and startsWith are case-insensitive.
    """
    assert condition.startswith('${{ ') and condition.endswith(' }}')
    source = condition[4:-3]
    tokens = list(TOKENS.finditer(source))
    assert ''.join(match.group() for match in tokens) == source
    expression = []
    for token in (match.group() for match in tokens):
        if token.isspace():
            continue
        if token.startswith('github.'):
            value = context[token]
            expression.append(repr(value.casefold() if isinstance(value, str) else value))
        elif token.startswith("'"):
            expression.append(repr(ast.literal_eval(token).casefold()))
        else:
            expression.append({'&&': ' and ', '||': ' or ', '!': ' not '}.get(token, token))
    result = eval(''.join(expression).strip(),
                  {'__builtins__': {}, 'startsWith': lambda value, prefix: value.startswith(prefix)})
    assert type(result) is bool
    return result


@pytest.mark.parametrize('filename,job', JOBS)
@pytest.mark.parametrize('changes,allowed', EVENTS)
def test_actual_job_admission_by_event(filename, job, changes, allowed):
    context = {**PRODUCT_PR, **changes}
    assert _evaluate(_condition(filename, job), context) is allowed


def test_existing_reader_source_push_keeps_its_original_job():
    context = {**PRODUCT_PR, 'github.event_name': 'push',
               'github.ref': 'refs/heads/resonance/res02-controls-example'}
    assert not _evaluate(_condition('carr-audio.yml', 'windows-audio'), context)
    assert _evaluate(_condition('carr-audio.yml', 'windows-reader-source'), context)


@pytest.mark.parametrize('filename,job', JOBS)
def test_later_manual_qualification_admits_existing_installed_job(filename, job):
    section = _job_section(filename, job)
    assert '    steps:\n' in section
    assert 'actions/checkout@' in section
    assert 'pip install' in section or "'pip', 'install'" in section
    assert not re.search(r'(?m)^    continue-on-error:\s*true', section)
    context = {**PRODUCT_PR, 'github.event_name': 'workflow_dispatch',
               'github.ref': 'refs/heads/' + PRODUCT_BRANCH}
    assert _evaluate(_condition(filename, job), context)


def test_admission_receipt_and_source_test_are_selected():
    source = (WORKFLOWS / 'res15-source-only-parent-pr.yml').read_text(encoding='utf-8')
    assert 'python -B scripts/ci_check.py tests/packaging/test_res15_source_only_parent_pr.py' in source
    assert "'application_build': 'NOT_RUN'" in source
    assert "'installed_acceptance': 'NOT_RUN'" in source
    assert 'ref: ${{ github.event.pull_request.head.sha || github.sha }}' in source
    assert 'persist-credentials: false' in source
    for filename, job in JOBS:
        assert filename + ':' + job in source


@pytest.mark.parametrize('outcome', ['success', 'failure', 'cancelled'])
@pytest.mark.parametrize('number,deferred', [(2204, True), (3307, False)])
def test_actual_receipt_preserves_source_outcome_and_never_accepts_installation(
        tmp_path, monkeypatch, outcome, number, deferred):
    source = (WORKFLOWS / 'res15-source-only-parent-pr.yml').read_text(encoding='utf-8')
    step = source.split('      - name: Record actual scope and deferred qualification\n', 1)[1]
    step = step.split('      - name:', 1)[0]
    script = textwrap.dedent(step.split('        run: |\n', 1)[1])
    event = {'pull_request': {
        'number': number,
        'head': {'ref': PRODUCT_BRANCH, 'sha': 'a' * 40,
                 'repo': {'full_name': PRODUCT_PR['github.repository']}},
        'base': {'ref': 'carr-library'},
    }}
    event_path = tmp_path / 'event.json'
    event_path.write_text(json.dumps(event), encoding='utf-8')
    for key, value in {
        'GITHUB_EVENT_PATH': str(event_path),
        'GITHUB_EVENT_NAME': 'pull_request',
        'GITHUB_REPOSITORY': PRODUCT_PR['github.repository'],
        'GITHUB_SHA': 'b' * 40,
        'CONTRACT_OUTCOME': outcome,
        'RUNNER_TEMP': str(tmp_path),
        'GITHUB_STEP_SUMMARY': str(tmp_path / 'summary.md'),
    }.items():
        monkeypatch.setenv(key, value)
    exec(compile(script, 'source-pr-admission-receipt', 'exec'), {})
    receipt = json.loads((tmp_path / 'source-pr-admission.json').read_text(encoding='utf-8'))
    assert receipt['source_commit'] == 'a' * 40
    assert receipt['source_contract_outcome'] == outcome
    assert receipt['application_build'] == receipt['installed_acceptance'] == 'NOT_RUN'
    assert receipt['source_only_parent_pr'] is deferred
    assert receipt['deferred_jobs'] == ([f'{file}:{job}' for file, job in JOBS] if deferred else [])
    assert '**NOT_RUN**' in (tmp_path / 'summary.md').read_text(encoding='utf-8')
