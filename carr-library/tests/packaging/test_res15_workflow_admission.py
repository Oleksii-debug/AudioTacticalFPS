"""Prevent same-repository RES-15 PRs from silently skipping both source jobs.

This tests the checkout's workflow text, not the live Actions scheduler.
"""
from pathlib import Path
import re

import pytest

WORKFLOW = (Path(__file__).resolve().parents[3] /
            '.github/workflows/res15-integrated-source.yml')
PREFIXES = (
    'resonance/res15-pr-',
    'resonance/res15-qualification-',
    'resonance/res03-stem-label-authority-',
)
REPO_GUARD = (
    "github.event_name != 'pull_request' || "
    "(github.event.pull_request.head.repo.full_name == github.repository && ("
)


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
def test_exact_source_pr_admission(job):
    source = WORKFLOW.read_text(encoding='utf-8')
    match = re.search(r'^  ' + re.escape(job) + r':\n    if: (.+)$',
                      source, flags=re.MULTILINE)
    assert match is not None, job
    required = REPO_GUARD + ' || '.join(
        "startsWith(github.head_ref, '" + prefix + "')" for prefix in PREFIXES
    ) + '))'
    assert match.group(1).strip() == required
    section = source.split('  ' + job + ':\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    _assert_exact_checkout(section)


def _assert_exact_checkout(section):
    steps = re.split(r'(?m)^      - ', section)[1:]
    checkout = [step for step in steps
                if re.search(r'(?m)^(?:        )?uses: actions/checkout@', step)]
    assert len(checkout) == 1, 'expected one checkout step'
    # Fixed-format contract: a conditional or second checkout is not
    # equivalent to the original unconditional exact-source checkout.
    assert re.fullmatch(
        r'(?:name: [^\n]+\n        )?uses: actions/checkout@[0-9a-f]{40}\n'
        r'        with:\n'
        r'          ref: \$\{\{ github\.event\.pull_request\.head\.sha \|\| github\.sha \}\}\n'
        r'          persist-credentials: false\n*', checkout[0]), 'unexpected checkout configuration'


TRIGGER_PATHS = (
    '.github/workflows/res15-integrated-source.yml',
    'carr-library/scripts/ci_check.py',
    'carr-library/scripts/res15_check_junit.py',
    'carr-library/tests/packaging/test_ci_check.py',
    'carr-library/tests/packaging/test_res15_*.py',
)


def test_qualification_branch_has_both_event_routes():
    source = WORKFLOW.read_text(encoding='utf-8')
    triggers = source.split('\npermissions:', 1)[0]
    push = re.search(r'(?m)^  push:\n    branches:\n((?:      - [^\n]+\n)+)', triggers)
    assert push is not None
    assert "      - 'resonance/res15-qualification-*'" in push.group(1).splitlines()
    paths = re.search(r'(?m)^  pull_request:\n    branches:\n'
                      r'      - resonance/cloud-handoff\n    paths:\n'
                      r"((?:      - '[^\n]+'\n)+)", triggers)
    assert paths is not None
    assert re.findall(r"(?m)^      - '([^\n]+)'$", paths.group(1)) == list(TRIGGER_PATHS)


@pytest.mark.parametrize('path', TRIGGER_PATHS[1:])
def test_required_gate_changes_trigger_pr(tmp_path, monkeypatch, path):
    source = WORKFLOW.read_text(encoding='utf-8')
    modified = source.replace("      - '" + path + "'\n", '', 1)
    assert modified != source
    target = tmp_path / 'workflow.yml'
    target.write_text(modified, encoding='utf-8')
    monkeypatch.setitem(globals(), 'WORKFLOW', target)
    with pytest.raises(AssertionError):
        test_qualification_branch_has_both_event_routes()


def test_admission_regression_is_selected_on_both_platforms():
    source = WORKFLOW.read_text(encoding='utf-8')
    selector = 'tests/packaging/test_res15_workflow_admission.py'
    for job, marker in (('windows-source', 'Tee-Object'), ('linux-retention', '| tee ')):
        section = source.split('  ' + job + ':\n', 1)[1]
        section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
        commands = [line for line in _active_source_lines(section)
                    if selector in line.split()]
        assert len(commands) == 1, job
        assert marker in commands[0], job


def test_qualification_glob_must_be_a_push_branch(tmp_path, monkeypatch):
    source = WORKFLOW.read_text(encoding='utf-8')
    branch = "      - 'resonance/res15-qualification-*'"
    modified = source.replace(branch + '\n', '', 1).replace(
        '\n  pull_request:', '\n    paths:\n' + branch + '\n\n  pull_request:', 1)
    assert modified != source and branch in modified
    target = tmp_path / 'workflow.yml'
    target.write_text(modified, encoding='utf-8')
    monkeypatch.setitem(globals(), 'WORKFLOW', target)
    with pytest.raises(AssertionError):
        test_qualification_branch_has_both_event_routes()


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
def test_admission_regression_cannot_move_to_other_job(tmp_path, monkeypatch, job):
    source = WORKFLOW.read_text(encoding='utf-8')
    selector = 'tests/packaging/test_res15_workflow_admission.py'
    commands = {}
    for name in ('windows-source', 'linux-retention'):
        section = source.split('  ' + name + ':\n', 1)[1]
        section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
        commands[name], = [line for line in _active_source_lines(section)
                           if selector in line.split()]
    other = 'linux-retention' if job == 'windows-source' else 'windows-source'
    moving, remaining = commands[job], commands[other]
    modified = source.replace(moving, '          echo omitted', 1).replace(
        remaining, remaining + '\n' + moving, 1)
    assert modified != source
    target = tmp_path / 'workflow.yml'
    target.write_text(modified, encoding='utf-8')
    monkeypatch.setitem(globals(), 'WORKFLOW', target)
    with pytest.raises(AssertionError):
        test_admission_regression_is_selected_on_both_platforms()


# Current merged-lane regressions must remain in both exact-source jobs.
PORTABLE_CURRENT = (
    'tests/reader/test_utterance_boundaries.py',
    'tests/test_res07_numeric_admission.py',
    'tests/search/test_res11_exact_edition_holdout.py',
    'tests/extract/test_ocr_page_coverage.py',
)
TLS_CURRENT = 'tests/security/test_update_https.py'


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
def test_current_cross_module_selection_and_loopback_scope(job):
    source = WORKFLOW.read_text(encoding='utf-8')
    section = source.split('  ' + job + ':\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    commands = _active_route_commands(section)
    for selector in (*PORTABLE_CURRENT, TLS_CURRENT):
        selected = [cmd for cmd in commands if selector in cmd]
        assert len(selected) == 1, selector
        command, = selected
        assert command.count(selector) == 1
        assert ('--allow-loopback' in command) == (selector == TLS_CURRENT)
        if selector == TLS_CURRENT:
            assert [arg for arg in command if arg.startswith('tests/')] == [selector]


# The Windows handoff uses the already pinned FFmpeg; the POSIX retention
# job has no corresponding pinned binary setup. No loopback allowance needed.
TRUST_CURRENT = 'tests/security/test_trust_file_boundaries.py'
PROFILE_CURRENT = 'tests/assistant/test_res06_registered_profile_handoff.py'


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
def test_current_trust_and_profile_selection(job):
    source = WORKFLOW.read_text(encoding='utf-8')
    section = source.split('  ' + job + ':\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    commands = _active_route_commands(section)
    for selector, expected in ((TRUST_CURRENT, 1),
                               (PROFILE_CURRENT, int(job == 'windows-source'))):
        selected = [cmd for cmd in commands if selector in cmd]
        assert len(selected) == expected, selector
        for command in selected:
            assert command.count(selector) == 1
            assert '--allow-loopback' not in command


# Protect current integrated handoff boundaries, not only the isolated lane runs.
ROUTE_PORTABLE = (
    'tests/audio/test_res04_pcm_partitions.py',
    'tests/audio/test_res12_project_restore_close.py',
    'tests/citations/test_finish_label_integrity.py',
    'tests/citations/test_res11_visible_printed_label.py',
    'tests/storage/test_pending_backup.py',
    'tests/ingest/test_res10_existing_asset_inventory_bound.py',
    'tests/extract/test_epub_ordered.py',
    'tests/extract/test_epub_navigation.py',
    'tests/reader/test_pronunciation_worker_contract.py',
    'tests/ui/test_transcription_diarization.py',
    'tests/storage/test_res12_pending_sqlite_close.py',
    'tests/audio/test_res06_working_directory_provenance.py',
    'tests/reader/test_res02_langid_startup.py',
    'tests/storage/test_res12_sqlite_snapshot_owners.py',
    'tests/storage/test_res12_graph_owner_close.py',
    'tests/storage/test_res12_library_stage_owners.py',
    'tests/assistant/test_res06_direct_operation_receipt.py',
    'tests/storage/test_res12_storage_transaction_owners.py',
    'tests/storage/test_res12_v2_migration_owners.py',
)
ROUTE_WINDOWS_ONLY = (
    'tests/audio/test_recording.py',
    'tests/audio/test_res01_omnivoice_avx2_guard.py',
    'tests/extract/test_res10_docx_root_coverage.py',
    'tests/extract/test_res10_docx_text_paths.py',
)


def _active_source_lines(section):
    prefixes = ('python -B scripts/ci_check.py ',
                'PYTHONPATH="$PWD/src:$PWD" python -B scripts/res15_check_junit.py ')
    return [line for line in section.splitlines()
            if line.lstrip().startswith(prefixes)]


def _active_route_commands(section):
    return [line.split() for line in section.splitlines()
            if line.lstrip().startswith('python -B scripts/ci_check.py ')]


def test_route_admission_ignores_commented_commands():
    section = ('          # python -B scripts/ci_check.py tests/hidden.py\n'
               '          python -B scripts/ci_check.py tests/active.py\n')
    assert _active_route_commands(section) == [
        ['python', '-B', 'scripts/ci_check.py', 'tests/active.py']]


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
def test_current_integrated_route_selection(job):
    source = WORKFLOW.read_text(encoding='utf-8')
    section = source.split('  ' + job + ':\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    commands = _active_route_commands(section)
    for selector in (*ROUTE_PORTABLE, *ROUTE_WINDOWS_ONLY):
        expected = int(selector in ROUTE_PORTABLE or job == 'windows-source')
        selected = [cmd for cmd in commands if selector in cmd]
        assert len(selected) == expected, selector
        for command in selected:
            assert command.count(selector) == 1
            assert '--allow-loopback' not in command


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
@pytest.mark.parametrize('selector,checker', [
    ('tests/packaging/test_res15_workflow_admission.py',
     test_admission_regression_is_selected_on_both_platforms),
    (PORTABLE_CURRENT[0], test_current_cross_module_selection_and_loopback_scope),
    (TRUST_CURRENT, test_current_trust_and_profile_selection),
])
def test_existing_admission_rejects_commented_command(tmp_path, monkeypatch,
                                                      job, selector, checker):
    source = WORKFLOW.read_text(encoding='utf-8')
    start = source.index('  ' + job + ':\n')
    section = source[start:].split('\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    line, = [line for line in _active_source_lines(section)
             if selector in line.split()]
    pos = source.index(line, start)
    modified = source[:pos] + '          # ' + line.lstrip() + source[pos + len(line):]
    path = tmp_path / 'workflow.yml'
    path.write_text(modified, encoding='utf-8')
    monkeypatch.setitem(globals(), 'WORKFLOW', path)
    with pytest.raises(AssertionError):
        if checker is test_admission_regression_is_selected_on_both_platforms:
            checker()
        else:
            checker(job)


@pytest.mark.parametrize('job', ['windows-source', 'linux-retention'])
@pytest.mark.parametrize('case', [
    'comment-ref', 'duplicate-ref', 'move-ref', 'wrong-ref',
    'comment-credentials', 'persist-credentials', 'duplicate-credentials',
    'duplicate-checkout',
    'skip-checkout', 'ignore-checkout-failure', 'other-repository',
    'other-path', 'mutable-checkout', 'named-second-checkout',
    'checkout-token', 'checkout-sparse',
])
def test_exact_checkout_rejects_mutated_input(tmp_path, monkeypatch, job, case):
    source = WORKFLOW.read_text(encoding='utf-8')
    start = source.index('  ' + job + ':\n')
    section = source[start:].split('\n', 1)[1]
    section = re.split(r'(?m)^  [\w-]+:\s*$', section, maxsplit=1)[0]
    ref = '          ref: ${{ github.event.pull_request.head.sha || github.sha }}'
    credentials = '          persist-credentials: false'
    if case == 'comment-ref':
        modified = section.replace(ref, '          # ' + ref.lstrip(), 1)
    elif case == 'duplicate-ref':
        modified = section.replace(ref, ref + '\n          ref: main', 1)
    elif case == 'move-ref':
        python_version = "          python-version: '3.11'"
        modified = section.replace(ref + '\n', '', 1).replace(
            python_version, ref + '\n' + python_version, 1)
    elif case == 'wrong-ref':
        modified = section.replace(ref, '          ref: main', 1)
    elif case == 'comment-credentials':
        modified = section.replace(credentials, '          # ' + credentials.lstrip(), 1)
    elif case == 'persist-credentials':
        modified = section.replace(credentials, '          persist-credentials: true', 1)
    elif case == 'duplicate-credentials':
        modified = section.replace(credentials, credentials + '\n          persist-credentials: true', 1)
    elif case == 'skip-checkout':
        modified = section.replace('        with:\n', '        if: ${{ false }}\n        with:\n', 1)
    elif case == 'ignore-checkout-failure':
        modified = section.replace('        with:\n', '        continue-on-error: true\n        with:\n', 1)
    elif case == 'other-repository':
        modified = section.replace(credentials, credentials + '\n          repository: other/repo', 1)
    elif case == 'other-path':
        modified = section.replace(credentials, credentials + '\n          path: other', 1)
    elif case == 'mutable-checkout':
        modified = re.sub(r'actions/checkout@[0-9a-f]{40}', 'actions/checkout@v4', section, count=1)
    elif case == 'named-second-checkout':
        modified = section.replace('      - uses: actions/setup-python@',
                                   '      - name: Alternate checkout\n        uses: actions/checkout@', 1)
    elif case == 'checkout-token':
        modified = section.replace(credentials, credentials + '\n          token: ${{ secrets.OTHER_TOKEN }}', 1)
    elif case == 'checkout-sparse':
        modified = section.replace(credentials, credentials + '\n          sparse-checkout: docs', 1)
    else:
        modified = section.replace('      - uses: actions/setup-python@',
                                   '      - uses: actions/checkout@', 1)
    assert modified != section, case
    pos = start + len('  ' + job + ':\n')
    path = tmp_path / 'workflow.yml'
    path.write_text(source[:pos] + modified + source[pos + len(section):], encoding='utf-8')
    monkeypatch.setitem(globals(), 'WORKFLOW', path)
    with pytest.raises(AssertionError):
        test_exact_source_pr_admission(job)
